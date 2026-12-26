# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""SQLite store for the monitoring-health baseline: rules, runs, per-host results.

Same shape as the other Z stores (analysis_store / audit_store): one file
under the state dir, sync sqlite3 wrapped in asyncio.to_thread. WAL so the
scheduler's write doesn't block the page reading the last run.
Host scores are not stored separately — they are a GROUP BY over results,
so they can never drift from the rows they summarise.
"""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from .rules import BUNDLED_RULES

_lock = threading.Lock()
_init_done = False


def _db_path() -> Path:
    raw = os.environ.get("RST_BASELINE_DB", "").strip()
    return Path(raw) if raw else Path(__file__).resolve().parents[2] / "state" / "baseline.db"


def _keep_runs() -> int:
    try:
        return max(1, int(os.environ.get("RST_BASELINE_KEEP_RUNS", "30")))
    except ValueError:
        return 30


def _connect() -> sqlite3.Connection:
    p = _db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def _init_sync() -> None:
    global _init_done
    with _lock:
        if _init_done:
            return
        conn = _connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
                CREATE TABLE IF NOT EXISTS rules (rule_id TEXT PRIMARY KEY, doc TEXT, updated_at REAL);
                CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, started_at TEXT, summary TEXT);
                CREATE TABLE IF NOT EXISTS results (
                  run_id TEXT, rule_id TEXT, hostid TEXT, host TEXT, device_class TEXT,
                  title TEXT, category TEXT, severity TEXT, verdict TEXT, actual TEXT,
                  remediation TEXT, checked_at TEXT);
                CREATE INDEX IF NOT EXISTS idx_bl_results_run ON results(run_id, host);
                """
            )
            # Seed once, not "whenever empty": an admin who deleted every rule
            # must not see them come back on the next restart.
            if not conn.execute("SELECT 1 FROM meta WHERE k='seeded'").fetchone():
                now = time.time()
                conn.executemany(
                    "INSERT OR IGNORE INTO rules VALUES (?,?,?)",
                    [(r["rule_id"], json.dumps({**r, "enabled": True, "builtin": True}, ensure_ascii=False), now)
                     for r in BUNDLED_RULES],
                )
                conn.execute("INSERT INTO meta VALUES ('seeded', '1')")
            conn.commit()
            _init_done = True
        finally:
            conn.close()


def _run(fn, *args):
    def wrapped():
        _init_sync()
        conn = _connect()
        try:
            return fn(conn, *args)
        finally:
            conn.close()
    return asyncio.to_thread(wrapped)


async def init() -> None:
    await asyncio.to_thread(_init_sync)


# ─────────────────────────── rules ───────────────────────────

def _list_rules(conn) -> list[dict[str, Any]]:
    return [json.loads(r["doc"]) for r in conn.execute("SELECT doc FROM rules ORDER BY rule_id")]


async def list_rules() -> list[dict[str, Any]]:
    return await _run(_list_rules)


async def enabled_rules() -> list[dict[str, Any]]:
    return [r for r in await list_rules() if r.get("enabled", True)]


def _upsert_rule(conn, rule: dict[str, Any]) -> None:
    conn.execute("INSERT OR REPLACE INTO rules VALUES (?,?,?)",
                 (rule["rule_id"], json.dumps(rule, ensure_ascii=False), time.time()))
    conn.commit()


async def upsert_rule(rule: dict[str, Any]) -> None:
    await _run(_upsert_rule, rule)


def _delete_rule(conn, rule_id: str) -> bool:
    n = conn.execute("DELETE FROM rules WHERE rule_id=?", (rule_id,)).rowcount
    conn.commit()
    return n > 0


async def delete_rule(rule_id: str) -> bool:
    return await _run(_delete_rule, rule_id)


# ─────────────────────────── runs / results ───────────────────────────

_RESULT_COLS = ("run_id", "rule_id", "hostid", "host", "device_class", "title", "category",
                "severity", "verdict", "actual", "remediation", "checked_at")


def _write_run(conn, summary: dict[str, Any], results: list[dict[str, Any]]) -> None:
    conn.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?)",
                 (summary["run_id"], summary["started_at"], json.dumps(summary, ensure_ascii=False)))
    conn.executemany(
        f"INSERT INTO results ({','.join(_RESULT_COLS)}) VALUES ({','.join('?' * len(_RESULT_COLS))})",
        [tuple(r.get(c) for c in _RESULT_COLS) for r in results],
    )
    old = [r["run_id"] for r in conn.execute(
        "SELECT run_id FROM runs ORDER BY started_at DESC LIMIT -1 OFFSET ?", (_keep_runs(),))]
    for rid in old:
        conn.execute("DELETE FROM results WHERE run_id=?", (rid,))
        conn.execute("DELETE FROM runs WHERE run_id=?", (rid,))
    conn.commit()


async def write_run(summary: dict[str, Any], results: list[dict[str, Any]]) -> None:
    await _run(_write_run, summary, results)


def _list_runs(conn, size: int) -> list[dict[str, Any]]:
    return [json.loads(r["summary"]) for r in conn.execute(
        "SELECT summary FROM runs ORDER BY started_at DESC LIMIT ?", (size,))]


async def list_runs(size: int = 50) -> list[dict[str, Any]]:
    return await _run(_list_runs, max(1, min(size, 500)))


async def latest_run() -> dict[str, Any] | None:
    runs = await list_runs(1)
    return runs[0] if runs else None


def _list_results(conn, run_id, host, verdict, rule_id, size) -> list[dict[str, Any]]:
    where, args = ["run_id=?"], [run_id]
    for col, val in (("host", host), ("verdict", verdict), ("rule_id", rule_id)):
        if val:
            where.append(f"{col}=?")
            args.append(val)
    rows = conn.execute(
        f"SELECT * FROM results WHERE {' AND '.join(where)} ORDER BY host, rule_id LIMIT ?",
        [*args, size])
    return [dict(r) for r in rows]


async def list_results(run_id: str, host: str | None = None, verdict: str | None = None,
                       rule_id: str | None = None, size: int = 1000) -> list[dict[str, Any]]:
    return await _run(_list_results, run_id, host, verdict, rule_id, max(1, min(size, 10000)))


def _host_scores(conn, run_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT hostid, host, device_class,
                  SUM(verdict='pass') AS pass, SUM(verdict='fail') AS fail,
                  SUM(verdict='error') AS error, SUM(verdict='manual_review') AS manual_review
           FROM results WHERE run_id=? GROUP BY hostid, host, device_class""", (run_id,))
    out = []
    for r in rows:
        d = dict(r)
        denom = d["pass"] + d["fail"]
        d["score"] = round(d["pass"] / denom * 100, 1) if denom else None
        out.append(d)
    # Worst first: that's the list an operator works down.
    return sorted(out, key=lambda d: (d["score"] is None, d["score"] if d["score"] is not None else 0))


async def host_scores(run_id: str) -> list[dict[str, Any]]:
    return await _run(_host_scores, run_id)
