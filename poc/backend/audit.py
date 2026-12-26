# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Audit log — best-effort record of every gateway action to a local SQLite
store (see ``audit_store``). On by default; set RST_AUDIT_ENABLED=false to turn
it off. No external search backend or write credentials are required.

``index_name()`` is a human-facing label for the store (shown in the audit UI),
not a physical location — the actual DB path is controlled by RST_AUDIT_DB.

Schema (one event per action):
    {
      "@timestamp": "2026-...",
      "action": "generate|execute|explain_log|investigate_alert|field_dict|zabbix_link|feedback",
      "user": {"username": "...", "roles": [...]} | null,   ← from plugin proxy header
      "source_ip": "203.0.113.7" | absent,                  ← client IP (who/where)
      "index": "Zabbix servers",                            ← target host group
      "license_status": "valid|expiring|...",
      "prompt_version": "v3-2026-04-30" | null,
      "duration_ms": 1234,
      "outcome": "success|fail",
      "error": "..."  (if outcome=fail),
      "extra": {...}   (action-specific fields, e.g. confidence / hits)
    }

The writer is a fire-and-forget asyncio task — never raises into the user's
request path. Audit failure is logged at WARN level only.
"""

import asyncio
import contextvars
import logging
import os
from datetime import datetime, timezone
from typing import Any

from . import audit_store, ee_loader

logger = logging.getLogger("rst.audit")

DEFAULT_INDEX = "rst_copilot_audit"

# Request source IP — set per-request by the gateway's outermost middleware and
# read by `write_event`. A ContextVar is task-safe: `asyncio.create_task` (used
# by `fire_and_forget`) copies the current context, so the audit task sees the
# IP of the request that scheduled it.
_request_ip: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "rst_audit_request_ip", default=None
)


def set_request_ip(ip: str | None) -> None:
    """Record the current request's client IP for inclusion in audit events."""
    _request_ip.set(ip or None)


# Role of the caller, set by permissions.require (rbac.md §5: writes record the
# operator's role).
_request_role: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "rst_audit_request_role", default=None
)


def set_request_role(role: str | None) -> None:
    _request_role.set(role or None)

# Lazily-initialized list of optional fan-out sinks (syslog/webhook).
# Built on first ``write_event`` call from env vars. ``reset_sinks()`` clears
# it so config reloads / tests can rebuild from a fresh env.
_sinks: list[Any] | None = None


def _get_sinks() -> list[Any]:
    """Forwarding to an external SIEM is Enterprise (``ee/audit_sinks.py``);
    without it the local store is all there is."""
    global _sinks
    if _sinks is None:
        ee = ee_loader.load_ee("audit_sinks")
        _sinks = ee.load_sinks_from_env() if ee is not None else []
        if ee is None and any(os.environ.get(k, "").strip()
                              for k in ("RST_AUDIT_SYSLOG_URL", "RST_AUDIT_WEBHOOK_URL")):
            logger.warning("audit_forwarding_not_included — SIEM forwarding is configured but "
                           "this build has none (Enterprise feature); local audit only.")
    return _sinks


def reset_sinks() -> None:
    """Clear the cached sink list so the next ``write_event`` rebuilds it.

    Used by tests and any future config-reload path.
    """
    global _sinks
    _sinks = None


def _enabled() -> bool:
    # On by default now that audit persists to a local SQLite store (no external
    # search backend required). Set RST_AUDIT_ENABLED=false to disable.
    return os.environ.get("RST_AUDIT_ENABLED", "true").strip().lower() in ("1", "true", "yes")


def _index_name() -> str:
    return os.environ.get("RST_AUDIT_INDEX", DEFAULT_INDEX).strip() or DEFAULT_INDEX


def is_enabled() -> bool:
    return _enabled()


def index_name() -> str:
    return _index_name()


async def write_event(
    action: str,
    *,
    index: str | None = None,
    user: dict[str, Any] | None = None,
    license_status: str | None = None,
    prompt_version: str | None = None,
    duration_ms: int | None = None,
    outcome: str = "success",
    error: str | None = None,
    extra: dict[str, Any] | None = None,
    force: bool = False,
) -> None:
    """Best-effort write. Never raises. ``force`` records even with auditing off:
    switching it off must leave a trace."""
    if not force and not _enabled():
        return
    body: dict[str, Any] = {
        "@timestamp": datetime.now(timezone.utc).isoformat(),
        "action": action,
        "outcome": outcome,
    }
    if index is not None:
        body["index"] = index
    if user is not None:
        body["user"] = user
    role = _request_role.get()
    if role:
        body["role"] = role
    if license_status is not None:
        body["license_status"] = license_status
    if prompt_version is not None:
        body["prompt_version"] = prompt_version
    if duration_ms is not None:
        body["duration_ms"] = duration_ms
    if error is not None:
        body["error"] = error[:1000]
    if extra:
        body["extra"] = extra
    src_ip = _request_ip.get()
    if src_ip:
        body["source_ip"] = src_ip

    await audit_store.insert(body)

    # Fan-out to optional sinks (syslog / webhook). Each sink
    # already swallows its own errors; ``return_exceptions=True`` is belt-and-
    # braces so a sink that *does* raise can't leak into the caller.
    sinks = _get_sinks()
    if sinks:
        try:
            await asyncio.gather(
                *(s.write(body) for s in sinks),
                return_exceptions=True,
            )
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "audit_fanout_failed",
                extra={"action": action, "error": str(e)},
            )


# Strong refs to in-flight audit tasks. asyncio keeps only a WEAK ref to a task,
# so without this a fire-and-forget write can be garbage-collected mid-flight
# and silently lost (see the CPython asyncio.create_task docs).
_pending_tasks: set[asyncio.Task] = set()


def fire_and_forget(coro: "asyncio.coroutines.Coroutine") -> None:
    """Schedule an audit write without awaiting. Use inside route handlers."""
    try:
        task = asyncio.create_task(coro)
    except RuntimeError:
        # No running loop (shouldn't happen in normal request handling).
        logger.warning("audit_no_running_loop")
        return
    _pending_tasks.add(task)
    task.add_done_callback(_pending_tasks.discard)
