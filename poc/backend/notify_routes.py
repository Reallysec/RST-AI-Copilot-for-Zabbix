# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Notify configuration + delivery-status API, plus the push exits that use it.

/api/notify/*: reads are open, writes are admin-only — the notify config holds
credentials (webhook URLs, bot secrets, SMTP password). `PUT /api/notify/smtp`
with a new host and no password would otherwise let anyone send the next report
mail, with the stored SMTP credentials, to a server of their choice.

Also here (they only exist to feed the outbox):
  POST /api/investigate-alert/notify   调查结论 → 推送
  POST /api/triage/escalate            升级 → 值班推送
  POST /api/report/to-feishu           调查报告 → 飞书云文档 + 群卡片

The router's lifespan runs the outbox worker, so main.py only needs include_router.

The three push routes take their body as a FastAPI Body param, not
``await request.json()``: FastAPI only parses JSON for a JSON content-type, so a
cross-site ``text/plain`` form post (no CORS preflight) can't trigger a push
under cookie-based SSO.
"""

from __future__ import annotations

import os
import time
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, Body, Request
from pydantic import BaseModel

from .permissions import require
from .route_guards import require_feature
from .field_masking import mask_doc
from .notify import channels, config, outbox
from .notify import payload as payload_mod
from . import audit, ee_loader, output_lang
from .auth import current_user
from .api_errors import ApiError
from .notify.errors import ChannelError


@asynccontextmanager
async def _lifespan(_app):
    outbox.start()
    yield
    await outbox.stop()


router = APIRouter(tags=["notify"], lifespan=_lifespan)


def _mask_text(text: str) -> str:
    return mask_doc({"text": text}).get("text", text)


class ScheduleIn(BaseModel):
    periods: list[str] = []
    hour: int = 9
    tz: str = "Asia/Shanghai"
    alert_severity_threshold: str | None = None


class TargetIn(BaseModel):
    id: str | None = None
    channel: str = "feishu"
    name: str
    # webhook 渠道必填；邮件目标用 recipients。两者的校验在 config 里按 channel 分流。
    webhook_url: str = ""
    recipients: list[str] = []
    secret: str | None = None
    clear_secret: bool = False
    periods: list[str] = []
    alert_severity_threshold: str = "high"
    enabled: bool = True


class SmtpIn(BaseModel):
    host: str
    port: int = 587
    security: str = "starttls"
    username: str = ""
    password: str | None = None
    clear_password: bool = False
    from_addr: str
    from_name: str = ""


@router.get("/api/notify/config", dependencies=[require("view")])
async def get_notify_config() -> dict[str, Any]:
    cfg = await config.get_config(redact=True)
    cfg["channels"] = [
        {"kind": k, "label": channels.LABELS[k], "signature": channels.supports_signature(k)}
        for k in channels.KINDS
    ]
    return cfg


@router.put("/api/notify/schedule", dependencies=[require("config.manage")])
async def put_schedule(body: ScheduleIn, request: Request) -> dict[str, Any]:
    saved = await config.save_schedule(body.model_dump())
    report_scheduler = ee_loader.load_ee("report_scheduler")
    if report_scheduler is not None:
        report_scheduler.reload()  # the saved hour / tz / periods take effect now
    return saved


@router.post("/api/notify/targets", dependencies=[require("config.manage")])
async def upsert_target(body: TargetIn, request: Request) -> dict[str, Any]:
    return await config.upsert_target(body.model_dump())


@router.delete("/api/notify/targets/{target_id}", dependencies=[require("config.manage")])
async def delete_target(target_id: str, request: Request) -> dict[str, Any]:
    if not await config.delete_target(target_id):
        raise ApiError("notify_target_not_found", 404)
    return await config.get_config(redact=True)


@router.put("/api/notify/egress", dependencies=[require("config.manage")])
async def put_egress(body: dict[str, Any], request: Request) -> dict[str, Any]:
    """Extra allowed webhook hosts / IPs / CIDRs per IM channel (private IM)."""
    egress = await config.save_egress(body)
    audit.fire_and_forget(audit.write_event(
        "notify_egress_save", user=current_user(request),
        extra={k: len(v) for k, v in egress.items()},
    ))
    return {"egress": egress}


@router.put("/api/notify/smtp", dependencies=[require("config.manage")])
async def put_smtp(body: SmtpIn, request: Request) -> dict[str, Any]:
    return await config.save_smtp(body.model_dump())


@router.post("/api/notify/deliveries/{delivery_id}/retry", dependencies=[require("notify.push")])
async def retry_delivery(delivery_id: str, request: Request) -> dict[str, Any]:
    """Requeue a delivery — dead letters are why this exists: once the webhook /
    SMTP password is fixed, the failed reports shouldn't need re-sending by hand."""
    if not await outbox.requeue(delivery_id):
        raise ApiError("delivery_not_retryable", 409)
    return {"ok": True}


@router.post("/api/notify/targets/{target_id}/test", dependencies=[require("config.manage")])
async def test_target(target_id: str, request: Request) -> dict[str, Any]:
    """Send a sample message now (bypasses the outbox) so the UI gets a live result."""
    target = await config.get_target_raw(target_id)
    if target is None:
        raise ApiError("notify_target_not_found", 404)
    kind = target.get("channel")
    event = payload_mod.from_alert({
        "severity": "info",
        "rule_name": output_lang.t("测试通知", "Test notification"),
        "recommendation": output_lang.t(
            "这是一条来自 RST AI Copilot for Zabbix 的测试消息，收到即链路正常。",
            "This is a test message from RST AI Copilot for Zabbix. If you received it, delivery works."),
    })
    try:
        await channels.send(kind, target, channels.render(kind, event))
        return {"ok": True}
    except (ChannelError, ApiError) as e:
        # 连不通是这个接口的正常答案之一，不是 500 —— 前端要拿这句话显示给人看。
        return {"ok": False, "error": outbox._scrub(e, 400)}


@router.get("/api/notify/deliveries", dependencies=[require("view")])
async def list_deliveries(kind: str | None = None, status: str | None = None,
                          ref: str | None = None, limit: int = 50) -> dict[str, Any]:
    return {"deliveries": await outbox.list_deliveries(kind=kind, status=status, ref=ref, limit=limit)}


# ─────────────── /api/investigate-alert/notify (推送调查结论) ───────────────


@router.post("/api/investigate-alert/notify", dependencies=[require("notify.push")])
async def investigate_alert_notify(body: Any = Body(None)) -> dict[str, Any]:
    """Push an investigation conclusion to the targets whose severity threshold
    it meets. Same path as problem push (outbox), so subject values are masked on
    egress. Returns how many targets it reached (0 = none configured / matched)."""
    inv = body.get("investigation") if isinstance(body, dict) else None
    if not isinstance(inv, dict) or not inv:
        raise ApiError("investigation_empty")

    assets = inv.get("affected_assets") or []
    subj_field = subj_value = None
    if assets and isinstance(assets[0], dict):
        subj_field = assets[0].get("type")
        subj_value = assets[0].get("id")
    actions = inv.get("recommended_actions") or []
    alert = {
        "severity": inv.get("severity", "info"),
        "rule_name": inv.get("alert_type") or output_lang.t("调查结论", "Investigation findings"),
        "attack_intent": inv.get("alert_type"),
        "subject_field": subj_field,
        "subject_value": subj_value,
        "summary": inv.get("summary") if actions else None,
        "recommendation": actions[0] if actions else inv.get("summary"),
    }
    try:
        n = await outbox.dispatch_alert(alert, f"investigate:{int(time.time() * 1000)}")
    except Exception as e:  # noqa: BLE001
        raise ApiError("push_failed", 500, reason=e)
    return {"dispatched": n}


# ─────────────── /api/triage/escalate (升级 → 值班推送) ───────────────


@router.post("/api/triage/escalate", dependencies=[require("notify.push")])
async def triage_escalate(body: Any = Body(None)) -> dict[str, Any]:
    """Notify on-call targets that a triage cluster was escalated (升级)."""
    cluster = body.get("cluster") if isinstance(body, dict) else None
    if not isinstance(cluster, dict) or not cluster:
        raise ApiError("cluster_empty")

    intent = cluster.get("attack_intent")
    if not intent or intent == "unknown":
        intent = cluster.get("rule_id") or output_lang.t("故障聚类", "Problem cluster")
    rank = cluster.get("priority_rank")
    rule_name = (
        output_lang.t(f"[升级 #{rank}] {intent}", f"[Escalated #{rank}] {intent}")
        if rank is not None and rank != 9999
        else output_lang.t(f"[升级] {intent}", f"[Escalated] {intent}")
    )
    count = cluster.get("count")
    alert = {
        "severity": cluster.get("severity", "info"),
        "rule_name": rule_name,
        "attack_intent": cluster.get("attack_intent"),
        "subject_field": cluster.get("subject_field"),
        "subject_value": cluster.get("subject_value"),
        "count": count,
        "last_seen": cluster.get("last_seen"),
        "recommendation": cluster.get("recommendation") or (
            output_lang.t(f"{count} 条故障，已由值班员升级，请跟进处理。",
                          f"{count} problems escalated by an operator. On-call, please follow up.")
            if count else
            output_lang.t("已由值班员升级，请跟进处理。", "Escalated by an operator. On-call, please follow up.")
        ),
    }
    # Timestamped ref so re-escalating the same cluster isn't deduped away.
    ref = f"escalate:{cluster.get('cluster_id') or 'x'}:{int(time.time() * 1000)}"
    try:
        n = await outbox.dispatch_alert(alert, ref)
    except Exception as e:  # noqa: BLE001
        raise ApiError("push_failed", 500, reason=e)
    return {"dispatched": n}


# ─────────────── /api/report/to-feishu (报告转发飞书) ───────────────


@router.post("/api/report/to-feishu", dependencies=[require("notify.push")])
async def report_to_feishu(body: Any = Body(None)) -> dict[str, Any]:
    """Forward an investigation REPORT to Feishu — as a cloud Docs page (full
    report) and/or a group card (summary + doc link) to the feishu targets. Either
    half degrades to an error string if unconfigured."""
    require_feature("incident_report")
    if not isinstance(body, dict):
        raise ApiError("body_not_object")
    title = str(body.get("title") or output_lang.t("故障调查报告", "Problem investigation report"))
    markdown = str(body.get("markdown") or "")
    if not markdown.strip():
        raise ApiError("markdown_empty")
    # Feishu is a third-party SaaS: same egress masking as problem push.
    title = _mask_text(title)
    markdown = _mask_text(markdown)
    to_doc = bool(body.get("to_doc", True))
    to_group = bool(body.get("to_group", True))
    severity = str(body.get("severity") or "high")

    from .notify import feishu, feishu_docs
    result: dict[str, Any] = {"doc_url": None, "dispatched": 0, "errors": []}

    doc_url = None
    if to_doc:
        try:
            doc_url = await feishu_docs.create_report_doc(title, markdown)
            result["doc_url"] = doc_url
        except Exception as e:  # noqa: BLE001
            result["errors"].append(output_lang.t(f"云文档：{e}", f"Cloud doc: {e}"))

    if to_group:
        # The card is Feishu-shaped, so only feishu targets get it.
        targets = [t for t in await config.targets_for_alert(severity)
                   if channels.normalize(t.get("channel")) == "feishu"]
        if not targets:
            result["errors"].append(output_lang.t(
                "群消息：未配置飞书 webhook 目标（在 通知 页配置）",
                "Group message: no Feishu webhook target configured (set one on the Notifications page)",
            ))
        else:
            card = feishu.render_report_link_card(
                title, severity, doc_url,
                base_url=(os.environ.get("RST_PUBLIC_BASE_URL") or "").strip(),
            )
            ref = f"invreport:{int(time.time() * 1000)}"
            for t in targets:
                try:
                    if await outbox.enqueue("report", ref, t, card):
                        result["dispatched"] += 1
                except Exception as e:  # noqa: BLE001
                    result["errors"].append(output_lang.t(f"群消息（{t.get('name', '?')}）：{e}",
                                                          f"Group message ({t.get('name', '?')}): {e}"))
    return result
