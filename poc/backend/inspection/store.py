# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
from __future__ import annotations
import asyncio, os, sqlite3
from pathlib import Path
from typing import Any

def _db_path() -> Path:
    raw = os.environ.get("RST_AUDIT_DB", "").strip()
    return Path(raw) if raw else Path(__file__).parent.parent.parent / "state" / "audit.db"

def _connect() -> sqlite3.Connection:
    p = _db_path(); p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn

_LIST_COLS = "id, task_id, task_name, created_at, status, severity_max, findings_count, summary"

def _init_sync() -> None:
    conn = _connect()
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS inspection_reports (
              id TEXT PRIMARY KEY, task_id TEXT, task_name TEXT, created_at TEXT,
              status TEXT, severity_max TEXT, findings_count INTEGER,
              summary TEXT, markdown TEXT, payload_json TEXT)""")
        conn.commit()
    finally:
        conn.close()

async def init() -> None:
    await asyncio.to_thread(_init_sync)

def _insert_sync(r: dict[str, Any]) -> None:
    conn = _connect()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO inspection_reports "
            "(id, task_id, task_name, created_at, status, severity_max, findings_count, summary, markdown, payload_json)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (r["id"], r["task_id"], r["task_name"], r["created_at"], r["status"],
             r["severity_max"], int(r["findings_count"]), r["summary"], r["markdown"], r["payload_json"]))
        conn.commit()
    finally:
        conn.close()

async def insert(report: dict[str, Any]) -> None:
    await asyncio.to_thread(_insert_sync, report)

def _list_sync(limit: int, offset: int) -> list[dict[str, Any]]:
    conn = _connect()
    try:
        cur = conn.execute(
            f"SELECT {_LIST_COLS} FROM inspection_reports ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (limit, offset))
        return [dict(row) for row in cur.fetchall()]
    finally:
        conn.close()

async def list_reports(limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    return await asyncio.to_thread(_list_sync, limit, offset)

def _get_sync(report_id: str) -> dict[str, Any] | None:
    conn = _connect()
    try:
        cur = conn.execute("SELECT * FROM inspection_reports WHERE id = ?", (report_id,))
        row = cur.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()

async def get_report(report_id: str) -> dict[str, Any] | None:
    return await asyncio.to_thread(_get_sync, report_id)

def _latest_for_task_sync(task_id: str) -> dict[str, Any] | None:
    conn = _connect()
    try:
        cur = conn.execute(
            "SELECT * FROM inspection_reports WHERE task_id = ? "
            "ORDER BY created_at DESC LIMIT 1", (task_id,))
        row = cur.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()

async def latest_for_task(task_id: str) -> dict[str, Any] | None:
    """取该 task 最近一条完整报告（含 payload_json），供环比对比。"""
    return await asyncio.to_thread(_latest_for_task_sync, task_id)
