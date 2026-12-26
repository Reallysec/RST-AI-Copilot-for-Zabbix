# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Real-time alert API: SSE stream + Zabbix webhook ingest (source B) + list.

Source B is a shared-secret endpoint for the Zabbix Webhook media type shipped
in poc/tools/zabbix_webhook: the media-type script sends ``X-RST-Alert-Token``,
compared constant-time against ``RST_ALERT_WEBHOOK_SECRET``. The endpoint is
disabled (403) until the secret is set, so ingestion is never open.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse

from . import change_signals, index_whitelist, llm_cost
from .permissions import require
from .alerts import broker, ingest, store
from .api_errors import ApiError, zabbix_error
from .zabbix_client import get_client, host_groups_of, resolve_group_ids, severity_name
from .zabbix_link import public_zabbix_url

logger = logging.getLogger("rst.alerts.routes")

router = APIRouter(tags=["alerts"])
llm_post = llm_cost.marker(router)

_SSE_PING_SECONDS = 15.0
_MAX_INGEST_BATCH = 200
_MEDIA_TYPE = Path(__file__).resolve().parent.parent / "tools" / "zabbix_webhook" / "media_type_rst_copilot.yaml"


async def scope_hostids(group: str | None) -> list[str] | None:
    """Hosts an alert query may see. ``group`` -> that host group's hosts (403
    when RST_INDEX_WHITELIST excludes it); no group with a whitelist active ->
    hosts of the allowed groups; neither -> None (unscoped)."""
    wl = index_whitelist.get()
    cli = get_client()
    if group:
        if not wl.is_allowed(group):
            raise ApiError("index_not_whitelisted", 403, index=group, patterns=wl.patterns())
        gids = await resolve_group_ids(group)
    elif wl.is_active():
        rows = await cli.call("hostgroup.get", {"output": ["groupid", "name"]}) or []
        gids = [g["groupid"] for g in rows if wl.is_allowed(g.get("name") or "")]
    else:
        return None
    if not gids:
        return []
    hosts = await cli.call("host.get", {"output": ["hostid"], "groupids": gids}) or []
    return sorted({str(h["hostid"]) for h in hosts})


async def _scope(group: str | None) -> list[str] | None:
    try:
        return await scope_hostids(group)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        logger.warning("alerts_scope_failed: %s", e)
        raise ApiError("zabbix_unreachable", 502) from e


@router.get("/api/alerts", dependencies=[require("view")])
async def list_alerts(limit: int = 50, severity: str | None = None,
                      before: str | None = None, rule: str | None = None,
                      since: str | None = None, until: str | None = None,
                      status: str | None = None, host: str | None = None,
                      group: str | None = None) -> dict[str, Any]:
    return {"alerts": await store.list_alerts(
        limit=limit, severity=severity, before=before, rule=rule, since=since,
        until=until, status=status, host=host, hostids=await _scope(group))}


# Static paths are declared before /api/alerts/{alert_id} so they aren't
# captured as an alert id.
@router.get("/api/alerts/stats", dependencies=[require("view")])
async def alerts_stats(rule: str | None = None, since: str | None = None,
                       until: str | None = None, group: str | None = None) -> dict[str, Any]:
    hostids = await _scope(group)
    try:
        return await store.stats(rule=rule, since=since, until=until, hostids=hostids)
    except Exception as e:  # noqa: BLE001
        logger.warning("alerts_stats_failed: %s", e)
        raise ApiError("alerts_aggregate_failed", 502, reason=type(e).__name__) from e


_SCOPE_REFRESH_S = 300.0


@router.get("/api/alerts/stream", dependencies=[require("view")])
async def stream_alerts(request: Request, group: str | None = None) -> StreamingResponse:
    """SSE feed of newly ingested / newly resolved alerts. Unmasked — it serves
    the operator's own UI, unlike notify / LLM egress. Scoped like /api/alerts
    (``group`` and the host-group whitelist); the scope is re-read every 5 min."""
    hostids = await _scope(group)

    async def event_gen():
        nonlocal hostids
        scoped_at = time.monotonic()
        q = broker.subscribe()
        try:
            yield ": connected\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    alert = await asyncio.wait_for(q.get(), timeout=_SSE_PING_SECONDS)
                    if hostids is not None and time.monotonic() - scoped_at > _SCOPE_REFRESH_S:
                        try:
                            hostids = await scope_hostids(group)
                        except Exception as e:  # noqa: BLE001 — keep the old scope
                            logger.warning("alerts_scope_refresh_failed: %s", e)
                        scoped_at = time.monotonic()
                    if hostids is not None and str(alert.get("hostid") or "") not in hostids:
                        continue
                    yield f"data: {json.dumps(alert, ensure_ascii=False, default=str)}\n\n"
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            broker.unsubscribe(q)

    return StreamingResponse(event_gen(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    })


# Summaries spend LLM calls, but this is Zabbix's webhook, not a user. The bucket caps request rate (each request carries <= _MAX_INGEST_BATCH
# alerts); LLM spend itself is capped by RST_ALERT_SUMMARY_MIN_SEVERITY /
# RST_ALERT_SUMMARY=0 and the per-request summary budget.
@llm_post("/api/alerts/ingest", rpm=120.0, rpm_env="RST_RATELIMIT_ALERT_INGEST")
async def ingest_webhook(request: Request,
                         x_rst_alert_token: str | None = Header(default=None)) -> dict[str, Any]:
    """Source B — Zabbix Webhook media type target. Accepts one payload,
    {"alerts": [...]} or a bare list; problems are stored + streamed, recovery
    messages (event_value=0) flip the stored problem to resolved."""
    secret = (os.environ.get("RST_ALERT_WEBHOOK_SECRET") or "").strip()
    if not secret:
        raise HTTPException(status_code=403, detail="告警 webhook 未启用（未设置 RST_ALERT_WEBHOOK_SECRET）")
    if not x_rst_alert_token or not hmac.compare_digest(x_rst_alert_token, secret):
        raise HTTPException(status_code=401, detail="告警 webhook token 无效")
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="请求体不是 JSON")

    if isinstance(payload, dict) and isinstance(payload.get("alerts"), list):
        raw_items = payload["alerts"]
    elif isinstance(payload, list):
        raw_items = payload
    else:
        raw_items = [payload]

    received = len(raw_items)
    dropped = max(0, received - _MAX_INGEST_BATCH)
    if dropped:
        raw_items = raw_items[:_MAX_INGEST_BATCH]
        logger.warning("ingest_batch_truncated: received=%s dropped=%s", received, dropped)
    items = [r for r in raw_items if isinstance(r, dict)]
    malformed = len(raw_items) - len(items)

    deadline = time.monotonic() + ingest.summary_budget_s()
    sem = asyncio.Semaphore(ingest.summary_concurrency())
    no_summary = 0

    alerts = [store.normalize(raw, origin="webhook") for raw in items]
    # Without {EVENT.ID} there's nothing to dedup or resolve against; say so
    # instead of returning a quiet 200 that reads as "duplicate".
    no_id = sum(1 for a in alerts if not a["alert_id"])
    alerts = [a for a in alerts if a["alert_id"]]
    # Host-group whitelist: alerts from hosts outside it never enter the store
    # (hostless ones can't be placed in an allowed group, so they go too).
    not_allowed = 0
    if index_whitelist.get().is_active():
        try:
            ok = set(await index_whitelist.allowed_hostids(sorted({str(a["hostid"]) for a in alerts if a.get("hostid")})))
        except Exception as e:  # noqa: BLE001 — fail closed: can't check scope, don't store
            logger.warning("ingest_whitelist_check_failed: %s", str(e)[:200])
            ok = set()
        kept = [a for a in alerts if a.get("hostid") and str(a["hostid"]) in ok]
        not_allowed = len(alerts) - len(kept)
        alerts = kept
        ingest.note_whitelist_dropped(not_allowed)

    # A storm in one request: one summary per correlated incident.
    shared = await ingest.storm_summaries(alerts) if time.monotonic() < deadline else {}

    async def _one(alert: dict[str, Any]) -> bool:
        nonlocal no_summary
        if alert["alert_id"] in shared:
            alert["summary"] = shared[alert["alert_id"]]
            return await ingest.handle_new_alert(alert, summarize=False)
        async with sem:
            in_budget = time.monotonic() < deadline
            if not in_budget:
                no_summary += 1
            return await ingest.handle_new_alert(alert, summarize=in_budget)

    results = await asyncio.gather(*(_one(a) for a in alerts), return_exceptions=True)
    failed = [r for r in results if isinstance(r, BaseException)]
    for e in failed:
        logger.warning("ingest_item_failed: %s", str(e)[:200])
    return {"ingested": sum(1 for r in results if r is True), "received": received,
            "dropped": dropped, "malformed": malformed, "missing_event_id": no_id,
            "dropped_not_whitelisted": not_allowed,
            "failed": len(failed), "without_summary": no_summary}


@router.get("/api/alerts/ingest/status", dependencies=[require("view")])
async def ingest_status() -> dict[str, Any]:
    return await ingest.status()


@router.get("/api/alerts/ingest/media-type", dependencies=[require("config.manage")])
async def ingest_media_type() -> FileResponse:
    """The shipped Zabbix Webhook media type, so the GUI's setup steps can offer
    it as a download instead of pointing at a path in the release package."""
    if not _MEDIA_TYPE.is_file():
        raise HTTPException(status_code=404, detail="媒介类型文件不存在")
    return FileResponse(_MEDIA_TYPE, media_type="application/x-yaml", filename=_MEDIA_TYPE.name)


async def _load(alert_id: str) -> dict[str, Any]:
    """One alert, or 404 — also when its host is outside RST_INDEX_WHITELIST
    (same answer as "no such alert", so ids can't be probed). Hostless webhook
    alerts follow the list endpoint: hidden whenever a whitelist is active."""
    alert = await store.get_alert(alert_id)
    if alert is not None:
        try:
            visible = await index_whitelist.host_allowed(alert.get("hostid"))
        except Exception as e:  # noqa: BLE001 — fail closed
            raise zabbix_error(e, context="alert_scope") from e
        if visible:
            return alert
    raise HTTPException(status_code=404, detail="告警不存在")


@router.get("/api/alerts/{alert_id}/enrichment", dependencies=[require("view")])
async def alert_enrichment(alert_id: str) -> dict[str, Any]:
    """Host inventory, groups, interfaces and recent problems for the alert's
    host. ``enrichment`` is None when the host can't be resolved (not an error)."""
    alert = await _load(alert_id)
    cli = get_client()
    params: dict[str, Any] = {
        "output": ["hostid", "host", "name", "status", "maintenance_status"],
        "selectInventory": "extend",
        "selectHostGroups": ["name"],
        "selectInterfaces": ["type", "ip", "dns", "port", "available", "error", "main"],
    }
    if alert.get("hostid"):
        params["hostids"] = [alert["hostid"]]
    elif alert.get("host"):
        params["filter"] = {"name": [alert["host"]]}
    else:
        return {"enrichment": None}
    try:
        hosts = await cli.call("host.get", params) or []
        if not hosts:
            return {"enrichment": None}
        h = hosts[0]
        problems = await cli.call("problem.get", {
            "hostids": [h["hostid"]], "output": ["eventid", "name", "severity", "clock", "acknowledged"],
            "sortfield": ["eventid"], "sortorder": "DESC", "limit": 10,
        }) or []
    except Exception as e:  # noqa: BLE001
        raise zabbix_error(e, context="alert_enrichment") from e
    inv = h.get("inventory") if isinstance(h.get("inventory"), dict) else {}
    # Change signals in the 24h before the alert (+1h after): "did someone
    # reboot / reconfigure it?" is the first on-call question.
    clock = int(alert.get("clock") or time.time())
    changes = await change_signals.safe_collect(
        {"hostids": [h["hostid"]]}, clock - 24 * 3600, min(clock + 3600, int(time.time())), cli)
    return {"enrichment": {
        "changes": changes,
        "host": {"hostid": h.get("hostid"), "host": h.get("host"), "name": h.get("name"),
                 "enabled": str(h.get("status")) == "0",
                 "in_maintenance": str(h.get("maintenance_status")) == "1"},
        "groups": host_groups_of(h),
        "interfaces": h.get("interfaces") or [],
        "inventory": {k: v for k, v in inv.items() if v not in (None, "", "0") and k != "hostid"},
        "recent_problems": [{**p, "severity_name": severity_name(p.get("severity"))} for p in problems],
    }}


@router.get("/api/alerts/{alert_id}/zabbix-link", dependencies=[require("view")])
async def alert_zabbix_link(alert_id: str, request: Request) -> dict[str, Any]:
    """Deep links into the Zabbix frontend: event details + the host's problems."""
    alert = await _load(alert_id)
    base = public_zabbix_url(request.headers.get("origin") or request.headers.get("referer"))
    event_url = None
    if alert.get("triggerid") and alert.get("eventid"):
        event_url = (f"{base}/tr_events.php?triggerid={quote(alert['triggerid'])}"
                     f"&eventid={quote(alert['eventid'])}")
    problems_url = f"{base}/zabbix.php?action=problem.view&filter_set=1"
    if alert.get("hostid"):
        problems_url += f"&hostids%5B0%5D={quote(alert['hostid'])}"
    return {"event_url": event_url, "problems_url": problems_url,
            "eventid": alert.get("eventid"), "hostid": alert.get("hostid")}


@router.get("/api/alerts/{alert_id}", dependencies=[require("view")])
async def get_alert(alert_id: str) -> dict[str, Any]:
    return await _load(alert_id)
