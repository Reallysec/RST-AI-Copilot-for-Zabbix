# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""/api/me, password login, and user management routes."""

from __future__ import annotations

import asyncio
import logging
import os

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from .api_errors import ApiError
from pydantic import BaseModel, Field

from . import audit, feishu_app, session_auth, session_store, user_db
from .permissions import permissions_of, require, require_auditor_entitled
from . import license_state as ls
from .auth import (
    client_ip_from_request,
    current_user,
    effective_role,
    sso_enabled,
)

logger = logging.getLogger("rst.auth_routes")
router = APIRouter()

_MIN_PASSWORD = 8
# Password hashing is slow on purpose; it must not take every worker thread.
_HASHING = asyncio.Semaphore(4)


class LoginRequest(BaseModel):
    username: str = Field(max_length=256)
    password: str = Field(max_length=1024)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(max_length=1024)
    new_password: str = Field(max_length=1024)


class UserCreateRequest(BaseModel):
    username: str
    password: str
    role: str


class UserUpdateRequest(BaseModel):
    """Every field optional — only what is sent is changed."""
    password: str | None = None
    role: str | None = None
    disabled: bool | None = None


def _user_error(e: user_db.UserDbError) -> HTTPException:
    return HTTPException(status_code=e.status, detail=str(e))


@router.get("/api/me")
async def whoami(request: Request):
    """Identity, role and auth mode, for the SPA to decide what to render.
    `permissions` drives the UI (useCan); hiding is a courtesy — the backend refuses again regardless."""
    u = current_user(request)
    # Anonymous under password login: nothing until signed in.
    perms = frozenset() if (u is None and session_auth.login_enabled()) else permissions_of(request)
    return {
        "authenticated": u is not None,
        "user": u,
        "sso_enabled": sso_enabled(),
        "login_enabled": session_auth.login_enabled(),
        "is_admin": "user.manage" in perms,
        "permissions": sorted(perms),
        "role": effective_role(request),
        "multi_user": user_db.enabled(),
        "logout_url": os.environ.get("RST_SSO_LOGOUT_URL", "/oauth2/sign_out"),
        # Reachable without a session — anonymous callers don't get the version.
        "app_version": ls.APP_VERSION if u is not None else None,
        # 飞书：登录页要不要放「飞书扫码」，以及当前账号绑定的飞书身份。
        "feishu": {
            "login": feishu_app.login_available(),
            "configured": feishu_app.credentials() is not None,
            "bound": _feishu_public(u),
        },
    }


def _feishu_public(u: dict | None) -> dict | None:
    """当前用户绑定的飞书身份里可以给前端看的部分（不含 union_id / tenant_key）。"""
    name = str((u or {}).get("username") or "")
    if not name or (u or {}).get("source") != "password":
        return None
    link = user_db.feishu_of(name)
    if not link:
        return None
    return {"name": link["name"], "avatar_url": link["avatar_url"], "bound_at": link["bound_at"]}


@router.post("/api/auth/login")
async def auth_login(req: LoginRequest, request: Request):
    """Exchange a password for a session cookie. 404 when login is off, so an
    SSO / Basic-Auth deployment does not advertise a second way in."""
    if not session_auth.login_enabled():
        raise HTTPException(status_code=404, detail="未启用密码登录。")
    ip = client_ip_from_request(request) or "unknown"
    # A statement about the deployment, not this attempt: before throttle/verify.
    if session_auth.default_password_blocks(request, req.username):
        logger.warning("login_refused_default_password", extra={"client_ip": ip})
        raise HTTPException(status_code=403, detail=(
            "该账号仍在使用出厂默认密码，禁止远程登录。请在本机登录后修改密码，"
            "或设置 RST_ADMIN_PASSWORD_HASH（临时放行：RST_ALLOW_DEFAULT_PASSWORD=1）。"
        ))
    if session_auth.throttled(ip, req.username):
        raise HTTPException(status_code=429, detail="登录失败次数过多，请稍后再试。")
    # Counted before the slow hash, or parallel guesses all pass the check above.
    session_auth.record_failure(ip, req.username)
    async with _HASHING:
        ok = await asyncio.to_thread(session_auth.verify_credentials, req.username, req.password)
    if not ok:
        logger.warning("login_failed", extra={"client_ip": ip})
        raise HTTPException(status_code=401, detail="用户名或密码错误。")
    session_auth.clear_failures(ip, req.username)
    username = str((user_db.get(req.username) or {}).get("username") or req.username.strip())
    resp = JSONResponse({"ok": True, "username": username, "role": user_db.role_of(username)})
    session_auth.set_session_cookie(resp, request, username)
    logger.info("login_ok", extra={"client_ip": ip})
    # The cookie is not on this request yet — attribute explicitly.
    audit.fire_and_forget(audit.write_event("login", user={"username": username}))
    return resp


@router.post("/api/auth/logout")
async def auth_logout(request: Request):
    """Withdraw the session server-side, not just the cookie."""
    user = current_user(request)
    session_auth.revoke_session(request)
    resp = JSONResponse({"ok": True})
    session_auth.clear_session_cookie(resp)
    if user:
        audit.fire_and_forget(audit.write_event("logout", user=user))
    return resp


@router.post("/api/auth/password")
async def auth_change_password(req: PasswordChangeRequest, request: Request):
    """Change your own password (any role). Needs the current password; drops
    every other session of the account and re-issues this one."""
    user = current_user(request) or {}
    name = str(user.get("username") or "")
    if not name or user.get("source") != "password":
        raise HTTPException(status_code=403, detail="当前登录方式不支持在此修改密码。")
    ip = client_ip_from_request(request) or "unknown"
    if session_auth.throttled(ip, name):
        raise HTTPException(status_code=429, detail="登录失败次数过多，请稍后再试。")
    session_auth.record_failure(ip, name)
    async with _HASHING:
        ok = await asyncio.to_thread(session_auth.verify_credentials, name, req.current_password)
    if not ok:
        raise HTTPException(status_code=401, detail="当前密码不正确。")
    session_auth.clear_failures(ip, name)
    if len(req.new_password) < _MIN_PASSWORD:
        raise HTTPException(status_code=400, detail=f"新密码至少 {_MIN_PASSWORD} 位。")
    new_hash = await asyncio.to_thread(session_auth.hash_password, req.new_password)
    try:
        await asyncio.to_thread(user_db.update_user, name, password_hash=new_hash)
    except user_db.UserDbError as e:
        raise _user_error(e)
    session_store.revoke_all(name)
    resp = JSONResponse({"ok": True})
    session_auth.set_session_cookie(resp, request, name)
    audit.fire_and_forget(audit.write_event("password_change", user=user))
    return resp


# ─────────────────────────── user management ───────────────────────────


def _users_payload() -> dict:
    links = user_db.feishu_links()
    users = [{**u, "feishu": ({"name": links[u["username"]]["name"],
                               "avatar_url": links[u["username"]]["avatar_url"],
                               "bound_at": links[u["username"]]["bound_at"]}
                              if u["username"] in links else None)}
             for u in user_db.list_users()]
    return {"users": users, "roles": list(user_db.ROLES),
            "multi_user": user_db.enabled()}


@router.get("/api/users", dependencies=[require("user.manage")])
async def users_list(request: Request):
    return await asyncio.to_thread(_users_payload)


@router.post("/api/users", dependencies=[require("user.manage")])
async def users_create(req: UserCreateRequest, request: Request):
    require_auditor_entitled(req.role)
    if len(req.password) < _MIN_PASSWORD:
        raise HTTPException(status_code=400, detail=f"密码至少 {_MIN_PASSWORD} 位。")
    password_hash = await asyncio.to_thread(session_auth.hash_password, req.password)
    try:
        await asyncio.to_thread(user_db.create_user, req.username, password_hash, req.role)
    except user_db.UserDbError as e:
        raise _user_error(e)
    audit.fire_and_forget(audit.write_event(
        "user_create", user=current_user(request),
        extra={"target": req.username.strip(), "role": req.role}))
    return await asyncio.to_thread(_users_payload)


@router.patch("/api/users/{username}", dependencies=[require("user.manage")])
async def users_update(username: str, req: UserUpdateRequest, request: Request):
    """Change role, suspend, or reset password. Suspend / reset drop the
    account's sessions; a role change needs no re-login (roles are read live)."""
    require_auditor_entitled(req.role)
    me = str((current_user(request) or {}).get("username") or "")
    if req.disabled and username.strip() == me:
        raise HTTPException(status_code=400, detail="不能停用自己的账号。")
    if req.password is not None and len(req.password) < _MIN_PASSWORD:
        raise HTTPException(status_code=400, detail=f"密码至少 {_MIN_PASSWORD} 位。")
    password_hash = (await asyncio.to_thread(session_auth.hash_password, req.password)
                     if req.password is not None else None)
    try:
        await asyncio.to_thread(
            user_db.update_user, username,
            password_hash=password_hash, role=req.role, disabled=req.disabled,
        )
    except user_db.UserDbError as e:
        raise _user_error(e)
    if req.disabled or req.password is not None:
        session_store.revoke_all(username.strip())
    audit.fire_and_forget(audit.write_event(
        "user_update", user=current_user(request),
        extra={"target": username.strip(), "role": req.role, "disabled": req.disabled,
               "password_reset": req.password is not None}))
    return await asyncio.to_thread(_users_payload)


@router.delete("/api/users/{username}", dependencies=[require("user.manage")])
async def users_delete(username: str, request: Request):
    me = str((current_user(request) or {}).get("username") or "")
    if username.strip() == me:
        raise HTTPException(status_code=400, detail="不能删除自己的账号。")
    try:
        await asyncio.to_thread(user_db.delete_user, username)
    except user_db.UserDbError as e:
        raise _user_error(e)
    session_store.revoke_all(username.strip())
    audit.fire_and_forget(audit.write_event(
        "user_delete", user=current_user(request), extra={"target": username.strip()}))
    return await asyncio.to_thread(_users_payload)
