# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Monitoring-health baseline API (replaces the Elastic osquery compliance baseline).

  POST   /api/baseline/run              run now (body optional {"hostids": [...]}) → run summary
  GET    /api/baseline/results          per-host per-rule verdicts (default: latest run)
  GET    /api/baseline/summary          latest run summary incl. score and EOL roll-up
  GET    /api/baseline/hosts            per-host scores for a run (default: latest), worst first
  GET    /api/baseline/rules            rule library (incl. disabled)
  GET    /api/baseline/runs             run history, newest first
  POST   /api/baseline/rules            create / replace a rule (admin)
  DELETE /api/baseline/rules/{rule_id}  delete a rule (admin)

Runs only read Zabbix (host/item/discoveryrule/trigger .get) and write SQLite.
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from . import index_whitelist
from .permissions import require
from .api_errors import zabbix_error
from .baseline import engine, rules, scheduler, store

logger = logging.getLogger("rst.baseline.api")


@asynccontextmanager
async def _lifespan(_app):
    await store.init()
    scheduler.reload()
    yield


router = APIRouter(tags=["baseline"], lifespan=_lifespan)


class BaselineRunRequest(BaseModel):
    hostids: list[str] | None = None  # omitted = every monitored host


async def _visible(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop rows for hosts outside RST_INDEX_WHITELIST — runs stored before the
    whitelist was set (or widened) still hold them."""
    if not index_whitelist.get().is_active() or not rows:
        return rows
    try:
        ok = set(await index_whitelist.allowed_hostids(sorted({str(r.get("hostid")) for r in rows})))
    except Exception as e:  # noqa: BLE001 — fail closed
        raise zabbix_error(e, context="baseline_scope") from e
    return [r for r in rows if str(r.get("hostid")) in ok]


async def _run_id_or_latest(run_id: str | None) -> str | None:
    if run_id:
        return run_id
    latest = await store.latest_run()
    return latest["run_id"] if latest else None


@router.post("/api/baseline/run", dependencies=[require("job.run")])
async def baseline_run(req: BaselineRunRequest | None = None) -> dict[str, Any]:
    if engine.RUN_LOCK.locked():
        raise HTTPException(status_code=409, detail="已有一轮基线检查正在运行，请稍后再试。")
    try:
        return await engine.run_baseline(hostids=(req.hostids if req else None))
    except Exception as e:  # noqa: BLE001
        logger.warning("baseline_run_failed", extra={"error": str(e)})
        raise HTTPException(status_code=502, detail=f"基线检查失败：{str(e)[:200]}")


@router.get("/api/baseline/results", dependencies=[require("view")])
async def baseline_results(run_id: str | None = None, host: str | None = None,
                           verdict: str | None = None, rule_id: str | None = None,
                           size: int = 1000) -> dict[str, Any]:
    rid = await _run_id_or_latest(run_id)
    items = await _visible(await store.list_results(rid, host=host, verdict=verdict, rule_id=rule_id, size=size)
                           if rid else [])
    return {"run_id": rid, "count": len(items), "results": rules.with_title_en(items)}


@router.get("/api/baseline/summary", dependencies=[require("view")])
async def baseline_summary() -> dict[str, Any]:
    run = await store.latest_run()
    if run and isinstance(run.get("eol"), dict):
        # ponytail: run-level counts/score stay as stored; only host rows are re-scoped.
        run["eol"]["hosts"] = await _visible(run["eol"].get("hosts") or [])
    return {"run": run}


@router.get("/api/baseline/hosts", dependencies=[require("view")])
async def baseline_hosts(run_id: str | None = None) -> dict[str, Any]:
    rid = await _run_id_or_latest(run_id)
    hosts = await _visible(await store.host_scores(rid) if rid else [])
    return {"run_id": rid, "count": len(hosts), "hosts": hosts}


@router.get("/api/baseline/rules", dependencies=[require("view")])
async def baseline_list_rules() -> dict[str, Any]:
    items = rules.with_title_en(await store.list_rules())
    return {"count": len(items), "rules": items, "checks": sorted(rules.CHECKS)}


@router.get("/api/baseline/runs", dependencies=[require("view")])
async def baseline_list_runs(size: int = 50) -> dict[str, Any]:
    runs = await store.list_runs(size=size)
    for run in runs:
        if isinstance(run.get("eol"), dict):
            run["eol"]["hosts"] = await _visible(run["eol"].get("hosts") or [])
    return {"count": len(runs), "runs": runs}


@router.post("/api/baseline/rules", dependencies=[require("config.manage")])
async def baseline_upsert_rule(payload: dict[str, Any], request: Request) -> dict[str, Any]:
    # Rules decide what the scorecard calls a failure; changing them is an admin act.
    try:
        rule = rules.validate_rule(payload)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await store.upsert_rule(rule)
    return {"ok": True, "rule_id": rule["rule_id"]}


@router.delete("/api/baseline/rules/{rule_id}", dependencies=[require("config.manage")])
async def baseline_delete_rule(rule_id: str, request: Request) -> dict[str, Any]:
    if not await store.delete_rule(rule_id):
        raise HTTPException(status_code=404, detail=f"规则 {rule_id} 不存在")
    return {"ok": True, "rule_id": rule_id}
