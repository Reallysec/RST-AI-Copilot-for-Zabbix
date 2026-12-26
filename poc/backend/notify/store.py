# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""SQLite plumbing shared by notify.config and notify.outbox.

The Elastic build kept the notify config doc and the delivery outbox in two ES
indices and leaned on seq_no/primary_term for CAS. Here both live in one SQLite
file (WAL) and CAS is an integer ``version`` column bumped on every write.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

_schema_ready: set[str] = set()


def db_path() -> Path:
    raw = os.environ.get("RST_NOTIFY_DB", "").strip()
    return Path(raw) if raw else Path(__file__).resolve().parent.parent.parent / "state" / "notify.db"


def connect() -> sqlite3.Connection:
    p = db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=10.0)
    conn.row_factory = sqlite3.Row
    if str(p) not in _schema_ready:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS notify_config (
              id TEXT PRIMARY KEY, version INTEGER NOT NULL, doc TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS deliveries (
              id TEXT PRIMARY KEY,
              kind TEXT, ref TEXT, status TEXT,
              next_at REAL, claimed_at REAL, updated_at REAL,
              version INTEGER NOT NULL DEFAULT 0,
              doc TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS idx_deliveries_due ON deliveries(status, next_at);
            CREATE INDEX IF NOT EXISTS idx_deliveries_updated ON deliveries(updated_at);
            """
        )
        conn.commit()
        _schema_ready.add(str(p))
    return conn
