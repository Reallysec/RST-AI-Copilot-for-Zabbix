# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
from __future__ import annotations
import logging
from typing import Any
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from backend.inspection import config as cfg
from backend.inspection import engine, store, scheduler
from backend import index_whitelist, zabbix_client
from backend.permissions import require
from backend.notify.config import _webhook_host

logger = logging.getLogger("rst.inspection.api")
router = APIRouter(prefix="/api/inspection", tags=["inspection"])

def _redact_channel(ch: dict[str, Any]) -> dict[str, Any]:
    """Same redaction as notify targets: the webhook URL (its path is the bot
    credential) and the signing secret never leave the server — only the host
    and set/unset flags. Blank fields sent back on save mean "keep"."""
    url = ch.get("webhook_url") or ""
    return {"id": ch.get("id"), "type": ch.get("type"), "webhook_url": "", "secret": "",
            "webhook_set": bool(url), "webhook_host": _webhook_host(url),
            "secret_set": bool(ch.get("secret"))}

def _masked_config(c: dict[str, Any]) -> dict[str, Any]:
    return {**c, "channels": [_redact_channel(ch) for ch in c.get("channels", [])]}

def _keeps(value: Any) -> bool:
    """Blank (or a pre-2.0.2 page's "ab***" mask) = keep the stored value."""
    v = str(value or "").strip()
    return not v or v.endswith("***")

class RunRequest(BaseModel):
    task_id: str | None = None

@router.get("/config", dependencies=[require("view")])
async def get_config() -> dict[str, Any]:
    return _masked_config(cfg.load())

@router.post("/config", dependencies=[require("config.manage")])
async def post_config(body: dict[str, Any]) -> dict[str, Any]:
    # 留空 = 沿用已存的 webhook / secret（接口从不回显明文）；clear_secret 才清空密钥。
    existing = {ch.get("id"): ch for ch in cfg.load().get("channels", []) if ch.get("id")}
    for ch in body.get("channels", []):
        saved_ch = existing.get(ch.get("id"))
        if saved_ch is None:
            if str(ch.get("secret") or "").endswith("***"):
                # 掩码值只能回填到已知渠道；新渠道必须提交真实 secret（或留空）
                raise HTTPException(
                    status_code=400,
                    detail="Masked secret cannot be resolved: unknown channel id — submit the real secret",
                )
            continue
        if _keeps(ch.get("webhook_url")):
            ch["webhook_url"] = saved_ch.get("webhook_url", "")
        if ch.pop("clear_secret", False):
            ch["secret"] = ""
        elif _keeps(ch.get("secret")):
            ch["secret"] = saved_ch.get("secret", "")
    try:
        saved = cfg.save(body)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    scheduler.reload()
    return _masked_config(saved)

@router.post("/run", dependencies=[require("job.run")])
async def run_now(req: RunRequest) -> dict[str, Any]:
    config = cfg.load()
    task = cfg.get_task(config, req.task_id) if req.task_id else None
    if req.task_id and not task:
        raise HTTPException(status_code=404, detail="task not found")
    if not task:  # ad-hoc：跑全部启用 checks，不推送
        task = {"id": "_manual", "name": "手动巡检", "host_group": "",
                "checks": [c["id"] for c in config["checks"] if c.get("enabled")],
                "template": "default", "channels": []}
        return await engine.run(task, config, notify_enabled=False)
    return await engine.run(task, config)

@router.get("/reports", dependencies=[require("view")])
async def list_reports(limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    return await store.list_reports(limit=limit, offset=offset)

@router.get("/reports/{report_id}", dependencies=[require("view")])
async def get_report(report_id: str) -> dict[str, Any]:
    rep = await store.get_report(report_id)
    if not rep:
        raise HTTPException(status_code=404, detail="report not found")
    return rep

@router.get("/item-keys", dependencies=[require("view")])
async def item_keys(host_group: str = "") -> list[str]:
    # No group named: with a whitelist active, "all" means all *allowed* groups.
    group_ids = (await zabbix_client.resolve_group_ids(host_group) if host_group
                 else await index_whitelist.allowed_groupids() or [])
    params: dict[str, Any] = {"output": ["key_", "name"]}
    if group_ids:
        params["groupids"] = group_ids
    items = await zabbix_client.get_client().call("item.get", params)
    seen: dict[str, None] = {}
    for it in items or []:
        k = it.get("key_")
        if k:
            seen.setdefault(k, None)
    return list(seen.keys())[:500]

@router.post("/test-notify", dependencies=[require("config.manage")])
async def test_notify(body: dict[str, Any]) -> dict[str, Any]:
    """Live probe for an inline feishu channel. The page gets no URL or secret
    back from GET /config, so blank fields resolve from the saved channel the
    same way POST /config does, otherwise the signature is wrong and the probe
    "succeeds" without reaching anyone. Failure is a normal answer here
    ({"ok": false, "error": ...}), not a 500 — same shape as
    /api/notify/targets/{id}/test."""
    from backend.api_errors import ApiError
    from backend.inspection import notify
    from backend.notify import feishu, outbox
    from backend.notify.errors import ChannelError

    # The page never holds the stored URL / secret; blank means "the saved one".
    saved = next((ch for ch in cfg.load().get("channels", []) if ch.get("id") == body.get("id")), {})
    url = saved.get("webhook_url", "") if _keeps(body.get("webhook_url")) else body["webhook_url"].strip()
    secret = "" if body.get("clear_secret") else (
        saved.get("secret", "") if _keeps(body.get("secret")) else body["secret"])
    if body.get("type", "feishu") != "feishu":
        return {"ok": False, "error": "unsupported channel type"}
    demo = {"id": "test", "task_name": "连通性测试", "severity_max": "low",
            "status": "ok", "findings_count": 0, "summary": "这是一条测试通知。"}
    try:
        await feishu.send(url, notify.render_feishu_card(demo),
                          secret=secret or None)
    except (ChannelError, ApiError) as e:
        return {"ok": False, "error": outbox._scrub(e, 400)}
    return {"ok": True}
