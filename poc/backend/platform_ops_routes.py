# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Zabbix self-health check-up API.

  GET  /api/platform/checkup     run every check, return 检查项 → 结论 → 建议
  POST /api/platform/interpret   check-up + an LLM reading that ties findings together

Read-only on purpose: every finding hands back a config parameter or a
command for the operator instead of applying it. `platform_ops.probe` exposes
named `*.get` calls only, so there is no path from here to a Zabbix write.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from fastapi import APIRouter, Request

from . import audit, license_state as ls
from .permissions import require
from .auth import current_user
from . import llm_cost
from .api_errors import ApiError
from .platform_ops import checks, interpret as interpret_mod

logger = logging.getLogger("rst.platform_ops.api")

router = APIRouter(tags=["platform-ops"])
llm_post = llm_cost.marker(router)

async def _run_checks() -> dict[str, Any]:
    try:
        return await checks.run_all()
    except Exception as e:  # noqa: BLE001 — a check-up that 500s with no reason is useless
        logger.exception("platform_checkup_failed")
        raise ApiError("platform_checkup_failed", 500) from e


@router.get("/api/platform/checkup", dependencies=[require("view")])
async def platform_checkup(request: Request) -> dict[str, Any]:
    user = current_user(request)
    start = time.perf_counter()
    report = await _run_checks()
    duration_ms = int((time.perf_counter() - start) * 1000)
    # These calls read server internals no other route touches; give them an audit trail.
    audit.fire_and_forget(audit.write_event(
        "platform_checkup", user=user, license_status=ls.get_state()["status"],
        duration_ms=duration_ms,
        extra={"verdict": report.get("verdict"), "counts": report.get("counts"),
               "checks": [c.get("id") for c in report.get("checks", [])]},
    ))
    return report


@llm_post("/api/platform/interpret", dependencies=[require("ai.use")], rpm_env="RST_RATELIMIT_PLATFORM_INTERPRET", rpm=10.0)
async def platform_interpret(request: Request) -> dict[str, Any]:
    """Re-runs the checks rather than accepting a report from the client: a
    client-supplied report would be caller-controlled text going into a prompt."""
    user = current_user(request)
    start = time.perf_counter()
    report = await _run_checks()
    reading = await interpret_mod.interpret(report)
    duration_ms = int((time.perf_counter() - start) * 1000)
    audit.fire_and_forget(audit.write_event(
        "platform_interpret", user=user, license_status=ls.get_state()["status"],
        duration_ms=duration_ms,
        extra={"verdict": report.get("verdict"), "degraded": reading.get("degraded"),
               "rag_used": reading.get("rag_used")},
    ))
    return {"report": report, "interpretation": reading}
