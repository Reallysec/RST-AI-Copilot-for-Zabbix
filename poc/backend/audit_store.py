# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""SQLite-backed audit store.

The Elastic build wrote audit events into an ES index and aggregated them with
ES aggs. The Zabbix gateway has no search backend, so audit lives in a local
SQLite file instead. Same event shape, same query/summary surface — just a
different storage engine.

All DB work runs in a worker thread (`asyncio.to_thread`) so the event loop is
never blocked. Writes are best-effort; failures are logged, never raised.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger("rst.audit_store")

_DB_PATH = Path(
    os.environ.get(
        "RST_AUDIT_DB",
        str(Path(__file__).resolve().parent.parent / "state" / "audit.db"),
    )
)
_init_done = False


def _connect() -> sqlite3.Connection:
    _DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(_DB_PATH), timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn


def _ensure_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            action TEXT,
            outcome TEXT,
            idx TEXT,
            username TEXT,
            user_json TEXT,
            license_status TEXT,
            prompt_version TEXT,
            duration_ms INTEGER,
            error TEXT,
            source_ip TEXT,
            extra_json TEXT
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts)")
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


def _insert_sync(body: dict[str, Any]) -> None:
    if not _init_done:
        _init_sync()
    user = body.get("user")
    username = user.get("username") if isinstance(user, dict) else None
    conn = _connect()
    try:
        conn.execute(
            """
            INSERT INTO events
              (ts, action, outcome, idx, username, user_json, license_status,
               prompt_version, duration_ms, error, source_ip, extra_json)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                body.get("@timestamp"),
                body.get("action"),
                body.get("outcome"),
                body.get("index"),
                username,
                json.dumps(user, ensure_ascii=False) if user is not None else None,
                body.get("license_status"),
                body.get("prompt_version"),
                body.get("duration_ms"),
                body.get("error"),
                body.get("source_ip"),
                json.dumps(body.get("extra"), ensure_ascii=False) if body.get("extra") else None,
            ),
        )
        conn.commit()
    finally:
        conn.close()


async def insert(body: dict[str, Any]) -> None:
    try:
        await asyncio.to_thread(_insert_sync, body)
    except Exception as e:  # noqa: BLE001
        logger.warning("audit_store_insert_failed", extra={"error": str(e)})


def _row_to_event(r: sqlite3.Row) -> dict[str, Any]:
    return {
        "@timestamp": r["ts"],
        "action": r["action"],
        "outcome": r["outcome"],
        "index": r["idx"],
        "user": json.loads(r["user_json"]) if r["user_json"] else None,
        "license_status": r["license_status"],
        "prompt_version": r["prompt_version"],
        "duration_ms": r["duration_ms"],
        "error": r["error"],
        "source_ip": r["source_ip"],
        "extra": json.loads(r["extra_json"]) if r["extra_json"] else None,
    }


def _query_sync(
    from_ts: str | None, to_ts: str | None, action: str | None, user: str | None,
    target_index: str | None, outcome: str | None, size: int, offset: int,
) -> tuple[int, list[dict[str, Any]]]:
    if not _init_done:
        _init_sync()
    clause, args = _where(from_ts, to_ts, action, user, target_index, outcome)
    conn = _connect()
    try:
        total = conn.execute(f"SELECT COUNT(*) AS c FROM events{clause}", args).fetchone()["c"]
        rows = conn.execute(
            f"SELECT * FROM events{clause} ORDER BY ts DESC LIMIT ? OFFSET ?",
            [*args, size, offset],
        ).fetchall()
        return total, [_row_to_event(r) for r in rows]
    finally:
        conn.close()


def _where(
    from_ts: str | None, to_ts: str | None, action: str | None, user: str | None,
    target_index: str | None, outcome: str | None,
) -> tuple[str, list[Any]]:
    where: list[str] = []
    args: list[Any] = []
    if from_ts:
        where.append("ts >= ?"); args.append(from_ts)
    if to_ts:
        where.append("ts <= ?"); args.append(to_ts)
    if action:
        # Comma-separated = any of these (the AI page counts only model-call actions).
        acts = [a.strip() for a in action.split(",") if a.strip()]
        if len(acts) == 1:
            where.append("action = ?"); args.append(acts[0])
        elif acts:
            where.append(f"action IN ({','.join('?' * len(acts))})"); args.extend(acts)
    if user:
        where.append("username = ?"); args.append(user)
    if target_index:
        where.append("idx = ?"); args.append(target_index)
    if outcome:
        where.append("outcome = ?"); args.append(outcome)
    return ((" WHERE " + " AND ".join(where)) if where else ""), args


def _parse_ts(v: str | None) -> datetime | None:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _bucket_seconds(lo: datetime, hi: datetime) -> int:
    """5m for ≤3h, 1h for ≤48h, else 1d — same widths as the Elastic build."""
    hours = (hi - lo).total_seconds() / 3600
    if hours <= 3:
        return 300
    if hours <= 48:
        return 3600
    return 86400


def _percentile(sorted_vals: list[int], pct: float) -> float | None:
    """Nearest-rank percentile; None when nothing carried a duration."""
    if not sorted_vals:
        return None
    k = max(0, min(len(sorted_vals) - 1, math.ceil(pct / 100 * len(sorted_vals)) - 1))
    return float(sorted_vals[k])


def _summary_sync(
    from_ts: str | None, to_ts: str | None, action: str | None, user: str | None,
    target_index: str | None, outcome: str | None,
) -> dict[str, Any]:
    """Summary over the WHOLE filtered set (not the page): call volume histogram,
    action / outcome / user mix, duration P50/P95. Shape matches the Elastic
    build's `_audit_summary` so the audit page reads either gateway."""
    if not _init_done:
        _init_sync()
    clause, args = _where(from_ts, to_ts, action, user, target_index, outcome)
    conn = _connect()
    try:
        def group(col: str, limit: int) -> list[dict[str, Any]]:
            rows = conn.execute(
                f"SELECT {col} k, COUNT(*) c FROM events{clause} GROUP BY {col} "
                f"HAVING {col} IS NOT NULL ORDER BY c DESC LIMIT {limit}", args,
            ).fetchall()
            return [{"key": r["k"], "count": r["c"]} for r in rows]

        by_action, by_outcome, by_user = group("action", 20), group("outcome", 10), group("username", 10)
        # ponytail: histogram + percentiles in Python over the filtered rows; fine for
        # audit volumes (≤ ~100k rows / 30d). Move to SQL window functions if it isn't.
        rows = conn.execute(f"SELECT ts, outcome, duration_ms FROM events{clause}", args).fetchall()
    finally:
        conn.close()

    hi = _parse_ts(to_ts) or datetime.now(timezone.utc)
    lo = _parse_ts(from_ts) or (hi - timedelta(hours=24))
    width = _bucket_seconds(lo, hi)
    start = int(lo.timestamp()) // width * width
    n_buckets = min(1000, (int(hi.timestamp()) - start) // width + 1)
    counts = [0] * n_buckets
    failed = [0] * n_buckets
    durations: list[int] = []
    for r in rows:
        d = _parse_ts(r["ts"])
        if d is not None:
            i = (int(d.timestamp()) - start) // width
            if 0 <= i < n_buckets:
                counts[i] += 1
                if r["outcome"] == "fail":
                    failed[i] += 1
        if r["duration_ms"] is not None:
            durations.append(int(r["duration_ms"]))
    durations.sort()
    over_time = [
        {
            "ts": datetime.fromtimestamp(start + i * width, timezone.utc).isoformat(),
            "count": counts[i],
            "failed": failed[i],
        }
        for i in range(n_buckets)
    ]
    return {
        "over_time": over_time,
        "by_action": by_action,
        "by_outcome": by_outcome,
        "by_user": by_user,
        "duration_p50_ms": _percentile(durations, 50),
        "duration_p95_ms": _percentile(durations, 95),
    }


async def summary(
    *, from_ts: str | None = None, to_ts: str | None = None, action: str | None = None,
    user: str | None = None, target_index: str | None = None, outcome: str | None = None,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        _summary_sync, from_ts, to_ts, action, user, target_index, outcome
    )


async def query(
    *, from_ts: str | None = None, to_ts: str | None = None, action: str | None = None,
    user: str | None = None, target_index: str | None = None, outcome: str | None = None,
    size: int = 50, offset: int = 0,
) -> tuple[int, list[dict[str, Any]]]:
    return await asyncio.to_thread(
        _query_sync, from_ts, to_ts, action, user, target_index, outcome, size, offset
    )


def _summarize_sync(start_iso: str, end_iso: str) -> dict[str, Any]:
    if not _init_done:
        _init_sync()
    conn = _connect()
    try:
        w = "ts >= ? AND ts <= ?"
        a = [start_iso, end_iso]
        total = conn.execute(f"SELECT COUNT(*) c FROM events WHERE {w}", a).fetchone()["c"]
        success = conn.execute(
            f"SELECT COUNT(*) c FROM events WHERE {w} AND outcome='success'", a
        ).fetchone()["c"]
        fail = conn.execute(
            f"SELECT COUNT(*) c FROM events WHERE {w} AND outcome='fail'", a
        ).fetchone()["c"]
        by_action = []
        for row in conn.execute(
            f"""SELECT action,
                       COUNT(*) cnt,
                       SUM(CASE WHEN outcome='success' THEN 1 ELSE 0 END) s,
                       SUM(CASE WHEN outcome='fail' THEN 1 ELSE 0 END) f
                FROM events WHERE {w} GROUP BY action ORDER BY cnt DESC LIMIT 20""", a
        ).fetchall():
            by_action.append({
                "action": row["action"] or "—",
                "count": row["cnt"], "success": row["s"] or 0, "fail": row["f"] or 0,
            })
        top_indexes = [
            {"index": r["idx"], "count": r["cnt"]}
            for r in conn.execute(
                f"SELECT idx, COUNT(*) cnt FROM events WHERE {w} AND idx IS NOT NULL "
                f"GROUP BY idx ORDER BY cnt DESC LIMIT 10", a
            ).fetchall()
        ]
        top_users = [
            {"user": r["username"], "count": r["cnt"]}
            for r in conn.execute(
                f"SELECT username, COUNT(*) cnt FROM events WHERE {w} AND username IS NOT NULL "
                f"GROUP BY username ORDER BY cnt DESC LIMIT 10", a
            ).fetchall()
        ]
        avg_row = conn.execute(
            f"SELECT AVG(duration_ms) a FROM events WHERE {w} AND duration_ms IS NOT NULL", a
        ).fetchone()
        avg_duration = int(avg_row["a"]) if avg_row and avg_row["a"] is not None else None
        uniq_users = conn.execute(
            f"SELECT COUNT(DISTINCT username) c FROM events WHERE {w} AND username IS NOT NULL", a
        ).fetchone()["c"]
        uniq_idx = conn.execute(
            f"SELECT COUNT(DISTINCT idx) c FROM events WHERE {w} AND idx IS NOT NULL", a
        ).fetchone()["c"]
        return {
            "total": total, "success": success, "fail": fail,
            "success_rate": (success / total) if total else 0.0,
            "unique_users": uniq_users, "unique_indexes": uniq_idx,
            "avg_duration_ms": avg_duration,
            "by_action": by_action, "top_indexes": top_indexes, "top_users": top_users,
        }
    finally:
        conn.close()


async def summarize(start_iso: str, end_iso: str) -> dict[str, Any]:
    return await asyncio.to_thread(_summarize_sync, start_iso, end_iso)
