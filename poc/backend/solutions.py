# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Solutions store — validated (question, host group, Zabbix API call) examples.

User asks in natural language → we generate a Zabbix JSON-RPC call → executing
it returns rows → we remember (question, host group, call) as a proven example.
Next time a similar question comes in for the same host group the model gets
that example as a few-shot reference instead of guessing item keys from
scratch. The library fills itself at a customer site with no curator.

Failure signals (wired by main.py, this module exposes the primitives):
  - a thumbs-down → `reject_by_question`
  - the same owner re-asks a rephrased question shortly after →
    `recent_questions` lets the caller retire the earlier attempt.

Cooldown: a fresh record hasn't yet survived "no immediate re-ask", so
`find_similar` skips anything younger than RST_SOLUTION_COOLDOWN_S (default
300s) — a query-time filter, no background job.

Retrieval: cosine over the stored question vectors when an embedding model is
configured, character-bigram similarity otherwise. SQLite (WAL) under the state
dir, like the other Zabbix-side stores.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import os
import sqlite3
import time
from pathlib import Path
from typing import Any

from .embeddings import embedding_configured, get_embedding_client
from .prompts import _fenced

logger = logging.getLogger("rst.solutions")

DEFAULT_COOLDOWN_S = 300
# Short-question-to-short-question cosine: a rephrasing scores ~0.93, unrelated
# questions ~0.7 (measured on bge-m3 in the Elastic build).
DEFAULT_MIN_SCORE = 0.85
# Bigram Dice floor for the no-embedding path.
DEFAULT_MIN_SIM = 0.25
# ponytail: linear scan over the newest N rows per (owner, group); move to a
# vector index if a single group ever holds tens of thousands of examples.
_SCAN_LIMIT = 500


def _db_path() -> Path:
    raw = os.environ.get("RST_SOLUTIONS_DB", "").strip()
    return Path(raw) if raw else Path(__file__).resolve().parent.parent / "state" / "solutions.db"


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    try:
        v = float(raw) if raw else default
        return v if v >= 0 else default
    except ValueError:
        logger.warning("invalid_env_number", extra={"name": name, "value": raw})
        return default


def _connect() -> sqlite3.Connection:
    p = _db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=10.0)
    conn.row_factory = sqlite3.Row
    # ponytail: schema check on every connect — idempotent and cheap at this
    # call rate; no init step to forget in lifespan.
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS solutions (
          id TEXT PRIMARY KEY, owner TEXT NOT NULL, host_group TEXT NOT NULL,
          question TEXT NOT NULL, call_json TEXT NOT NULL, hits INTEGER,
          vector_json TEXT, created_at REAL, rejected INTEGER DEFAULT 0,
          reject_reason TEXT)
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_solutions_owner_group "
        "ON solutions(owner, host_group, created_at)"
    )
    return conn


def _run(fn, *args):
    def _job():
        conn = _connect()
        try:
            return fn(conn, *args)
        finally:
            conn.close()
    return asyncio.to_thread(_job)


def _doc_id(owner: str, index: str, question: str, dsl: dict[str, Any]) -> str:
    """Deterministic, so a repeated (owner, group, question, call) overwrites."""
    key = f"{owner}|{index}|{question}|{json.dumps(dsl, sort_keys=True)}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]


async def _embed(text: str) -> list[float] | None:
    if not embedding_configured():
        return None
    try:
        vecs = await get_embedding_client().embed_texts([text])
        return vecs[0] if vecs and vecs[0] else None
    except Exception as e:  # noqa: BLE001
        logger.warning("solutions_embed_failed", extra={"error": str(e)[:200]})
        return None


async def record_success(
    question: str, index: str, dsl: dict[str, Any], hits: int, owner: str,
) -> str | None:
    """Store a call that returned rows. hits <= 0 proved nothing → skipped.
    An embedding failure stores the example without a vector."""
    if not question or not question.strip() or not isinstance(dsl, dict) or hits <= 0:
        return None
    if not isinstance(owner, str):
        raise TypeError(f"owner must be a str, got {type(owner).__name__}")
    doc_id = _doc_id(owner, index, question, dsl)
    vec = await _embed(question)

    def _write(conn: sqlite3.Connection) -> None:
        conn.execute(
            "INSERT OR REPLACE INTO solutions (id, owner, host_group, question, call_json, "
            "hits, vector_json, created_at, rejected, reject_reason) VALUES (?,?,?,?,?,?,?,?,0,NULL)",
            (doc_id, owner, index, question, json.dumps(dsl, ensure_ascii=False), int(hits),
             json.dumps(vec) if vec else None, time.time()),
        )
        conn.commit()

    await _run(_write)
    logger.info("solution_recorded", extra={"doc_id": doc_id, "index": index, "hits": hits})
    return doc_id


async def reject_by_question(question: str, index: str, owner: str, reason: str) -> int:
    """Retire every stored call for exactly this (owner, group, question).
    The question identifies "this answer was wrong", not the call bytes."""
    if not question or not question.strip():
        return 0

    def _update(conn: sqlite3.Connection) -> int:
        cur = conn.execute(
            "UPDATE solutions SET rejected=1, reject_reason=? "
            "WHERE owner=? AND host_group=? AND question=?",
            (reason, owner, index, question),
        )
        conn.commit()
        return cur.rowcount

    try:
        n = await _run(_update)
    except Exception as e:  # noqa: BLE001
        logger.warning("solutions_reject_failed", extra={"error": str(e)[:300]})
        return 0
    logger.info("solution_rejected", extra={"index": index, "reason": reason[:200], "updated": n})
    return n


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


async def find_similar(
    question: str, index: str, top_k: int = 3, owner: str | None = None,
) -> list[dict[str, Any]]:
    """Validated examples similar to `question` for the same host group.

    Best-effort: any storage / embedding error returns []. `owner` limits recall
    to that person's own examples — the library feeds few-shot prompts, and
    cross-user sharing would let any writer steer everyone else's generations.
    """
    if not question or not question.strip():
        return []
    cutoff = time.time() - _env_float("RST_SOLUTION_COOLDOWN_S", DEFAULT_COOLDOWN_S)

    def _select(conn: sqlite3.Connection) -> list[sqlite3.Row]:
        sql = ("SELECT question, call_json, host_group, hits, vector_json, created_at "
               "FROM solutions WHERE rejected=0 AND created_at<=? AND host_group=?")
        args: list[Any] = [cutoff, index]
        if owner:
            sql += " AND owner=?"
            args.append(owner)
        sql += " ORDER BY created_at DESC LIMIT ?"
        args.append(_SCAN_LIMIT)
        return conn.execute(sql, args).fetchall()

    try:
        rows = await _run(_select)
    except Exception as e:  # noqa: BLE001
        logger.warning("solutions_find_similar_failed", extra={"error": str(e)[:300]})
        return []
    if not rows:
        return []

    qvec = await _embed(question)
    scored: list[tuple[float, sqlite3.Row]] = []
    if qvec is not None:
        floor = _env_float("RST_SOLUTION_MIN_SCORE", DEFAULT_MIN_SCORE)
        for r in rows:
            if not r["vector_json"]:
                continue
            s = _cosine(qvec, json.loads(r["vector_json"]))
            if s >= floor:
                scored.append((s, r))
    else:
        floor = _env_float("RST_SOLUTION_MIN_SIM", DEFAULT_MIN_SIM)
        for r in rows:
            s = cheap_similarity(question, r["question"])
            if s >= floor:
                scored.append((s, r))
    scored.sort(key=lambda t: t[0], reverse=True)
    return [
        {
            "question": r["question"],
            "dsl": json.loads(r["call_json"]),
            "index": r["host_group"],
            "hits": r["hits"],
            "score": round(s, 4),
            "created_at": r["created_at"],
        }
        for s, r in scored[:top_k]
    ]


async def recent_questions(owner: str, within_s: int = 300, limit: int = 10) -> list[dict[str, Any]]:
    """This owner's questions (rejected included) from the last `within_s` seconds."""
    since = time.time() - within_s

    def _select(conn: sqlite3.Connection) -> list[dict[str, Any]]:
        rows = conn.execute(
            "SELECT question, host_group, created_at, rejected FROM solutions "
            "WHERE owner=? AND created_at>=? ORDER BY created_at DESC LIMIT ?",
            (owner, since, limit),
        ).fetchall()
        return [
            {"question": r["question"], "index": r["host_group"],
             "created_at": r["created_at"], "rejected": bool(r["rejected"])}
            for r in rows
        ]

    try:
        return await _run(_select)
    except Exception as e:  # noqa: BLE001
        logger.warning("solutions_recent_questions_failed", extra={"error": str(e)[:300]})
        return []


def _char_ngrams(s: str, n: int = 2) -> set[str]:
    s = (s or "").strip()
    if len(s) < n:
        return {s} if s else set()
    return {s[i: i + n] for i in range(len(s) - n + 1)}


def cheap_similarity(a: str, b: str) -> float:
    """Embedding-free similarity, 0..1: character-bigram Dice coefficient.
    Works on CJK text with no whitespace tokenisation to lean on."""
    ga, gb = _char_ngrams(a), _char_ngrams(b)
    if not ga or not gb:
        return 0.0
    return (2.0 * len(ga & gb)) / (len(ga) + len(gb))


def examples_block(examples: list[dict[str, Any]] | None) -> str:
    """Few-shot block appended to the NL→Zabbix-API user prompt.

    The question text is whatever someone typed, so it is fenced like any other
    untrusted input; the call is our own validated output and goes in as JSON.
    """
    if not examples:
        return ""
    lines = [
        "",
        "本机历史上对相似问题生成过、并且**确实查到了数据**的 Zabbix API 调用（照着它们的"
        "方法、item key 和参数结构写，但必须按当前问题调整条件，不要整段照抄；与给定监控项"
        "冲突时以监控项为准）:",
    ]
    for i, ex in enumerate(examples[:3], 1):
        q = str(ex.get("question") or "")
        dsl = ex.get("dsl")
        if not q or not isinstance(dsl, dict):
            continue
        lines.append(f"[范例 {i}]")
        lines.append(f"  问题: {_fenced('EXAMPLE-QUESTION', q[:300])}")
        lines.append(f"  调用: {json.dumps(dsl, ensure_ascii=False)[:600]}")
    if len(lines) <= 2:
        return ""
    return "\n".join(lines) + "\n"
