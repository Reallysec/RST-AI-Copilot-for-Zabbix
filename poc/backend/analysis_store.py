# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Analysis archive — persist investigation & triage results for later review.

SQLite-backed (the Zabbix gateway has no ES), best-effort: any DB hiccup degrades
to "not recorded", never a failed analysis response. Owner isolation + TTL mirror
conversation.py. Public interface matches the Elastic version so main.py wires the
same way: record(kind, doc, owner) / list_records(kind, limit, before, owner) /
get_record(rec_id, owner).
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

logger = logging.getLogger("rst.analysis")

SEVERITY_ORDER = ["info", "low", "medium", "high", "critical"]
# Kinds the archive list shows by default. Other kinds (e.g. result_explain from
# /api/explain-result) are stored for get_record() but are not "analyses" the
# records page can render, so an unfiltered listing leaves them out.
LISTED_KINDS = ("investigation", "triage")
# DB path the table was created in; a different RST_ANALYSIS_DB re-inits.
_init_path: Path | None = None


def _db_path() -> Path:
    raw = os.environ.get("RST_ANALYSIS_DB", "").strip()
    return Path(raw) if raw else Path(__file__).resolve().parent.parent / "state" / "analysis.db"


def _ttl_seconds() -> float:
    try:
        days = float(os.environ.get("RST_ANALYSIS_TTL_DAYS", "").strip())
        if days > 0:
            return days * 86400
    except (TypeError, ValueError):
        pass
    return 30 * 86400


def _owner_matches(entry_owner: Any, owner: str | None) -> bool:
    if owner is None or entry_owner is None:
        return True
    return entry_owner == owner


def _clip(s: Any, n: int) -> str:
    return (str(s) if s is not None else "")[:n]


def _max_severity(sevs: list[Any]) -> str:
    best = "info"
    for s in sevs:
        if s in SEVERITY_ORDER and SEVERITY_ORDER.index(s) > SEVERITY_ORDER.index(best):
            best = s
    return best


def _derive(kind: str, doc: dict) -> dict:
    if not isinstance(doc, dict):
        doc = {}
    if kind == "triage":
        clusters = doc.get("clusters") if isinstance(doc.get("clusters"), list) else []
        total = doc.get("total_clusters")
        n = total if isinstance(total, int) else len(clusters)
        top = clusters[0] if clusters else {}
        return {
            "title": f"{n} 个 cluster 分诊",
            "summary": _clip(top.get("recommendation"), 400),
            "severity": _max_severity([c.get("severity") for c in clusters if isinstance(c, dict)]),
            "subject_type": "triage",
            "subject_value": f"{n} clusters",
        }
    # investigation
    assets = doc.get("affected_assets") if isinstance(doc.get("affected_assets"), list) else []
    first = assets[0] if assets and isinstance(assets[0], dict) else {}
    sev = doc.get("severity")
    return {
        "title": _clip(doc.get("alert_type") or doc.get("summary"), 40) or "unknown",
        "summary": _clip(doc.get("summary"), 400),
        "severity": sev if sev in SEVERITY_ORDER else "info",
        "subject_type": _clip(first.get("type"), 20) or "unknown",
        "subject_value": _clip(first.get("id"), 120),
    }


# ─────────────────────────────── SQLite plumbing ───────────────────────────────


def _connect() -> sqlite3.Connection:
    p = _db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn


def _init_sync() -> None:
    global _init_path
    conn = _connect()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS analysis_records (
              id TEXT PRIMARY KEY, kind TEXT, created_at REAL, owner TEXT,
              severity TEXT, title TEXT, summary TEXT,
              subject_type TEXT, subject_value TEXT,
              masking_mode TEXT, degraded INTEGER, payload_json TEXT)
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_analysis_owner_created "
            "ON analysis_records(owner, created_at)"
        )
        conn.commit()
        _init_path = _db_path()
    finally:
        conn.close()


async def init() -> None:
    await asyncio.to_thread(_init_sync)


def _record_sync(kind: str, doc: dict, owner: str | None, masking_mode: str) -> str | None:
    if _init_path != _db_path():
        _init_sync()
    rec_id = uuid.uuid4().hex
    d = _derive(kind, doc)
    conn = _connect()
    try:
        conn.execute(
            "INSERT INTO analysis_records "
            "(id, kind, created_at, owner, severity, title, summary, subject_type, "
            " subject_value, masking_mode, degraded, payload_json) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                rec_id, kind, time.time(), owner, d["severity"], d["title"], d["summary"],
                d["subject_type"], d["subject_value"], masking_mode,
                1 if (isinstance(doc, dict) and doc.get("degraded")) else 0,
                json.dumps(doc, ensure_ascii=False),
            ),
        )
        conn.commit()
        return rec_id
    finally:
        conn.close()


async def record(kind: str, doc: dict, owner: str | None = None) -> str | None:
    from .field_masking import current_mode
    try:
        return await asyncio.to_thread(_record_sync, kind, doc, owner, current_mode())
    except Exception as e:  # noqa: BLE001
        logger.warning(f"analysis record failed ({kind}): {e}")
        return None


_SUMMARY_COLS = "id, kind, created_at, title, summary, severity, subject_type, subject_value"


def _row_summary(r: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": r["id"], "kind": r["kind"], "created_at": r["created_at"],
        "title": r["title"], "summary": r["summary"], "severity": r["severity"],
        "subject": {"type": r["subject_type"], "value": r["subject_value"]},
    }


def _list_sync(
    kind: str | None, limit: int, before: float | None, owner: str | None, q: str | None = None,
) -> dict:
    if _init_path != _db_path():
        _init_sync()
    where = ["created_at >= ?"]
    args: list[Any] = [time.time() - _ttl_seconds()]
    if before is not None:
        where.append("created_at < ?"); args.append(before)
    if owner is not None:
        where.append("owner = ?"); args.append(owner)
    if kind:
        where.append("kind = ?"); args.append(kind)
    else:
        where.append(f"kind IN ({', '.join('?' * len(LISTED_KINDS))})"); args.extend(LISTED_KINDS)
    if q:
        # ponytail: LIKE scan over title/summary/subject; FTS5 if the archive grows large.
        like = "%" + q.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"
        where.append(
            "(title LIKE ? ESCAPE '!' OR summary LIKE ? ESCAPE '!' OR subject_value LIKE ? ESCAPE '!')"
        )
        args += [like, like, like]
    clause = " WHERE " + " AND ".join(where)
    conn = _connect()
    try:
        total = conn.execute(
            f"SELECT COUNT(*) c FROM analysis_records{clause}", args
        ).fetchone()["c"]
        rows = conn.execute(
            f"SELECT {_SUMMARY_COLS} FROM analysis_records{clause} "
            f"ORDER BY created_at DESC LIMIT ?",
            [*args, limit],
        ).fetchall()
        return {"total": total, "records": [_row_summary(r) for r in rows]}
    finally:
        conn.close()


async def list_records(
    kind: str | None, limit: int, before: float | None, owner: str | None, q: str | None = None,
) -> dict:
    return await asyncio.to_thread(_list_sync, kind, limit, before, owner, (q or "").strip()[:200] or None)


def _get_sync(rec_id: str) -> dict | None:
    if _init_path != _db_path():
        _init_sync()
    conn = _connect()
    try:
        r = conn.execute(
            "SELECT * FROM analysis_records WHERE id = ?", (rec_id,)
        ).fetchone()
    finally:
        conn.close()
    if not r:
        return None
    return {
        "id": r["id"], "kind": r["kind"], "created_at": r["created_at"], "owner": r["owner"],
        "severity": r["severity"], "title": r["title"], "summary": r["summary"],
        "subject": {"type": r["subject_type"], "value": r["subject_value"]},
        "masking_mode": r["masking_mode"], "degraded": bool(r["degraded"]),
        "payload": json.loads(r["payload_json"]) if r["payload_json"] else {},
    }


async def get_record(rec_id: str, owner: str | None = None) -> dict | None:
    rec = await asyncio.to_thread(_get_sync, rec_id)
    if rec is None:
        return None
    if not _owner_matches(rec.get("owner"), owner):
        return None
    if (time.time() - float(rec.get("created_at") or 0)) > _ttl_seconds():
        return None
    return rec
