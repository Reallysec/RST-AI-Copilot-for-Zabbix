# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Per-user (fallback per-IP) token-bucket rate limiter — process-local, no
external deps. Keys on the authenticated SSO user when one is present, so a team
behind a single corporate NAT doesn't share one IP bucket; falls back to IP for
the Basic-Auth / no-SSO deployment.

Buckets — declared on the routes via `@llm_post(..., rpm=, rpm_env=)` (see
llm_cost.py); per-minute limits are operator-tunable via those RST_RATELIMIT_*
env vars. /healthz, /readyz and unregistered paths are unlimited.

PoC scope. For multi-process or distributed limiting swap in Redis later.
"""

import logging
import os
import threading
import time
from typing import Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from .api_errors import error_payload
from .auth import sso_user_from_request

logger = logging.getLogger("rst.rate_limit")


def _bucket_from_env(env_var: str, default_rpm: float) -> tuple[float, float]:
    """Resolve a per-path limit. The env value is requests-per-minute; returns
    (capacity, refill_rate_per_second). Unset or invalid → the default."""
    raw = os.environ.get(env_var, "").strip()
    if not raw:
        return default_rpm, default_rpm / 60.0
    try:
        rpm = float(raw)
        if rpm <= 0:
            raise ValueError
    except ValueError:
        logger.warning(
            "invalid rate-limit env %s=%r — falling back to %s req/min",
            env_var, raw, default_rpm,
        )
        return default_rpm, default_rpm / 60.0
    return rpm, rpm / 60.0


# path → (capacity, refill rate per second). The table is declared by the routes
# themselves (`@llm_post(..., rpm=..., rpm_env=...)`, see llm_cost.py) and read
# lazily here, so a new LLM route can't be forgotten in a hand-kept list.
# Built on first request; reload() drops it so RST_RATELIMIT_* env is re-read.
_BUCKETS: dict[str, tuple[float, float]] | None = None

# Limited routes that make no LLM call, so they are not in the llm_cost registry.
_NON_LLM_BUCKETS: dict[str, tuple[str, float]] = {
    "/api/feedback": ("RST_RATELIMIT_FEEDBACK", 20.0),
    "/api/kibana-link": ("RST_RATELIMIT_KIBANA_LINK", 120.0),
}


def _buckets() -> dict[str, tuple[float, float]]:
    global _BUCKETS
    if _BUCKETS is None:
        from . import llm_cost

        specs = {**_NON_LLM_BUCKETS, **llm_cost.rate_limits()}
        _BUCKETS = {
            path: _bucket_from_env(env_var, default)
            for path, (env_var, default) in specs.items()
        }
    return _BUCKETS


def reload() -> None:
    global _BUCKETS
    _BUCKETS = None


# Streaming twins share the bucket AND the counter of their non-stream route,
# so a client can't dodge a limit by switching to the stream endpoint.
_BUCKET_ALIAS: dict[str, str] = {
    "/api/generate/stream": "/api/generate",
    "/api/investigate-alert/stream": "/api/investigate-alert",
    "/api/detection-rule/generate/stream": "/api/detection-rule/generate",
    "/api/triage/batch/stream": "/api/triage/batch",
    "/api/monitor-assist/item-key/stream": "/api/monitor-assist/item-key",
    "/api/monitor-assist/lld-draft/stream": "/api/monitor-assist/lld-draft",
}
_UNLIMITED = {"/healthz", "/readyz"}

# Bucket housekeeping — without this, `_state` grows one entry per distinct
# (IP, path) forever (a memory-exhaustion vector when X-Forwarded-For is
# attacker-varied). A bucket untouched for `_IDLE_EVICT`s has fully refilled,
# so dropping it is behaviour-neutral — a fresh request rebuilds it identically.
_PRUNE_INTERVAL = 300.0
_IDLE_EVICT = 600.0


def _canonical_path(path: str) -> str:
    return _BUCKET_ALIAS.get(path, path)


def _resolve_bucket(path: str) -> tuple[float, float] | None:
    if path in _UNLIMITED:
        return None
    return _buckets().get(_canonical_path(path))


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app):
        super().__init__(app)
        # key (ip, path) → [tokens, last_refill_monotonic]
        self._state: dict[tuple[str, str], list[float]] = {}
        self._lock = threading.Lock()
        self._last_prune = 0.0

    async def dispatch(self, request: Request, call_next: Callable):
        bucket = _resolve_bucket(request.url.path)
        if bucket is None:
            return await call_next(request)

        capacity, refill_rate = bucket
        ident = self._identity(request)
        key = (ident, _canonical_path(request.url.path))
        now = time.monotonic()
        retry_after = 1.0

        with self._lock:
            self._prune_locked(now)
            entry = self._state.get(key)
            if entry is None:
                self._state[key] = [capacity - 1.0, now]
                allowed = True
            else:
                tokens = min(capacity, entry[0] + (now - entry[1]) * refill_rate)
                if tokens >= 1.0:
                    entry[0] = tokens - 1.0
                    entry[1] = now
                    allowed = True
                else:
                    entry[0] = tokens
                    entry[1] = now
                    allowed = False
                    if refill_rate > 0:
                        retry_after = max(1.0, (1.0 - tokens) / refill_rate)

        if not allowed:
            return JSONResponse(
                status_code=429,
                content=error_payload("rate_limited", seconds=int(retry_after)),
                headers={"Retry-After": str(int(retry_after))},
            )
        return await call_next(request)

    def _prune_locked(self, now: float) -> None:
        """Drop fully-refilled idle buckets so `_state` cannot grow unbounded.
        Caller must hold `self._lock`."""
        if now - self._last_prune < _PRUNE_INTERVAL:
            return
        self._last_prune = now
        stale = [k for k, e in self._state.items() if now - e[1] > _IDLE_EVICT]
        for k in stale:
            del self._state[k]

    @staticmethod
    def _identity(request: Request) -> str:
        """Rate-limit key: the authenticated SSO user when present, else the
        client IP. Keying on the user stops a whole team behind one corporate
        NAT from sharing (and exhausting) a single per-IP bucket."""
        user = sso_user_from_request(request)
        if user and user.get("username"):
            return f"user:{user['username']}"
        return f"ip:{RateLimitMiddleware._client_ip(request)}"

    @staticmethod
    def _client_ip(request: Request) -> str:
        from .trusted_proxy import client_ip

        return client_ip(request) or "unknown"
