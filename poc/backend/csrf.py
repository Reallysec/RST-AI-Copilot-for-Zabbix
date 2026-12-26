# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Origin check — CSRF defence in depth for the session cookie.

`SameSite=Lax` already blocks a forged cross-site form POST; this keeps holding
when Lax stops applying (a sibling subdomain, a browser with Lax turned off).

  * Safe methods pass.
  * No `Origin` passes — browsers always send it on cross-site state-changing
    requests; curl / CI / admin-token callers don't, and carry no ambient cookie.
  * An `Origin` whose host:port differs from the request's `Host` is rejected,
    unless listed in RST_CORS_ORIGINS. `null` is always rejected.

Scheme is not compared: behind TLS-terminating Caddy the gateway sees http
while the browser reports https.
"""

from __future__ import annotations

import logging
import os
from urllib.parse import urlsplit

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

logger = logging.getLogger("rst.csrf")

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


def _netloc(origin: str) -> str:
    try:
        return urlsplit(origin.strip()).netloc.lower()
    except ValueError:
        return ""


def _allowed_netlocs(request: Request) -> set[str]:
    allowed = {_netloc(o) for o in os.environ.get("RST_CORS_ORIGINS", "").split(",") if o.strip()}
    allowed.discard("")
    host = request.headers.get("host", "").strip().lower()
    if host:
        allowed.add(host)
    return allowed


def origin_allowed(request: Request) -> bool:
    if request.method.upper() in _SAFE_METHODS:
        return True
    origin = request.headers.get("origin", "").strip()
    if not origin:
        return True
    return origin.lower() != "null" and _netloc(origin) in _allowed_netlocs(request)


class OriginCheckMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if origin_allowed(request):
            return await call_next(request)
        logger.warning(
            "csrf_origin_rejected — %s %s from origin=%r host=%r",
            request.method, request.url.path, request.headers.get("origin", ""),
            request.headers.get("host", ""),
        )
        return JSONResponse(
            status_code=403,
            content={"detail": "跨站请求被拒绝（Origin 与本站不一致）。"},
        )
