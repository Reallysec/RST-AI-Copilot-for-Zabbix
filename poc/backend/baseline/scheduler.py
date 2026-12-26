# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Scheduled baseline runs on the shared inspection APScheduler (job id
prefix ``baseline_``; ee/inspection_jobs.reload only touches ``insp_``).

OFF by default. Enable with RST_BASELINE_CRON (5-field crontab, e.g.
"0 3 * * *"), timezone RST_BASELINE_TZ (default UTC). Same single-instance
caveat as inspection: N replicas fire N runs.
"""
from __future__ import annotations

import logging
import os

from apscheduler.triggers.cron import CronTrigger

from ..inspection.scheduler import get_scheduler
from . import engine

logger = logging.getLogger("rst.baseline.scheduler")

JOB_ID = "baseline_run"


async def _job() -> None:
    try:
        await engine.run_baseline(trigger="scheduled")
    except Exception:  # noqa: BLE001 — a failed run must not kill the scheduler job
        logger.exception("baseline_scheduled_run_failed")


def reload() -> bool:
    sched = get_scheduler()
    if sched.get_job(JOB_ID):
        sched.remove_job(JOB_ID)
    cron = os.environ.get("RST_BASELINE_CRON", "").strip()
    if not cron:
        return False
    tz = os.environ.get("RST_BASELINE_TZ", "").strip() or "UTC"
    try:
        trigger = CronTrigger.from_crontab(cron, timezone=tz)
    except ValueError as e:
        logger.warning("baseline_cron_invalid", extra={"cron": cron, "error": str(e)})
        return False
    sched.add_job(_job, trigger, id=JOB_ID, replace_existing=True)
    logger.info("baseline_scheduler_reloaded", extra={"cron": cron, "timezone": tz})
    return True
