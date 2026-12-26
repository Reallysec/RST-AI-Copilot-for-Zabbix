# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Request body ceiling. FastAPI reads a JSON body into memory before the route
runs, so without one an anonymous POST to the login page could exhaust the
container's memory. Counts the bytes received: Content-Length may be absent."""

from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

MAX_BODY = 32 << 20  # knowledge-base and asset imports are the largest
MAX_AUTH_BODY = 64 << 10  # reachable without a login
# Streams to disk and enforces its own limit (upgrade.py).
_EXEMPT = {"/api/admin/upgrade/package"}
_DETAIL = "请求内容过大。"


class BodyLimitMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if scope["type"] != "http" or path in _EXEMPT:
            return await self.app(scope, receive, send)
        limit = MAX_AUTH_BODY if path.startswith("/api/auth/") else MAX_BODY
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > limit:
            return await JSONResponse({"detail": _DETAIL}, status_code=413)(scope, receive, send)
        seen = 0

        async def counted():
            nonlocal seen
            message = await receive()
            seen += len(message.get("body", b""))
            if seen > limit:
                raise HTTPException(status_code=413, detail=_DETAIL)
            return message

        await self.app(scope, counted, send)
