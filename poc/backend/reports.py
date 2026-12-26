# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Operational report generator (daily / weekly / monthly).

Network-ops sections come from Zabbix via ``report_agg`` (link capacity,
capacity forecast, problem stats, availability; SLA on the monthly report);
the AI-usage / LLM-health numbers from the SQLite audit store stay as the
appendix. Markdown is assembled by ``report_render``. Runs on demand
(POST /api/reports/generate) and from ``ee/report_scheduler``.

``summary`` stays the audit summary (the UI and archive list read
``summary.total``); the network sections ride in ``network``.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from . import audit_store, index_whitelist
from . import license_state as ls
from . import llm_router
from . import report_agg
from . import report_render
from .zabbix_client import get_client

logger = logging.getLogger("rst.reports")


PERIODS = {
    "daily": ("过去 24 小时", timedelta(days=1)),
    "weekly": ("过去 7 天", timedelta(days=7)),
    "monthly": ("过去 30 天", timedelta(days=30)),
}


async def generate(period: str = "daily") -> dict[str, Any]:
    if period not in PERIODS:
        raise ValueError(f"unknown period '{period}'; expected daily / weekly / monthly")

    label, delta = PERIODS[period]
    now = datetime.now(timezone.utc)
    start = now - delta
    start_iso, end_iso = start.isoformat(), now.isoformat()
    t0, t1 = int(start.timestamp()), int(now.timestamp())

    cli = get_client()
    # RST_INDEX_WHITELIST: host-level sections cover only the allowed groups.
    # SLA is per service (no host group), so it stays estate-wide.
    try:
        gids = await index_whitelist.allowed_groupids()
    except Exception as e:  # noqa: BLE001 — fail closed: scope to nothing, not to everything
        logger.warning("report_scope_failed: %s", e)
        gids = index_whitelist.NO_GROUP
    # Each source guards itself (never raises), so gather is safe.
    links, problems, availability, sla = await asyncio.gather(
        report_agg.link_capacity(cli, t0, t1, gids),
        report_agg.problems(cli, t0, t1, gids),
        report_agg.availability(cli, t0, t1, gids),
        report_agg.sla(cli, t0, t1) if period == "monthly" else _none(),
    )
    audit_summary = await _summarize_audit(start_iso, end_iso)
    license_state = ls.get_state()

    ctx = {
        "label": label, "generated_at": now.isoformat(),
        "start_at": start_iso, "end_at": end_iso,
        "license_status": license_state.get("status"),
        "license_type": license_state.get("license_type"),
        "links": links, "problems": problems, "availability": availability,
        "sla": sla, "audit": audit_summary,
        "providers": llm_router.get_router().status().get("providers", []),
    }
    degraded = report_agg.collect_degraded(ctx)
    if degraded:
        logger.warning("report_degraded", extra={
            "period": period, "sources": [d["source"] for d in degraded]})

    return {
        "period": period,
        "label": label,
        "generated_at": now.isoformat(),
        "start_at": start_iso,
        "end_at": end_iso,
        "markdown": report_render.assemble_markdown(ctx),
        "summary": audit_summary,
        "network": {"links": links, "problems": problems,
                    "availability": availability, "sla": sla},
        "degraded": degraded,
        "license_status": license_state.get("status"),
    }


async def _none() -> None:
    return None


async def _summarize_audit(start_iso: str, end_iso: str) -> dict[str, Any]:
    """Aggregate the SQLite audit store for the given window. Placeholder zeros
    plus a ``degraded`` reason on failure."""
    try:
        return {**await audit_store.summarize(start_iso, end_iso), "degraded": None}
    except Exception as e:  # noqa: BLE001
        logger.warning(f"audit aggregate failed: {e}")
        return _empty_summary(str(e)[:160] or type(e).__name__)


def _empty_summary(degraded: str | None = None) -> dict[str, Any]:
    return {
        "total": 0,
        "success": 0,
        "fail": 0,
        "success_rate": 0.0,
        "unique_users": 0,
        "unique_indexes": 0,
        "avg_duration_ms": None,
        "by_action": [],
        "top_indexes": [],
        "top_users": [],
        "degraded": degraded,
    }
