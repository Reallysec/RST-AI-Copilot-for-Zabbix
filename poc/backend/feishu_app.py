# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""飞书自建应用：配置、Open API 客户端、设置页接口。

一个自建应用（app_id + app_secret）撑起三件事：

  - 扫码登录 / 账号绑定（feishu_auth.py，OAuth 授权码 → user_access_token → 用户信息）
  - 告警私信到个人（notify/feishu_dm.py，tenant_access_token → im/v1/messages）
  - 巡检报告写成飞书文档（notify/feishu_docs.py）

配置存 settings.yml 的 ``feishu:`` 段（app_secret 用 notify/secret_box 加密），没有
这一段时回落到环境变量 RST_FEISHU_APP_ID / RST_FEISHU_APP_SECRET —— 老部署照旧。

  GET  /api/settings/feishu       配置（密钥打码）+ 回调地址，admin
  POST /api/settings/feishu       保存，admin
  POST /api/settings/feishu/test  用当前（或表单里的）app_id/secret 换一次 tenant token

飞书开放平台需要做的配置（设置页上也会列出来）：
  - 安全设置 → 重定向 URL：加上本页给出的回调地址
  - 权限：获取用户基本信息（登录必需）；以应用身份发消息 im:message:send_as_bot（私信）；
    docx:document（文档）
  - 应用能力：开启「机器人」（私信必需）

⚠️ 没有真实应用凭据时只能验证请求的拼法，真实环境需用客户的应用跑通一次。
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from typing import Any

import httpx
import yaml
from fastapi import APIRouter, Request
from pydantic import BaseModel

from . import audit
from . import settings as gw_settings
from . import user_db
from .api_errors import ApiError
from .auth import current_user
from .notify import secret_box
from .permissions import require

logger = logging.getLogger("rst.feishu_app")

router = APIRouter(prefix="/api/settings/feishu", tags=["settings"])

#: domain → (Open API host, passport host)。飞书（国内）与 Lark（国际）是两套域名。
_HOSTS = {
    "feishu": ("https://open.feishu.cn", "https://passport.feishu.cn"),
    "lark": ("https://open.larksuite.com", "https://passport.larksuite.com"),
}
_TIMEOUT = 15.0
_CALLBACK_PATH = "/api/auth/feishu/callback"


class FeishuApiError(RuntimeError):
    """Open API 返回非 0 code 或连不通。``code`` 是飞书的业务码（没有则为 None）。"""

    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


# ─────────────────────────────── 配置 ───────────────────────────────

def _stored() -> dict[str, Any]:
    f = gw_settings._load_yaml().get("feishu")
    return f if isinstance(f, dict) else {}


def config() -> dict[str, Any]:
    """生效配置（app_secret 已解密）。settings.yml 有这一段就以它为准。"""
    s = _stored()
    if s:
        app_id = str(s.get("app_id") or "").strip()
        secret = secret_box.decrypt(str(s.get("app_secret") or "")) if s.get("app_secret") else ""
    else:
        app_id = (os.environ.get("RST_FEISHU_APP_ID") or "").strip()
        secret = (os.environ.get("RST_FEISHU_APP_SECRET") or "").strip()
    domain = str(s.get("domain") or "feishu")
    role = str(s.get("default_role") or user_db.DEFAULT_ROLE)
    return {
        "app_id": app_id,
        "app_secret": secret,
        "domain": domain if domain in _HOSTS else "feishu",
        # 扫码登录开关：配了应用不等于要开放登录（有的客户只要私信 / 文档）。
        "login_enabled": bool(s.get("login_enabled", True)),
        # 没绑定过的飞书用户首次扫码时自动建号。
        "auto_provision": bool(s.get("auto_provision", True)),
        "default_role": role if role in user_db.ROLES else user_db.DEFAULT_ROLE,
        # 只允许这个企业（tenant_key）的人扫码；空 = 由自建应用的可用范围把关。
        "tenant_key": str(s.get("tenant_key") or "").strip(),
        # 回调地址的对外前缀，例如 https://copilot.example.com；空 = 按请求推断。
        "public_url": str(s.get("public_url") or "").strip().rstrip("/"),
    }


def credentials() -> tuple[str, str] | None:
    c = config()
    return (c["app_id"], c["app_secret"]) if c["app_id"] and c["app_secret"] else None


def open_base(cfg: dict[str, Any] | None = None) -> str:
    return _HOSTS[(cfg or config())["domain"]][0] + "/open-apis"


def passport_base(cfg: dict[str, Any] | None = None) -> str:
    return _HOSTS[(cfg or config())["domain"]][1]


def login_entitled() -> bool:
    """扫码登录是单点登录的一种，随 sso_oidc（企业版）。绑定账号、私信推送不受限。"""
    from . import license_state as ls
    return ls.premium_entitled("sso_oidc")


def login_available() -> bool:
    """登录页要不要显示「飞书扫码」：配了应用、开了登录、多用户部署、许可包含单点登录。"""
    return (bool(credentials()) and config()["login_enabled"] and user_db.enabled()
            and login_entitled())


def callback_url(request: Request, cfg: dict[str, Any] | None = None) -> str:
    cfg = cfg or config()
    if cfg["public_url"]:
        return cfg["public_url"] + _CALLBACK_PATH
    from . import session_auth

    scheme = "https" if session_auth.request_is_https(request) else "http"
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{scheme}://{host.split(',')[0].strip()}{_CALLBACK_PATH}"


# ─────────────────────────────── Open API ───────────────────────────────

def _ok(resp: httpx.Response, what: str) -> dict[str, Any]:
    """飞书 HTTP 200 + body.code=0 才算成功。返回整个 body（v2 token 接口的字段在顶层）。"""
    try:
        body = resp.json()
    except Exception as e:  # noqa: BLE001
        raise FeishuApiError(f"{what}: HTTP {resp.status_code}") from e
    code = body.get("code")
    if resp.status_code != 200 or code not in (0, None):
        msg = body.get("msg") or body.get("error_description") or body.get("error") or ""
        raise FeishuApiError(f"{what}: {code} {msg}".strip(), code if isinstance(code, int) else None)
    return body


_tenant_cache: dict[str, tuple[str, float]] = {}
_tenant_lock = asyncio.Lock()


async def tenant_token(app_id: str | None = None, app_secret: str | None = None) -> str:
    """tenant_access_token，缓存到过期前 5 分钟。显式传凭据时（设置页测试）不读也不写缓存。"""
    explicit = app_id is not None
    if not explicit:
        creds = credentials()
        if not creds:
            raise FeishuApiError("feishu app not configured")
        app_id, app_secret = creds
        hit = _tenant_cache.get(app_id)
        if hit and hit[1] > time.time():
            return hit[0]
    async with _tenant_lock:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            r = await client.post(f"{open_base()}/auth/v3/tenant_access_token/internal",
                                  json={"app_id": app_id, "app_secret": app_secret})
        body = _ok(r, "tenant_access_token")
        token = str(body.get("tenant_access_token") or "")
        if not token:
            raise FeishuApiError("tenant_access_token: empty")
        if not explicit:
            ttl = int(body.get("expire") or 7200)
            _tenant_cache[str(app_id)] = (token, time.time() + max(60, ttl - 300))
        return token


def reset_cache() -> None:
    _tenant_cache.clear()


async def exchange_code(code: str, redirect_uri: str) -> dict[str, Any]:
    """授权码 → 用户信息 {open_id, union_id, name, avatar_url, email, enterprise_email, tenant_key}。"""
    creds = credentials()
    if not creds:
        raise FeishuApiError("feishu app not configured")
    app_id, app_secret = creds
    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        tok = _ok(await client.post(f"{open_base()}/authen/v2/oauth/token", json={
            "grant_type": "authorization_code", "client_id": app_id, "client_secret": app_secret,
            "code": code, "redirect_uri": redirect_uri,
        }), "user_access_token")
        access = str(tok.get("access_token") or (tok.get("data") or {}).get("access_token") or "")
        if not access:
            raise FeishuApiError("user_access_token: empty")
        info = _ok(await client.get(f"{open_base()}/authen/v1/user_info",
                                    headers={"Authorization": f"Bearer {access}"}), "user_info")
    data = info.get("data") or {}
    if not data.get("open_id"):
        raise FeishuApiError("user_info: no open_id")
    return {k: str(data.get(k) or "") for k in (
        "open_id", "union_id", "name", "en_name", "avatar_url", "email", "enterprise_email", "tenant_key")}


async def send_card_to_user(open_id: str, card: dict[str, Any]) -> None:
    """以应用机器人身份给一个人发交互卡片。需要应用开启机器人能力、该用户在可用范围内。"""
    token = await tenant_token()
    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        r = await client.post(
            f"{open_base()}/im/v1/messages", params={"receive_id_type": "open_id"},
            headers={"Authorization": f"Bearer {token}"},
            json={"receive_id": open_id, "msg_type": "interactive",
                  "content": json.dumps(card, ensure_ascii=False)},
        )
    _ok(r, "im/v1/messages")


# ─────────────────────────────── 设置页接口 ───────────────────────────────

def snapshot(request: Request) -> dict[str, Any]:
    c = config()
    return {
        "configured": bool(c["app_id"] and c["app_secret"]),
        "source": "settings" if _stored() else ("env" if c["app_id"] else "none"),
        "app_id": c["app_id"],
        "app_secret_set": bool(c["app_secret"]),
        "domain": c["domain"],
        "login_enabled": c["login_enabled"],
        "login_entitled": login_entitled(),
        "auto_provision": c["auto_provision"],
        "default_role": c["default_role"],
        "tenant_key": c["tenant_key"],
        "public_url": c["public_url"],
        "callback_url": callback_url(request, c),
        "multi_user": user_db.enabled(),
        "bound_users": len(user_db.feishu_links()),
    }


class FeishuBody(BaseModel):
    app_id: str = ""
    app_secret: str | None = None   # None = 沿用已存的，"" = 清空
    domain: str = "feishu"
    login_enabled: bool = True
    auto_provision: bool = True
    default_role: str = "viewer"
    tenant_key: str = ""
    public_url: str = ""


class FeishuTestBody(BaseModel):
    app_id: str = ""
    app_secret: str | None = None


def _effective_secret(app_id: str, given: str | None) -> str:
    """表单没重填密钥时沿用已存的 —— 但只能给原来那个 app_id 用。"""
    if given is not None:
        return given.strip()
    c = config()
    if c["app_secret"] and app_id != c["app_id"]:
        raise ApiError("secret_reentry_required")
    return c["app_secret"]


@router.get("", dependencies=[require("config.manage")])
async def get_feishu(request: Request):
    return await asyncio.to_thread(snapshot, request)


@router.post("/test", dependencies=[require("config.manage")])
async def post_test(body: FeishuTestBody):
    app_id = body.app_id.strip() or config()["app_id"]
    secret = _effective_secret(app_id, body.app_secret)
    if not app_id or not secret:
        raise ApiError("feishu_app_not_configured")
    try:
        await tenant_token(app_id, secret)
        return {"ok": True}
    except (FeishuApiError, httpx.HTTPError) as e:
        logger.info("feishu_test_failed", extra={"error": str(e)[:200]})
        return {"ok": False, "error": str(e)[:300]}


@router.post("", dependencies=[require("config.manage")])
async def post_save(body: FeishuBody, request: Request):
    app_id = body.app_id.strip()
    secret = _effective_secret(app_id, body.app_secret)
    if body.domain not in _HOSTS:
        raise ApiError("feishu_domain_invalid", value=body.domain)
    if body.default_role not in user_db.ROLES:
        raise ApiError("feishu_role_invalid", value=body.default_role)
    public_url = body.public_url.strip().rstrip("/")
    if public_url and not public_url.startswith(("https://", "http://")):
        raise ApiError("feishu_public_url_invalid")
    data = gw_settings._load_yaml()
    data["feishu"] = {
        "app_id": app_id,
        "app_secret": secret_box.encrypt(secret) if secret else "",
        "domain": body.domain,
        "login_enabled": body.login_enabled,
        "auto_provision": body.auto_provision,
        "default_role": body.default_role,
        "tenant_key": body.tenant_key.strip(),
        "public_url": public_url,
    }
    p = gw_settings._yaml_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    reset_cache()
    audit.fire_and_forget(audit.write_event(
        "feishu_settings_save", user=current_user(request),
        extra={"app_id": app_id, "login_enabled": body.login_enabled,
               "auto_provision": body.auto_provision, "default_role": body.default_role},
    ))
    return await asyncio.to_thread(snapshot, request)
