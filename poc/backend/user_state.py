# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Server-side per-owner state store, backed by SQLite.

Gives the UI durable, cross-device (and, for shared kinds, cross-analyst) state
that previously lived only in each browser's localStorage: UI preferences, query
history, saved queries (personal), triage disposition/results (team-shared).

The Elastic build used one ES doc per (owner, kind, key); the Zabbix gateway has
no ES, so this mirrors that model in a SQLite table (same as audit_store /
conversation / analysis_store). Public interface matches the Elastic version so
main.py wires the same endpoints.

Row model (PK = owner, kind, key → PUT is an upsert):
    owner       SSO username, or "_shared" (no SSO), or "_team" (shared kinds)
    kind        one of ALLOWED_KINDS
    key         caller-chosen id ("ui" / query id / cluster_id / ...)
    value_json  the value, JSON-encoded (any shape)
    updated_at  ISO-8601
    updated_by  who last wrote it (shared-kind attribution)
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger("rst.user_state")

# Personal state is keyed to the SSO user (or "_shared" without SSO). Shared
# state is keyed to "_team" so the whole shift sees the same thing.
PERSONAL_KINDS = {"pref", "history", "saved_query"}
SHARED_KINDS = {"triage_status", "triage_result", "detection_rule"}
ALLOWED_KINDS = PERSONAL_KINDS | SHARED_KINDS

_SHARED_OWNER = "_team"
_ANON_OWNER = "_shared"
_init_done = False


def _db_path() -> Path:
    raw = os.environ.get("RST_USERSTATE_DB", "").strip()
    return Path(raw) if raw else Path(__file__).resolve().parent.parent / "state" / "userstate.db"


def owner_for(kind: str, user: dict[str, Any] | None) -> str:
    """Resolve the storage owner for a kind: shared kinds → the team bucket;
    personal kinds → the SSO username, or the anonymous bucket without SSO.
    Owner comes from the server-side auth context, never the client."""
    if kind in SHARED_KINDS:
        return _SHARED_OWNER
    name = (user or {}).get("username") if user else None
    return str(name) if name else _ANON_OWNER


def _connect() -> sqlite3.Connection:
    p = _db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn


def _init_sync() -> None:
    global _init_done
    conn = _connect()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_state (
              owner TEXT, kind TEXT, key TEXT,
              value_json TEXT, updated_at TEXT, updated_by TEXT,
              PRIMARY KEY (owner, kind, key))
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_userstate_owner_kind "
            "ON user_state(owner, kind, updated_at)"
        )
        conn.commit()
        _init_done = True
    finally:
        conn.close()


async def init() -> None:
    await asyncio.to_thread(_init_sync)


def _decode(raw: Any) -> Any:
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return None


def _put_sync(owner: str, kind: str, key: str, value: Any, updated_by: str | None) -> None:
    if not _init_done:
        _init_sync()
    conn = _connect()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO user_state (owner, kind, key, value_json, updated_at, updated_by) "
            "VALUES (?,?,?,?,?,?)",
            (owner, kind, key, json.dumps(value, ensure_ascii=False),
             datetime.now(timezone.utc).isoformat(), updated_by or None),
        )
        conn.commit()
    finally:
        conn.close()


async def put(owner: str, kind: str, key: str, value: Any, updated_by: str | None) -> None:
    await asyncio.to_thread(_put_sync, owner, kind, key, value, updated_by)


def _get_sync(owner: str, kind: str, key: str) -> Any | None:
    if not _init_done:
        _init_sync()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT value_json FROM user_state WHERE owner=? AND kind=? AND key=?",
            (owner, kind, key),
        ).fetchone()
    finally:
        conn.close()
    return _decode(row["value_json"]) if row else None


async def get(owner: str, kind: str, key: str) -> Any | None:
    return await asyncio.to_thread(_get_sync, owner, kind, key)


def _delete_sync(owner: str, kind: str, key: str) -> bool:
    if not _init_done:
        _init_sync()
    conn = _connect()
    try:
        cur = conn.execute(
            "DELETE FROM user_state WHERE owner=? AND kind=? AND key=?", (owner, kind, key)
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


async def delete(owner: str, kind: str, key: str) -> bool:
    return await asyncio.to_thread(_delete_sync, owner, kind, key)


def _list_sync(owner: str, kind: str, size: int) -> list[dict[str, Any]]:
    if not _init_done:
        _init_sync()
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT key, value_json, updated_at, updated_by FROM user_state "
            "WHERE owner=? AND kind=? ORDER BY updated_at DESC LIMIT ?",
            (owner, kind, max(1, min(size, 5000))),
        ).fetchall()
        return [
            {"key": r["key"], "value": _decode(r["value_json"]),
             "updated_at": r["updated_at"], "updated_by": r["updated_by"]}
            for r in rows
        ]
    finally:
        conn.close()


async def list_items(owner: str, kind: str, *, size: int = 1000) -> list[dict[str, Any]]:
    return await asyncio.to_thread(_list_sync, owner, kind, size)
