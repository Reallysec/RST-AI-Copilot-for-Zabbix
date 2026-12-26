# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Zabbix connection settings: view, test and save from the admin UI.

Stored in settings.yml under `zabbix:` (the file settings.py owns), applied to
the ZABBIX_URL / ZABBIX_USER / ZABBIX_TOKEN / ZABBIX_PASSWORD env vars the
client reads. The token and password are Fernet-encrypted at rest with the
same key as the notify secrets (notify/secret_box.py) and never returned or
logged.

  GET  /api/settings/zabbix       connection (secrets masked) + detected version
  POST /api/settings/zabbix/test  {url?, token?, user?, password?} → {ok, version, ...}; no url = active one
  POST /api/settings/zabbix       save; admin only

SSRF: http/https only, no userinfo/query/fragment, no redirects followed, and
a failed test answers with an error code — never the remote response body.
"""

from __future__ import annotations

import logging
import os
from typing import Any
from urllib.parse import urlparse

import httpx
import yaml
from fastapi import APIRouter, Request
from pydantic import BaseModel

from . import audit
from .permissions import require
from . import settings as gw_settings
from . import zabbix_client as zc
from .api_errors import ApiError
from .auth import current_user
from .notify import secret_box

logger = logging.getLogger("rst.zabbix_settings")

router = APIRouter(prefix="/api/settings/zabbix", tags=["settings"])

_ENV = {"url": "ZABBIX_URL", "user": "ZABBIX_USER", "token": "ZABBIX_TOKEN", "password": "ZABBIX_PASSWORD"}
_SECRETS = ("token", "password")
_TEST_TIMEOUT_S = 10.0


def normalize_url(raw: str) -> str:
    """Validated API endpoint URL; a bare frontend URL gets /api_jsonrpc.php."""
    url = (raw or "").strip()
    u = urlparse(url)
    if (u.scheme not in ("http", "https") or not u.hostname or u.username is not None
            or u.password is not None or u.query or u.fragment):
        raise ApiError("zabbix_url_invalid")
    if not u.path.endswith("api_jsonrpc.php"):
        url = url.rstrip("/") + "/api_jsonrpc.php"
    return url


def _stored() -> dict[str, Any]:
    z = gw_settings._load_yaml().get("zabbix")
    return z if isinstance(z, dict) else {}


def apply_overlay() -> None:
    """settings.yml `zabbix:` → env. Called from settings.apply_overlay at startup."""
    # A saved section is authoritative: a secret cleared in the UI ("") must not
    # come back from .env on restart.
    for key, value in _stored().items():
        env = _ENV.get(key)
        if not env:
            continue
        value = "" if value is None else str(value)
        value = secret_box.decrypt(value) if key in _SECRETS else value
        if value:
            os.environ[env] = value
        else:
            os.environ.pop(env, None)


def snapshot() -> dict[str, Any]:
    return {
        "url": os.environ.get("ZABBIX_URL", ""),
        "user": os.environ.get("ZABBIX_USER", ""),
        "token_set": bool(os.environ.get("ZABBIX_TOKEN", "").strip()),
        "password_set": bool(os.environ.get("ZABBIX_PASSWORD", "").strip()),
        "server": zc.cached_info(),
    }


class ConnectionBody(BaseModel):
    url: str
    token: str | None = None      # None = keep the saved one, "" = clear
    user: str | None = None
    password: str | None = None   # None = keep the saved one, "" = clear


class TestBody(ConnectionBody):
    url: str = ""  # empty = test the active connection (the UI sends {})


def _resolve(body: ConnectionBody) -> tuple[str, dict[str, str]]:
    """URL + effective credentials. Saved secrets only ever go to the saved URL:
    a new URL with a kept (not re-entered) secret is refused."""
    url = normalize_url(body.url)
    try:
        saved = normalize_url(os.environ.get("ZABBIX_URL", ""))
    except ApiError:
        saved = ""
    same = url == saved
    creds: dict[str, str] = {}
    for key in ("token", "user", "password"):
        given = getattr(body, key)
        if given is not None:
            creds[key] = given.strip() if key != "password" else given
        elif os.environ.get(_ENV[key]):
            if key in _SECRETS and not same:
                raise ApiError("secret_reentry_required")
            creds[key] = os.environ[_ENV[key]]
    return url, creds


def _classify(e: Exception) -> tuple[str, dict[str, Any]]:
    """Exception → (api error code, params). Never echoes a response body."""
    if isinstance(e, ApiError):
        return e.code, e.params
    if isinstance(e, (httpx.TimeoutException, httpx.TransportError)):
        return "zabbix_unreachable", {}
    if isinstance(e, (httpx.HTTPStatusError, ValueError)):  # 404/redirect, non-JSON
        return "zabbix_not_api", {}
    if isinstance(e, zc.ZabbixApiError):
        msg = str(e).lower()
        if any(w in msg for w in ("password", "login", "authori", "token", "session")):
            return "zabbix_auth_failed", {}
        return "zabbix_request_failed", {"reason": str(e)[:200]}
    return "zabbix_request_failed", {"reason": type(e).__name__}


async def test_connection(url: str, creds: dict[str, str]) -> dict[str, Any]:
    """Detect the version and, when credentials are given, prove they log in."""
    cli = zc.ZabbixClient(url, token=creds.get("token"), user=creds.get("user"),
                          password=creds.get("password"), timeout=_TEST_TIMEOUT_S)
    auth = bool(creds.get("token") or (creds.get("user") and creds.get("password")))
    try:
        try:
            await cli.ensure_version()
        except ApiError:
            if not cli.version_str:  # JSON but no version → not a Zabbix API
                raise ApiError("zabbix_not_api") from None
            raise
        if auth:
            await cli.call("hostgroup.get", {"output": ["groupid"], "limit": 1})
        return {"ok": True, "version": cli.version_str, "auth_checked": auth, **(cli.info() or {})}
    except Exception as e:  # noqa: BLE001 — every failure is a reportable result
        code, params = _classify(e)
        logger.info("zabbix_test_failed", extra={"code": code, "host": urlparse(url).hostname})
        return {"ok": False, "version": cli.version_str or None, "auth_checked": auth,
                "code": code, "params": params, "error": ApiError(code, **params).detail}
    finally:
        await cli.close()


def save(url: str, creds: dict[str, str]) -> None:
    """Persist to settings.yml (secrets encrypted) + env, then reset the client."""
    data = gw_settings._load_yaml()
    data["zabbix"] = {
        "url": url,
        "user": creds.get("user", ""),
        "token": secret_box.encrypt(creds.get("token", "")),
        "password": secret_box.encrypt(creds.get("password", "")),
    }
    p = gw_settings._yaml_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    for key, env in _ENV.items():
        value = url if key == "url" else creds.get(key, "")
        if value:
            os.environ[env] = value
        else:
            os.environ.pop(env, None)
    zc.reset_connection()


@router.get("", dependencies=[require("config.manage")])
async def get_connection():
    return snapshot()


@router.post("/test", dependencies=[require("config.manage")])
async def post_test(body: TestBody, request: Request):
    if not body.url.strip():
        body.url = zc._api_url()
    url, creds = _resolve(body)
    return await test_connection(url, creds)


@router.post("", dependencies=[require("config.manage")])
async def post_save(body: ConnectionBody, request: Request):
    url, creds = _resolve(body)
    save(url, creds)
    audit.fire_and_forget(audit.write_event(
        "zabbix_settings_save", user=current_user(request),
        extra={"url": url, "auth": "token" if creds.get("token") else "password"},
    ))
    return snapshot()
