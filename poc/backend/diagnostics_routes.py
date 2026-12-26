# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Remote diagnostics: ping / traceroute from the Zabbix server or proxy.

POST /api/diagnostics/run is two-step, like a maintenance change:
  1. body {action, hostid}                → preview + single-use confirm_token
  2. body {action, hostid, confirm_token} → script.execute, returns the output

Guards: admin/analyst
only; actions map to an allowlist of Zabbix global script NAMES (no free-form commands, and the script must run on server/proxy,
never on the agent); every prepare/run/failure is audited; executions are
rate limited per user (fallback per IP).
"""

from __future__ import annotations

import os
import secrets
import time
from collections import deque

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from . import audit, index_whitelist
from .permissions import require
from .api_errors import ApiError, zabbix_error
from .auth import client_ip_from_request, current_user
from .zabbix_client import execute_script, find_script, get_client

router = APIRouter()

CONFIRM_TTL_S = 120
_EXEC_ON = {"1": "Zabbix server", "2": "Zabbix server (proxy)"}  # 0 = agent → refused
_SCOPE_MANUAL_HOST = "2"


def allowlist() -> dict[str, str]:
    """action → Zabbix global script name (Zabbix ships "Ping" / "Traceroute")."""
    return {
        "ping": os.environ.get("RST_DIAG_SCRIPT_PING", "Ping"),
        "traceroute": os.environ.get("RST_DIAG_SCRIPT_TRACEROUTE", "Traceroute"),
    }


def _rpm() -> int:
    try:
        return max(1, int(os.environ.get("RST_DIAG_RPM", "5")))
    except ValueError:
        return 5


# token → {user, action, hostid, scriptid, host, expires}
_pending: dict[str, dict] = {}
# user key → recent execution timestamps
_runs: dict[str, deque] = {}


def _user_key(request: Request) -> str:
    u = current_user(request)
    return f"user:{u['username']}" if u else f"ip:{client_ip_from_request(request) or '?'}"


def _rate_ok(key: str, now: float) -> bool:
    q = _runs.setdefault(key, deque())
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= _rpm():
        return False
    q.append(now)
    return True


class DiagRequest(BaseModel):
    action: str
    hostid: str
    confirm_token: str | None = None


def _audit(event: str, request: Request, outcome: str = "success", error: str | None = None, **extra):
    audit.fire_and_forget(audit.write_event(
        event, user=current_user(request), outcome=outcome, error=error, extra=extra))


@router.get("/api/diagnostics/actions", dependencies=[require("view")])
async def diagnostics_actions():
    return {"actions": [{"action": a, "script": s} for a, s in allowlist().items()],
            "confirm_ttl_s": CONFIRM_TTL_S, "rate_per_min": _rpm()}


@router.post("/api/diagnostics/run", dependencies=[require("script.execute")])
async def diagnostics_run(req: DiagRequest, request: Request):
    event = "diagnostics_run" if req.confirm_token else "diagnostics_prepare"
    try:
        return await _run(req, request)
    except HTTPException as e:  # every refusal is audited too
        _audit(event, request, "fail", str(e.detail), action=req.action, hostid=req.hostid,
               status=e.status_code)
        raise


async def _run(req: DiagRequest, request: Request) -> dict:
    names = allowlist()
    if req.action not in names:
        raise HTTPException(status_code=400, detail=f"action 只能是: {', '.join(names)}")
    if not (req.hostid.isascii() and req.hostid.isdigit()):
        raise HTTPException(status_code=400, detail="hostid 必须是数字")
    now = time.time()
    for t in [t for t, p in _pending.items() if p["expires"] < now]:
        _pending.pop(t, None)
    user = _user_key(request)

    if not req.confirm_token:
        return await _prepare(req, request, names[req.action], user, now)

    p = _pending.get(req.confirm_token)
    if not p or p["user"] != user or p["action"] != req.action or p["hostid"] != req.hostid:
        raise HTTPException(status_code=409, detail="确认令牌无效或已过期，请重新发起")
    if not _rate_ok(user, now):
        raise HTTPException(status_code=429, detail=f"远程诊断每分钟最多 {_rpm()} 次")
    _pending.pop(req.confirm_token, None)  # single use

    started = time.perf_counter()
    try:
        res = await execute_script(p["scriptid"], req.hostid)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"在 {p['host']} 上执行 {p['script']} 失败: {e}")
    output = str(res.get("value") or "")
    _audit("diagnostics_run", request, action=req.action, hostid=req.hostid, host=p["host"],
           script=p["script"], output=output[:2000],
           duration_ms=int((time.perf_counter() - started) * 1000))
    return {"action": req.action, "hostid": req.hostid, "host": p["host"],
            "response": res.get("response"), "output": output}


async def _prepare(req: DiagRequest, request: Request, script_name: str, user: str, now: float) -> dict:
    try:
        hosts = []
        # A host outside RST_INDEX_WHITELIST gets the same 404 as a missing one.
        if await index_whitelist.host_allowed(req.hostid):
            hosts = await get_client().call("host.get", {
                "output": ["hostid", "name", "proxyid"], "hostids": [req.hostid],
                "selectInterfaces": ["ip", "main"],
            }) or []
        script = await find_script(script_name)
    except Exception as e:  # noqa: BLE001
        raise zabbix_error(e, context="diagnostics") from e
    if not hosts:
        raise HTTPException(status_code=404, detail=f"主机 {req.hostid} 不存在")
    if not script:
        raise HTTPException(status_code=404, detail=f"Zabbix 中没有名为 '{script_name}' 的全局脚本")
    # scope 2 = manual host action; an action-operation (1) or event-action (4)
    # script would only fail later inside script.execute with a vaguer error.
    if str(script.get("scope")) != _SCOPE_MANUAL_HOST:
        raise ApiError("diagnostics_script_scope_invalid", status_code=403, script=script_name)
    if str(script.get("type")) != "0" or str(script.get("execute_on")) not in _EXEC_ON:
        raise HTTPException(status_code=403, detail=f"脚本 '{script_name}' 必须是在 server/proxy 上执行的 Script 类型")
    h = hosts[0]
    ip = next((i.get("ip") for i in h.get("interfaces") or [] if str(i.get("main")) == "1"), None)
    proxied = str(h.get("proxyid") or "0") != "0"
    token = secrets.token_urlsafe(24)
    _pending[token] = {"user": user, "action": req.action, "hostid": req.hostid,
                       "scriptid": str(script["scriptid"]), "script": script_name,
                       "host": h.get("name"), "expires": now + CONFIRM_TTL_S}
    _audit("diagnostics_prepare", request, action=req.action, hostid=req.hostid,
           host=h.get("name"), script=script_name)
    return {"confirm_required": True, "confirm_token": token, "expires_in": CONFIRM_TTL_S,
            "action": req.action, "host": {"hostid": req.hostid, "name": h.get("name"), "ip": ip},
            "script": script_name,
            "runs_on": "Zabbix proxy" if proxied and str(script["execute_on"]) == "2" else "Zabbix server"}
