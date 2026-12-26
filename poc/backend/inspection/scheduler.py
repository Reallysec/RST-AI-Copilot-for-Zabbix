# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
from __future__ import annotations
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from backend import ee_loader

_scheduler: AsyncIOScheduler | None = None

# 技术债（单实例假设）：使用默认内存 JobStore，job 从 inspection.yml 重建。
# 仅对「单进程单实例」正确——多实例水平扩容会导致同一 cron 并发触发 N 次
# （重复报告 + 重复通知），无分布式锁/leader 选举。部署文档须声明「仅单实例」。
# SaaS/HA 升级方向见设计文档 §16.2：持久化 JobStore + 应用层分布式锁。

def get_scheduler() -> AsyncIOScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = AsyncIOScheduler(timezone="UTC")
    return _scheduler

def reload() -> int:
    """Re-register the scheduled inspections (Enterprise, ee/inspection_jobs.py).
    The open source build has none; the scheduler itself still runs the baseline."""
    jobs = ee_loader.load_ee("inspection_jobs")
    return jobs.reload() if jobs is not None else 0

async def start() -> None:
    sched = get_scheduler()
    if not sched.running:
        sched.start()
    reload()

async def shutdown() -> None:
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
