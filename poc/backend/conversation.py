# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""SQLite-backed conversation state for multi-turn DSL generation.

The Elastic build had two backends (in-memory LRU + Elasticsearch). The Zabbix
gateway has no search backend, so conversations live in a local SQLite file
instead — same async interface, same owner scoping, but a different storage
engine (mirrors `audit_store.py`).

What SQLite buys over the old in-memory LRU:

  * **Survives restart.** History is no longer lost when the gateway bounces.
  * **Owner scoping.** Each conversation records its `owner` (the SSO user, or
    a shared default in demo mode — see `main._conv_owner`). Reads/lists/deletes
    are owner-filtered so user A never sees user B's history. The owner is taken
    from the server-side auth context, NEVER trusted from the client.
  * **Cross-device.** The persisted, owner-scoped `/api/conversations` list is
    the same for a user on any device — the frontend viewer just reads it.

Callers use the module-level functions and pass their `owner`; a `None` owner
means "unscoped" (single-user/demo/internal) and matches everything.

All DB work runs in a worker thread (`asyncio.to_thread`) so the event loop is
never blocked. `append_turn` is serialized with an async lock because it is a
read-modify-write of the turn list.

ponytail: single-process append lock. A multi-worker uvicorn deployment could
still race two appends to the same conversation (last-writer-wins on the turn
list). Zabbix runs the gateway single-process; if that changes, move to an
optimistic seq-check like the Elastic ES backend did.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

logger = logging.getLogger("rst.conversation")

TURN_RETAIN = 4

_init_done = False
_append_lock = asyncio.Lock()


def _db_path() -> Path:
    # Resolved per-call (not cached at import) so tests can monkeypatch the env.
    return Path(
        os.environ.get(
            "RST_CONVERSATION_DB",
            str(Path(__file__).resolve().parent.parent / "state" / "conversations.db"),
        )
    )


def new_id() -> str:
    return uuid.uuid4().hex


def _ttl_seconds() -> float:
    """Idle TTL. Conversations older than this (by last_at) are never returned
    and are pruned opportunistically. Default 7 days; env-tunable."""
    try:
        days = float(os.environ.get("RST_CONVERSATION_TTL_DAYS", "").strip())
        if days > 0:
            return days * 86400
    except (TypeError, ValueError):
        pass
    return 7 * 86400


def _owner_matches(entry_owner: Any, owner: str | None) -> bool:
    """Owner-scope check for read/delete/list.

    - owner is None  → caller didn't scope (single-user/demo or internal); allow.
    - entry_owner is None/missing → legacy row written before owner scoping; allow.
    - otherwise require an exact match.
    """
    if owner is None or entry_owner is None:
        return True
    return entry_owner == owner


# ─────────────────────────────── SQLite plumbing ───────────────────────────────


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn


def _ensure_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS conversations (
            id TEXT PRIMARY KEY,
            owner TEXT,
            turns_json TEXT NOT NULL,
            created_at REAL NOT NULL,
            last_at REAL NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_conv_owner_last ON conversations(owner, last_at)"
    )
    conn.commit()


def _init_sync() -> None:
    global _init_done
    conn = _connect()
    try:
        _ensure_schema(conn)
        _init_done = True
    finally:
        conn.close()


async def init() -> None:
    await asyncio.to_thread(_init_sync)


def _row_to_entry(r: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": r["id"],
        "owner": r["owner"],
        "turns": json.loads(r["turns_json"]) if r["turns_json"] else [],
        "last_at": r["last_at"],
        "created_at": r["created_at"],
    }


def _summary(e: dict[str, Any]) -> dict[str, Any]:
    turns = e.get("turns") or []
    return {
        "id": e["id"],
        "created_at": e["created_at"],
        "last_at": e["last_at"],
        "turn_count": len(turns),
        "first_question": (turns[0]["question"] if turns else None),
    }


# ─────────────────────────────── public async API ───────────────────────────────


def _get_sync(conv_id: str) -> dict[str, Any] | None:
    if not _init_done:
        _init_sync()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT * FROM conversations WHERE id = ?", (conv_id,)
        ).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    entry = _row_to_entry(row)
    if (time.time() - float(entry["last_at"])) > _ttl_seconds():
        # Expired — prune and treat as gone.
        _delete_sync(conv_id)
        return None
    return entry


async def get(conv_id: str, owner: str | None = None) -> dict[str, Any] | None:
    entry = await asyncio.to_thread(_get_sync, conv_id)
    if entry is None:
        return None
    if not _owner_matches(entry.get("owner"), owner):
        return None
    return entry


def _create_sync(owner: str | None) -> dict[str, Any]:
    if not _init_done:
        _init_sync()
    now = time.time()
    new = new_id()
    entry = {"id": new, "owner": owner, "turns": [], "created_at": now, "last_at": now}
    conn = _connect()
    try:
        conn.execute(
            "INSERT INTO conversations (id, owner, turns_json, created_at, last_at) "
            "VALUES (?,?,?,?,?)",
            (new, owner, json.dumps(entry["turns"]), now, now),
        )
        conn.commit()
    finally:
        conn.close()
    return entry


async def get_or_create(
    conv_id: str | None, owner: str | None = None
) -> tuple[str, dict[str, Any]]:
    if conv_id:
        existing = await get(conv_id, owner)
        if existing:
            return conv_id, existing
    entry = await asyncio.to_thread(_create_sync, owner)
    return entry["id"], entry


def _append_sync(conv_id: str, turn: dict[str, Any], owner: str | None) -> None:
    if not _init_done:
        _init_sync()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT owner, turns_json FROM conversations WHERE id = ?", (conv_id,)
        ).fetchone()
        if not row:
            return
        if not _owner_matches(row["owner"], owner):
            return
        turns = json.loads(row["turns_json"]) if row["turns_json"] else []
        turns.append({"timestamp": time.time(), **turn})
        turns = turns[-TURN_RETAIN:]
        conn.execute(
            "UPDATE conversations SET turns_json = ?, last_at = ? WHERE id = ?",
            (json.dumps(turns), time.time(), conv_id),
        )
        conn.commit()
    finally:
        conn.close()


async def append_turn(conv_id: str, turn: dict[str, Any], owner: str | None = None) -> None:
    # Serialize the read-modify-write so concurrent appends to the same
    # conversation don't clobber each other (single-process; see module docstring).
    async with _append_lock:
        await asyncio.to_thread(_append_sync, conv_id, turn, owner)


def _delete_sync(conv_id: str) -> bool:
    if not _init_done:
        _init_sync()
    conn = _connect()
    try:
        cur = conn.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


async def delete(conv_id: str, owner: str | None = None) -> bool:
    # Owner-scoped delete: only the owner may remove their conversation.
    if owner is not None and await get(conv_id, owner) is None:
        return False
    return await asyncio.to_thread(_delete_sync, conv_id)


def _list_sync(limit: int, offset: int, owner: str | None) -> dict[str, Any]:
    if not _init_done:
        _init_sync()
    cutoff = time.time() - _ttl_seconds()
    where = ["last_at >= ?"]
    args: list[Any] = [cutoff]
    if owner is not None:
        where.append("owner = ?")
        args.append(owner)
    clause = " WHERE " + " AND ".join(where)
    conn = _connect()
    try:
        total = conn.execute(
            f"SELECT COUNT(*) AS c FROM conversations{clause}", args
        ).fetchone()["c"]
        rows = conn.execute(
            f"SELECT * FROM conversations{clause} ORDER BY last_at DESC LIMIT ? OFFSET ?",
            [*args, limit, offset],
        ).fetchall()
        summaries = [_summary(_row_to_entry(r)) for r in rows]
        return {"total": total, "conversations": summaries}
    finally:
        conn.close()


async def list_all(
    limit: int = 30, offset: int = 0, owner: str | None = None
) -> dict[str, Any]:
    return await asyncio.to_thread(_list_sync, limit, offset, owner)
