# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Gateway authentication and authorisation.

Deployment modes (all kept backward compatible):

1. **Shared secret** (`RST_GATEWAY_SHARED_SECRET`) — every gated `/api/*` call
   must carry `X-RST-Gateway-Token`; Caddy injects it. Authenticates the proxy
   chain, not the human. With no password login and no SSO, the Basic Auth at
   Caddy IS the admin login (single-team model).
2. **Ops token** (`RST_ADMIN_TOKEN`) — `X-RST-Admin-Token` for curl / CI.
3. **SSO forward-auth** (`RST_SSO_ENABLED`, Enterprise, ee/sso.py) — the
   proxy injects the verified identity; IdP groups map to roles.
4. **Password login** (opt-in: `RST_LOGIN_ENABLED` or `RST_ADMIN_PASSWORD_HASH`,
   see session_auth) — named accounts in SQLite with roles admin / analyst /
   viewer and a session cookie. Off whenever SSO is on.

Roles: `effective_role()` is the live role ("admin" / "analyst" / "viewer" /
"auditor" / None = no opinion). What a role may do lives in permissions.py;
every route declares `dependencies=[require(perm)]`.

Health probes, read-only license endpoints and the SPA itself bypass the shared
secret. `/api/license/server-guid` is NOT in the bypass (Round 9-A) — the GUID
is a binding key.
"""

import hmac
import logging
import os
from typing import Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import ee_loader, trusted_proxy
from .session_auth import login_enabled, session_identity, session_valid, using_default_password

logger = logging.getLogger("rst.auth")

SHARED_SECRET_HEADER = "X-RST-Gateway-Token"
ADMIN_TOKEN_HEADER = "X-RST-Admin-Token"

# Public read-only license endpoints — bypass shared-secret since the UI
# needs them before the operator configures anything.
_BYPASS_PATHS = {
    "/healthz",
    "/readyz",
    "/api/license/status",
    "/api/license/activate",
    "/api/license/reload",
    "/api/me",
}

# Reachable without a session when password login is on: the login form, the
# probe the SPA uses to decide whether to show it, health, license status, and
# the machine-to-machine alert webhook (it has its own token check).
_LOGIN_EXEMPT_PATHS = {
    "/healthz",
    "/readyz",
    "/api/me",
    "/api/auth/login",
    "/api/auth/logout",
    # 飞书扫码登录：发起 + 回跳。绑定模式在路由里自己要求登录。
    "/api/auth/feishu/start",
    "/api/auth/feishu/callback",
    "/api/license/status",
    "/api/alerts/ingest",
}

def _truthy(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes")


def _shared_secret() -> str:
    return os.environ.get("RST_GATEWAY_SHARED_SECRET", "").strip()


def _admin_token() -> str:
    return os.environ.get("RST_ADMIN_TOKEN", "").strip()


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())  # compare_digest refuses non-ASCII str


def _has_admin_token(request: Request) -> bool:
    """The machine door: caller presents RST_ADMIN_TOKEN. Not the shared
    secret — Caddy injects that into browser traffic too."""
    token = _admin_token()
    if not token:
        return False
    return _same(request.headers.get(ADMIN_TOKEN_HEADER, ""), token)


def _has_shared_secret(request: Request) -> bool:
    """A secret is configured and this request carries it, i.e. it came through the proxy."""
    secret = _shared_secret()
    return bool(secret) and _same(request.headers.get(SHARED_SECRET_HEADER, ""), secret)


def _deny(status: int, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": detail})


def log_posture() -> None:
    """Startup summary of who can get in. Call it once the licence is loaded: whether
    SSO or password login is on depends on it."""
    if login_enabled():
        if using_default_password():
            logger.warning(
                "DEFAULT PASSWORD IN USE — an account still has the shipped "
                "password (admin / Admin@123). Remote logins with it are refused; "
                "change it via /api/auth/password or set RST_ADMIN_PASSWORD_HASH "
                "(python -m backend.session_auth '<new-password>')."
            )
        else:
            logger.info("password_login_enabled — gated /api/* calls require a session.")
    elif not _shared_secret() and not _admin_token():
        logger.warning(
            "DEMO MODE — both RST_GATEWAY_SHARED_SECRET and RST_ADMIN_TOKEN "
            "are unset. The gateway has NO authentication; every endpoint "
            "(including admin) is open to anyone who reaches it. OK for an "
            "isolated dev / Docker Desktop / single-user box; NEVER expose "
            "this configuration to a LAN or the internet. Set both vars and "
            "front with Caddy for production."
        )
    elif not _shared_secret():
        logger.warning(
            "shared_secret_unset — RST_GATEWAY_SHARED_SECRET is not set. "
            "Gateway runs with no shared-secret auth. OK for dev; set this in production."
        )
    elif not _admin_token():
        logger.warning(
            "admin_token_unset — RST_ADMIN_TOKEN is not set; ops curl/CI from "
            "outside the proxy chain has no way to call admin endpoints. UI access "
            "still works via the shared-secret proxy chain."
        )
    if _truthy("RST_SSO_ENABLED") and _sso() is None:
        logger.warning(
            "sso_not_included — RST_SSO_ENABLED is set but this build has no SSO "
            "(Enterprise feature); identity headers are ignored, users sign in with "
            "a product account."
        )
    elif _truthy("RST_SSO_ENABLED") and not _shared_secret():
        logger.warning(
            "sso_identity_untrusted — RST_SSO_ENABLED is on but "
            "RST_GATEWAY_SHARED_SECRET is unset, so the forward-auth identity "
            "headers could be forged by a direct client and are NOT trusted. "
            "Set the shared secret and expose the gateway only via the proxy."
        )


class SharedSecretMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable):
        path = request.url.path
        if not path.startswith("/api/"):
            return await call_next(request)

        # Shared-secret gate: authenticates the proxy chain.
        if _shared_secret() and path not in _BYPASS_PATHS and not _has_shared_secret(request):
            return _deny(401, (
                "Missing or invalid shared secret. "
                "Set the X-RST-Gateway-Token header to the value of "
                "RST_GATEWAY_SHARED_SECRET on the gateway."
            ))

        # SSO enforcement: independent of the secret, so a no-secret deployment
        # cannot slip anonymous calls past it.
        sso = _sso()
        if sso is not None and sso.blocks(request, path):
            return _deny(401, "SSO 已启用但此请求缺少已验证身份，请通过 SSO 登录入口访问。")

        # Password login: authenticates the human. Passing the shared secret
        # must not stand in for it.
        if (
            login_enabled()
            and path not in _LOGIN_EXEMPT_PATHS
            and not session_valid(request)
            and not _has_admin_token(request)
        ):
            return _deny(401, "请先登录。")

        return await call_next(request)


# ───────────────────────────── roles ─────────────────────────────


def effective_role(request: Request) -> str | None:
    """Live role behind this request: admin / analyst / viewer / auditor, or
    None (no role opinion — permissions.py treats it as viewer).

      1. SSO on: IdP groups (RST_RBAC_*_GROUPS). The ops token is NOT honoured —
         SSO deployments commit to identity-based auth.
      2. Ops token (X-RST-Admin-Token) → admin.
      3. Password login on: the account's role, read live from user_db each
         request so a demotion takes effect on the next click.
      4. Legacy shared secret: Caddy Basic Auth IS the admin login — but only
         for a request that actually carries the secret (bypass paths don't).
      5. Admin-token-only deployment without the token: None.
      6. Fully unconfigured demo: admin (everything is open anyway).
    """
    from . import user_db

    if sso_enabled():
        user = current_user(request)
        # Only the IdP gives roles here: a name from RST_TRUSTED_USER_HEADER must not
        # pick up a local account's role.
        if not user or user.get("source") != "sso":
            return None
        return _sso().role_from_groups([str(g) for g in (user.get("roles") or [])])
    if _has_admin_token(request):
        return "admin"
    if login_enabled():
        user = current_user(request)
        return user_db.role_of(str(user.get("username") or "")) if user else None
    if _shared_secret():
        return "admin" if _has_shared_secret(request) else None
    if _admin_token():
        return None
    return "admin"


def admin_token_only() -> bool:
    """Legacy deployment where only RST_ADMIN_TOKEN guards admin operations."""
    return bool(_admin_token()) and not (sso_enabled() or login_enabled() or _shared_secret())


def client_ip_from_request(request: Request) -> str | None:
    """Client IP for audit / rate limit / login throttle. Forwarding headers
    count only from a trusted proxy (RST_TRUSTED_PROXIES, see trusted_proxy)."""
    return trusted_proxy.client_ip(request)


# ─────────────────────────── identity ───────────────────────────


def _sso():
    """``ee/sso.py``, or None in a build without it. Loading it does not turn SSO
    on: every answer it gives still depends on the configuration and the licence."""
    return ee_loader.load_ee("sso")


def sso_enabled() -> bool:
    """SSO owns identity: configured, licensed, and in this build. Otherwise the
    product's own login takes over (session_auth.login_enabled)."""
    sso = _sso()
    return sso is not None and sso.enabled()


def sso_user_from_request(request: Request) -> dict[str, object] | None:
    """Verified end-user identity from the SSO proxy, or None. Without ee/ no
    identity header is ever read."""
    sso = _sso()
    return sso.user_from_request(request) if sso is not None else None


def current_user(request: Request) -> dict[str, object] | None:
    """End-user identity for audit / display / state buckets.

    SSO proxy headers first, then the trusted user header, then the password
    session. None when there is no per-user identity (legacy shared secret).
    """
    user = sso_user_from_request(request)
    if user:
        return user
    # A live session outranks the proxy header: otherwise a logged-in viewer
    # could add the header (if the proxy doesn't strip it) and name an admin.
    user = session_identity(request)
    if user:
        return user
    sso = _sso()
    return sso.trusted_header_user(request) if sso is not None else None
