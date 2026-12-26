# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Report routes added for network ops. Existing /api/reports/generate and
/history stay in main.py."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException

from . import report_agg, report_render
from .permissions import require
from .api_errors import ApiError
from .reports import PERIODS
from .zabbix_client import get_client

logger = logging.getLogger("rst.reports.sla")
router = APIRouter()


@router.get("/api/reports/sla", dependencies=[require("view")])
async def sla_report(sla_id: str | None = None, period: str = "monthly"):
    """Per-service SLI, downtime and excluded downtimes from Zabbix sla.getsli
    over the last daily/weekly/monthly window. No sla_id → every SLA."""
    if period not in PERIODS:
        raise HTTPException(status_code=400, detail="period must be daily / weekly / monthly")
    if sla_id is not None and not sla_id.isdigit():
        raise HTTPException(status_code=400, detail="sla_id must be numeric")
    now = datetime.now(timezone.utc)
    start = now - PERIODS[period][1]
    res = await report_agg.sla(get_client(), int(start.timestamp()), int(now.timestamp()), sla_id)
    if res["degraded"]:
        logger.warning("sla_report_degraded: %s", res["degraded"])
        raise ApiError("zabbix_query_failed", 502)
    return {"period": period, "start_at": start.isoformat(), "end_at": now.isoformat(),
            "slas": res["slas"], "markdown": "\n".join(report_render.render_sla(res))}
