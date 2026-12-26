# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Server-side session records, and the key that signs them.

Ported from the Elastic build; storage moved from a JSON file to the `sessions`
and `meta` tables of the user database (user_db.db_path()).

* The signing key is random, generated once and persisted — not derived from a
  password, so one user changing theirs does not sign out the whole team. The
  "changing your password signs out your sessions" behaviour is kept by
  recording a fingerprint of the password hash each session was issued under.
* Each session is a row, so logout / disable / password reset can withdraw it.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import time
from contextlib import closing
from typing import Any

from . import user_db


_key_cache: dict[str, bytes] = {}


def signing_key() -> bytes:
    """Read-only on the hot path: the INSERT (a write lock) runs once per db."""
    path = str(user_db.db_path())
    key = _key_cache.get(path)
    if key is not None:
        return key
    with closing(user_db.connect()) as conn:
        row = conn.execute("SELECT v FROM meta WHERE k = 'session_key'").fetchone()
        if row is None:
            conn.execute(
                "INSERT OR IGNORE INTO meta (k, v) VALUES ('session_key', ?)",
                (secrets.token_hex(32),),
            )
            row = conn.execute("SELECT v FROM meta WHERE k = 'session_key'").fetchone()
    key = _key_cache[path] = bytes.fromhex(row[0])
    return key


def password_fingerprint(password_hash: str) -> str:
    return hashlib.sha256(password_hash.encode("utf-8")).hexdigest()[:16]


def create(username: str, roles: list[str], exp: float, pw_fp: str,
           now: float | None = None) -> str:
    t = now if now is not None else time.time()
    sid = secrets.token_urlsafe(16)
    with closing(user_db.connect()) as conn:
        conn.execute("DELETE FROM sessions WHERE exp <= ?", (t,))
        conn.execute(
            "INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?)",
            (sid, username, json.dumps(list(roles)), t, exp, pw_fp),
        )
    return sid


def lookup(sid: str, now: float | None = None) -> dict[str, Any] | None:
    """The live record for `sid`, or None if expired or revoked."""
    t = now if now is not None else time.time()
    with closing(user_db.connect()) as conn:
        r = conn.execute(
            "SELECT * FROM sessions WHERE sid = ? AND exp > ?", (sid, t),
        ).fetchone()
    if not r:
        return None
    return {"username": r["username"], "roles": json.loads(r["roles_json"]),
            "issued_at": r["issued_at"], "exp": r["exp"], "pw_fp": r["pw_fp"]}


def revoke(sid: str) -> None:
    with closing(user_db.connect()) as conn:
        conn.execute("DELETE FROM sessions WHERE sid = ?", (sid,))


def revoke_all(username: str | None = None) -> int:
    """Drop every session, or every session of one account."""
    with closing(user_db.connect()) as conn:
        if username is None:
            return conn.execute("DELETE FROM sessions").rowcount
        return conn.execute("DELETE FROM sessions WHERE username = ?", (username,)).rowcount
