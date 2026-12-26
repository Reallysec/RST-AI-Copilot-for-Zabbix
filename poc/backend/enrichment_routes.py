# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Asset ledger admin API (page /asset-identity, assets only).

  POST /api/admin/enrichment/assets    import CSV: {"csv": "...", "replace": false}
  GET  /api/admin/enrichment/status    which sources are reachable
  GET  /api/admin/enrichment/summary   counts + how many Zabbix hosts picked up CSV context
  GET  /api/admin/enrichment/entries   merged ledger page (?q=&limit=&after=)

All admin: the ledger carries owner/department data.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from . import audit
from .permissions import require
from .auth import current_user
from .enrich import ledger

router = APIRouter(tags=["enrichment"])


@router.post("/api/admin/enrichment/assets", dependencies=[require("config.manage")])
async def admin_enrichment_assets(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="请求体不是 JSON")
    text = body.get("csv") if isinstance(body, dict) else None
    if not isinstance(text, str) or not text.strip():
        raise HTTPException(status_code=400, detail="缺少 csv 文本")
    try:
        result = await ledger.import_csv(text, replace=bool(body.get("replace")))
    except ledger.CsvImportError as e:
        raise HTTPException(status_code=400, detail=f"CSV 导入失败：{e}")
    audit.fire_and_forget(audit.write_event(
        "asset_import", user=current_user(request), extra=result))
    return result


@router.get("/api/admin/enrichment/status", dependencies=[require("config.manage")])
async def admin_enrichment_status(request: Request) -> dict[str, Any]:
    return ledger.status()


@router.get("/api/admin/enrichment/summary", dependencies=[require("config.manage")])
async def admin_enrichment_summary(request: Request) -> dict[str, Any]:
    return await ledger.summary()


@router.get("/api/admin/enrichment/entries", dependencies=[require("config.manage")])
async def admin_enrichment_entries(request: Request, kind: str = "assets", q: str | None = None,
                                   limit: int = 50, after: int = 0) -> dict[str, Any]:
    if kind != "assets":
        raise HTTPException(status_code=400, detail="只支持 kind=assets（资产台账不含身份表）")
    return await ledger.list_entries(q, limit, after)
