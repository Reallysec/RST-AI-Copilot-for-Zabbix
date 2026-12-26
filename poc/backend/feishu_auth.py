# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""飞书账号绑定，以及扫码登录的授权流程。登录本身是企业版（ee/feishu_login.py）。

  POST   /api/auth/feishu/start?mode=login|bind  → {authorize_url, app_id, redirect_uri, state, qr_origin}
  GET    /api/auth/feishu/callback?code&state    飞书回跳；成功种会话 / 写绑定后 302 回 SPA
  POST   /api/auth/feishu/unbind                 解绑自己的飞书
  DELETE /api/users/{username}/feishu            管理员解绑某个账号

授权码走飞书 passport 的 OAuth 授权页。登录页内嵌的二维码（飞书官方 QRLogin SDK）
扫码后也是跳到同一个授权地址，所以两种入口共用这一套 start / callback。

账号映射：飞书 open_id ↔ 本地账号，一对一（user_db.feishu_links）。
  - 已绑定 → 登录为绑定的账号（角色照旧从账号读，停用的账号进不来）。
  - 未绑定 + 开了自动建号 → 新建账号（默认角色、随机不可用密码）。
  - **从不**按邮箱 / 姓名去认领已有账号：飞书里的邮箱字段由企业自己填，拿它认领
    已有账号等于让任何能改自己飞书邮箱的人接管同名账号。要把已有账号连上飞书，
    走「我的账户 → 绑定飞书」。

CSRF：state 是 HMAC 签名的 {mode, nonce, user, exp}，nonce 同时种在一个只对回调
路径可见的短 cookie 里 —— 回调时两者必须一致，别人发来的回调链接在你的浏览器里
对不上 nonce。绑定模式下还要求回调时的登录用户就是发起绑定的那个人。
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from typing import Any, Literal
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse

from . import audit, ee_loader, feishu_app, session_auth, session_store, user_db
from .api_errors import ApiError
from .auth import client_ip_from_request, current_user
from .permissions import require

logger = logging.getLogger("rst.feishu_auth")
router = APIRouter()

_STATE_COOKIE = "rst_zabbix_fs_state"  # product-specific, see session_auth.COOKIE_NAME
_STATE_TTL_S = 600
_SPA_BASE = "/v2"


def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _sign(payload: str) -> str:
    return _b64e(hmac.new(session_store.signing_key(), b"feishu-state." + payload.encode(),
                          hashlib.sha256).digest())


def make_state(mode: str, nonce: str, user: str = "", now: float | None = None) -> str:
    body = _b64e(json.dumps({"m": mode, "n": nonce, "u": user,
                             "e": int((now or time.time()) + _STATE_TTL_S)}).encode())
    return f"{body}.{_sign(body)}"


def read_state(state: str, now: float | None = None) -> dict[str, Any] | None:
    try:
        body, sig = state.split(".")
        if not hmac.compare_digest(sig, _sign(body)):
            return None
        data = json.loads(_b64d(body))
        if (now or time.time()) >= int(data["e"]) or data.get("m") not in ("login", "bind"):
            return None
        return data
    except Exception:  # noqa: BLE001 — anything unparseable is not our state
        return None


def _back(mode: str, *, error: str | None = None, ok: bool = False) -> str:
    """回 SPA 的地址（SPA 挂在 /v2 下，见 main.py）。错误只带码，文案在前端按界面语言出。"""
    page = "/profile" if mode == "bind" else ("/" if ok and not error else "/login")
    base = _SPA_BASE + page
    if error:
        return f"{base}?{urlencode({'feishu_error': error})}"
    if mode == "bind":
        return f"{base}?feishu=bound"
    return base


def _redirect(url: str) -> RedirectResponse:
    resp = RedirectResponse(url, status_code=302)
    resp.delete_cookie(_STATE_COOKIE, path="/api/auth/feishu")
    return resp


def _login_module():
    """扫码登录的实现；许可不含单点登录、或开源版里没有时是 None。绑定账号不需要它。"""
    return ee_loader.load_ee("feishu_login") if feishu_app.login_entitled() else None


def _session_username(request: Request) -> str:
    u = current_user(request) or {}
    name = str(u.get("username") or "")
    # 只有本地账号（密码会话）能绑定：SSO 代理头身份 / 运维令牌没有 user_db 账号。
    if not name or u.get("source") != "password" or user_db.get(name) is None:
        return ""
    return name


@router.post("/api/auth/feishu/start")
async def feishu_start(request: Request, mode: Literal["login", "bind"] = Query("login")):
    cfg = feishu_app.config()
    if not (cfg["app_id"] and cfg["app_secret"]) or not user_db.enabled():
        raise ApiError("feishu_login_not_enabled", 404)
    user = ""
    if mode == "login":
        if not cfg["login_enabled"] or _login_module() is None:
            raise ApiError("feishu_login_not_enabled", 404)
    else:
        user = _session_username(request)
        if not user:
            raise ApiError("login_required", 401)
    nonce = secrets.token_urlsafe(16)
    state = make_state(mode, nonce, user)
    redirect_uri = feishu_app.callback_url(request, cfg)
    passport = feishu_app.passport_base(cfg)
    authorize_url = f"{passport}/suite/passport/oauth/authorize?" + urlencode({
        "client_id": cfg["app_id"], "redirect_uri": redirect_uri,
        "response_type": "code", "state": state,
    })
    resp = JSONResponse({"authorize_url": authorize_url, "app_id": cfg["app_id"],
                         "redirect_uri": redirect_uri, "state": state, "qr_origin": passport})
    resp.set_cookie(_STATE_COOKIE, nonce, max_age=_STATE_TTL_S, httponly=True, samesite="lax",
                    secure=session_auth.request_is_https(request), path="/api/auth/feishu")
    return resp


@router.get("/api/auth/feishu/callback")
async def feishu_callback(request: Request, code: str = "", state: str = ""):
    data = read_state(state)
    mode = (data or {}).get("m") or "login"
    if not data or not hmac.compare_digest(str(data.get("n") or ""),
                                           request.cookies.get(_STATE_COOKIE, "")):
        return _redirect(_back(mode, error="state_invalid"))
    if not code:  # 用户在授权页点了「拒绝」
        return _redirect(_back(mode, error="denied"))
    cfg = feishu_app.config()
    login = _login_module() if mode == "login" else None
    if not feishu_app.credentials() or not user_db.enabled() or (
            mode == "login" and not (cfg["login_enabled"] and login is not None)):
        return _redirect(_back(mode, error="not_enabled"))
    ip = client_ip_from_request(request) or "unknown"
    try:
        ident = await feishu_app.exchange_code(code, feishu_app.callback_url(request, cfg))
    except (feishu_app.FeishuApiError, httpx.HTTPError) as e:
        logger.warning("feishu_exchange_failed", extra={"client_ip": ip, "error": str(e)[:200]})
        return _redirect(_back(mode, error="exchange_failed"))
    if cfg["tenant_key"] and ident.get("tenant_key") != cfg["tenant_key"]:
        logger.warning("feishu_tenant_mismatch", extra={"client_ip": ip})
        return _redirect(_back(mode, error="tenant_mismatch"))

    if mode == "bind":
        me = _session_username(request)
        if not me or me != data.get("u"):
            return _redirect(_back(mode, error="state_invalid"))
        try:
            await asyncio.to_thread(user_db.link_feishu, me, ident)
        except user_db.UserDbError as e:
            return _redirect(_back(mode, error="already_bound" if e.status == 409 else "bind_failed"))
        audit.fire_and_forget(audit.write_event(
            "feishu_bind", user=current_user(request), extra={"feishu_name": ident.get("name")}))
        return _redirect(_back(mode))

    return await login.sign_in(request, cfg, ident, ip)


@router.post("/api/auth/feishu/unbind")
async def feishu_unbind(request: Request):
    me = _session_username(request)
    if not me:
        raise ApiError("login_required", 401)
    removed = await asyncio.to_thread(user_db.unlink_feishu, me)
    if removed:
        audit.fire_and_forget(audit.write_event("feishu_unbind", user=current_user(request)))
    return {"ok": True}


@router.delete("/api/users/{username}/feishu", dependencies=[require("user.manage")])
async def feishu_unbind_user(username: str, request: Request):
    if user_db.get(username) is None:
        raise HTTPException(status_code=404, detail=f"用户 {username.strip()} 不存在")
    removed = await asyncio.to_thread(user_db.unlink_feishu, username)
    if removed:
        audit.fire_and_forget(audit.write_event(
            "feishu_unbind", user=current_user(request), extra={"target": username.strip()}))
    from .auth_routes import _users_payload

    return await asyncio.to_thread(_users_payload)
