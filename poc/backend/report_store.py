# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""SQLite archive for scheduled operational reports (daily/weekly/monthly).

Mirrors ``inspection/store.py`` — the on-demand ``reports.generate`` never
persisted anything; the scheduler archives each run here so ``/api/reports/history``
can list past reports. Retention is an env knob (RST_REPORT_RETENTION_DAYS);
old rows are pruned on insert.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
from pathlib import Path
from typing import Any

logger = logging.getLogger("rst.report_store")

_LIST_COLS = "id, period, generated_at, start_at, end_at, license_status, summary_json"


def _db_path() -> Path:
    raw = os.environ.get("RST_REPORT_DB", "").strip()
    return Path(raw) if raw else Path(__file__).resolve().parent.parent / "state" / "reports.db"


def _retention_days() -> float:
    try:
        v = float(os.environ.get("RST_REPORT_RETENTION_DAYS", "90"))
        return v if v > 0 else 90.0
    except (TypeError, ValueError):
        return 90.0


def _connect() -> sqlite3.Connection:
    p = _db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn


def _init_sync() -> None:
    conn = _connect()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS report_archive (
              id TEXT PRIMARY KEY, period TEXT, generated_at TEXT,
              start_at TEXT, end_at TEXT, license_status TEXT,
              summary_json TEXT, markdown TEXT)
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_report_gen ON report_archive(generated_at)"
        )
        conn.commit()
    finally:
        conn.close()


async def init() -> None:
    await asyncio.to_thread(_init_sync)


def _prune_sync(conn: sqlite3.Connection) -> None:
    # Retention by generated_at (ISO-8601 strings sort lexicographically for a
    # fixed offset; reports are all UTC so string comparison is correct here).
    from datetime import datetime, timedelta, timezone

    cutoff = (datetime.now(timezone.utc) - timedelta(days=_retention_days())).isoformat()
    conn.execute("DELETE FROM report_archive WHERE generated_at < ?", (cutoff,))


def _insert_sync(r: dict[str, Any]) -> None:
    conn = _connect()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO report_archive "
            "(id, period, generated_at, start_at, end_at, license_status, summary_json, markdown) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (
                r["id"], r.get("period"), r.get("generated_at"), r.get("start_at"),
                r.get("end_at"), r.get("license_status"),
                json.dumps(r.get("summary"), ensure_ascii=False) if r.get("summary") is not None else None,
                r.get("markdown"),
            ),
        )
        _prune_sync(conn)
        conn.commit()
    finally:
        conn.close()


async def insert(report: dict[str, Any]) -> None:
    await asyncio.to_thread(_insert_sync, report)


def _row_to_summary(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"], "period": row["period"], "generated_at": row["generated_at"],
        "start_at": row["start_at"], "end_at": row["end_at"],
        "license_status": row["license_status"],
        "summary": json.loads(row["summary_json"]) if row["summary_json"] else None,
    }


def _list_sync(period: str | None, limit: int, offset: int) -> list[dict[str, Any]]:
    conn = _connect()
    try:
        where = ""
        args: list[Any] = []
        if period:
            where = " WHERE period = ?"
            args.append(period)
        cur = conn.execute(
            f"SELECT {_LIST_COLS} FROM report_archive{where} "
            f"ORDER BY generated_at DESC LIMIT ? OFFSET ?",
            [*args, limit, offset],
        )
        return [_row_to_summary(row) for row in cur.fetchall()]
    finally:
        conn.close()


async def list_reports(
    period: str | None = None, limit: int = 50, offset: int = 0
) -> list[dict[str, Any]]:
    return await asyncio.to_thread(_list_sync, period, limit, offset)


def _get_sync(report_id: str) -> dict[str, Any] | None:
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT * FROM report_archive WHERE id = ?", (report_id,)
        ).fetchone()
        if not row:
            return None
        out = _row_to_summary(row)
        out["markdown"] = row["markdown"]
        return out
    finally:
        conn.close()


async def get_report(report_id: str) -> dict[str, Any] | None:
    return await asyncio.to_thread(_get_sync, report_id)
