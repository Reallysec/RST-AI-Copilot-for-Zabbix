# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""The user table — accounts, roles, and whether an account still works.

Ported from the Elastic build, storage rewritten from Postgres to SQLite
(`state/users.db`, override with RST_USER_DB; WAL). The same file holds the
session records (see session_store).

Roles: admin / analyst / viewer. The table is seeded on first use with the
environment's account (RST_ADMIN_USERNAME / RST_ADMIN_PASSWORD_HASH, or the
shipped default) as the first administrator.

When password login is off (`session_auth.login_enabled()` false — the
pre-existing shared-secret / admin-token / SSO deployments) this module answers
from that single environment account and refuses writes, so callers never have
to branch on "is there a user table".

ponytail: one short-lived connection per call, no cache. Local SQLite reads are
sub-millisecond, and reading live is what makes "change a role / disable an
account" take effect on the very next request. Add a cache if a profile says so.
"""

from __future__ import annotations

import logging
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger("rst.user_db")

ROLES = ("admin", "analyst", "viewer", "auditor")
DEFAULT_ROLE = "viewer"
_MAX_USERNAME = 64

_inited_for: str | None = None


class UserDbError(ValueError):
    """User-input error with the HTTP status the API layer should answer with."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def db_path() -> Path:
    raw = os.environ.get("RST_USER_DB", "").strip()
    return Path(raw) if raw else Path(__file__).resolve().parent.parent / "state" / "users.db"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect() -> sqlite3.Connection:
    """Autocommit connection; schema + seed on first use per path."""
    global _inited_for
    p = db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=10.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    if _inited_for != str(p):
        _init(conn)
        _inited_for = str(p)
    return conn


def _init(conn: sqlite3.Connection) -> None:
    from . import session_auth

    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            username      TEXT PRIMARY KEY,
            password_hash TEXT NOT NULL,
            role          TEXT NOT NULL,
            disabled      INTEGER NOT NULL DEFAULT 0,
            created_at    TEXT NOT NULL,
            updated_at    TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions (
            sid        TEXT PRIMARY KEY,
            username   TEXT NOT NULL,
            roles_json TEXT NOT NULL,
            issued_at  REAL NOT NULL,
            exp        REAL NOT NULL,
            pw_fp      TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(username);
        CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
        -- 商业许可的同意记录（ee/license_terms.py）；2.2.3 及以前记 EULA，表名沿用。
        CREATE TABLE IF NOT EXISTS eula_acceptances (
            identity    TEXT NOT NULL,
            version     TEXT NOT NULL,
            accepted_at TEXT NOT NULL,
            ip          TEXT NOT NULL DEFAULT '',
            user_agent  TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (identity, version)
        );
        -- 飞书身份 ↔ 本地账号，一对一。open_id 是「本应用 × 本用户」的稳定 ID。
        CREATE TABLE IF NOT EXISTS feishu_links (
            username   TEXT PRIMARY KEY,
            open_id    TEXT NOT NULL UNIQUE,
            union_id   TEXT NOT NULL DEFAULT '',
            tenant_key TEXT NOT NULL DEFAULT '',
            name       TEXT NOT NULL DEFAULT '',
            avatar_url TEXT NOT NULL DEFAULT '',
            bound_at   TEXT NOT NULL
        );
        """
    )
    if conn.execute("SELECT count(*) FROM users").fetchone()[0] == 0:
        now = _now()
        conn.execute(
            "INSERT OR IGNORE INTO users VALUES (?, ?, 'admin', 0, ?, ?)",
            (session_auth.username(), session_auth.password_hash(), now, now),
        )
        logger.info("user_db_seeded", extra={"username": session_auth.username()})
    elif os.environ.get("RST_ADMIN_PASSWORD_HASH", "").strip():
        # Seeded earlier with the shipped default, hash set afterwards (the fix
        # the default-password refusal tells operators to make): apply it.
        if conn.execute(
            "UPDATE users SET password_hash = ?, updated_at = ? "
            "WHERE username = ? AND password_hash = ?",
            (session_auth.password_hash(), _now(), session_auth.username(),
             session_auth.DEFAULT_PASSWORD_HASH),
        ).rowcount:
            logger.info("user_db_seed_password_applied")


def enabled() -> bool:
    """The user table is in force exactly when password login is."""
    from . import session_auth

    return session_auth.login_enabled()


# ───────────────────────────── reads ─────────────────────────────


def _row(r: sqlite3.Row) -> dict[str, Any]:
    role = r["role"] if r["role"] in ROLES else DEFAULT_ROLE
    return {
        "username": r["username"], "password_hash": r["password_hash"], "role": role,
        "disabled": bool(r["disabled"]), "created_at": r["created_at"],
        "updated_at": r["updated_at"],
    }


def get(username: str) -> dict[str, Any] | None:
    name = (username or "").strip()
    if not enabled():
        from . import session_auth

        if name != session_auth.username():
            return None
        return {"username": name, "password_hash": session_auth.password_hash(),
                "role": "admin", "disabled": False}
    with closing(connect()) as conn:
        r = conn.execute("SELECT * FROM users WHERE username = ?", (name,)).fetchone()
    return _row(r) if r else None


def list_users() -> list[dict[str, Any]]:
    """Every account, without password hashes, sorted by name."""
    if not enabled():
        from . import session_auth

        rec = get(session_auth.username())
        return [{k: v for k, v in rec.items() if k != "password_hash"}] if rec else []
    with closing(connect()) as conn:
        rows = conn.execute("SELECT * FROM users ORDER BY username").fetchall()
    return [{k: v for k, v in _row(r).items() if k != "password_hash"} for r in rows]


def role_of(username: str) -> str | None:
    """Live role, or None when the account is gone or disabled."""
    rec = get(username)
    if rec is None or rec.get("disabled"):
        return None
    return str(rec.get("role") or DEFAULT_ROLE)


def password_hash_of(username: str) -> str | None:
    rec = get(username)
    return str(rec["password_hash"]) if rec else None


def any_with_hash(password_hash: str) -> bool:
    """True when an enabled account still carries `password_hash`."""
    if not enabled():
        from . import session_auth

        return session_auth.password_hash() == password_hash
    with closing(connect()) as conn:
        return conn.execute(
            "SELECT 1 FROM users WHERE password_hash = ? AND disabled = 0 LIMIT 1",
            (password_hash,),
        ).fetchone() is not None


# ───────────────────────────── writes ─────────────────────────────


def _require_db() -> None:
    if not enabled():
        raise UserDbError(
            "未启用密码登录（RST_LOGIN_ENABLED），用户管理不可用。", 409,
        )


def _check_role(role: str) -> str:
    if role not in ROLES:
        raise UserDbError(f"未知角色 {role!r}，可选：{', '.join(ROLES)}")
    return role


def _check_username(username: str) -> str:
    name = (username or "").strip()
    if not name:
        raise UserDbError("用户名不能为空")
    if len(name) > _MAX_USERNAME or any(ord(c) < 32 or c in "/\\" for c in name):
        raise UserDbError("用户名不合法（最长 64 字符，不能含控制字符或斜杠）")
    return name


def _guarded_write(name: str, sql: str, params: tuple, *, may_remove_admin: bool,
                   last_admin_msg: str) -> None:
    """Run one write under BEGIN IMMEDIATE, refusing to remove the last admin.

    Count-then-write in one write-locked transaction: two concurrent demotions
    of two different admins cannot both see "2 admins" and leave zero.
    """
    with closing(connect()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            admins = {r[0] for r in conn.execute(
                "SELECT username FROM users WHERE role = 'admin' AND disabled = 0")}
            if may_remove_admin and name in admins and len(admins) <= 1:
                raise UserDbError(last_admin_msg)
            if conn.execute(sql, params).rowcount == 0:
                raise UserDbError(f"用户 {name} 不存在", 404)
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise


def create_user(username: str, password_hash: str, role: str) -> None:
    _require_db()
    name = _check_username(username)
    _check_role(role)
    now = _now()
    with closing(connect()) as conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO users VALUES (?, ?, ?, 0, ?, ?)",
            (name, password_hash, role, now, now),
        )
    if cur.rowcount == 0:
        raise UserDbError(f"用户 {name} 已存在", 409)


def update_user(username: str, *, password_hash: str | None = None,
                role: str | None = None, disabled: bool | None = None) -> None:
    """Change only the fields passed. Demoting/disabling the last admin is refused."""
    _require_db()
    name = (username or "").strip()
    if role is not None:
        _check_role(role)
    sets, params = [], []
    if password_hash is not None:
        sets.append("password_hash = ?")
        params.append(password_hash)
    if role is not None:
        sets.append("role = ?")
        params.append(role)
    if disabled is not None:
        sets.append("disabled = ?")
        params.append(1 if disabled else 0)
    if not sets:
        if get(name) is None:
            raise UserDbError(f"用户 {name} 不存在", 404)
        return
    sets.append("updated_at = ?")
    params += [_now(), name]
    _guarded_write(
        name, f"UPDATE users SET {', '.join(sets)} WHERE username = ?", tuple(params),
        may_remove_admin=(role is not None and role != "admin") or disabled is True,
        last_admin_msg="不能降级或停用最后一个管理员",
    )


def delete_user(username: str) -> None:
    _require_db()
    name = (username or "").strip()
    _guarded_write(
        name, "DELETE FROM users WHERE username = ?", (name,),
        may_remove_admin=True, last_admin_msg="不能删除最后一个管理员",
    )
    unlink_feishu(name)


# ─────────────────────────── 飞书绑定 ───────────────────────────

def _feishu_row(r: sqlite3.Row) -> dict[str, Any]:
    return {"open_id": r["open_id"], "union_id": r["union_id"], "tenant_key": r["tenant_key"],
            "name": r["name"], "avatar_url": r["avatar_url"], "bound_at": r["bound_at"]}


def feishu_of(username: str) -> dict[str, Any] | None:
    """The Feishu identity bound to ``username``, or None."""
    if not enabled():
        return None
    with closing(connect()) as conn:
        r = conn.execute("SELECT * FROM feishu_links WHERE username = ?",
                         ((username or "").strip(),)).fetchone()
    return _feishu_row(r) if r else None


def feishu_links() -> dict[str, dict[str, Any]]:
    """username → bound Feishu identity, for every bound account."""
    if not enabled():
        return {}
    with closing(connect()) as conn:
        rows = conn.execute("SELECT * FROM feishu_links").fetchall()
    return {r["username"]: _feishu_row(r) for r in rows}


def user_by_open_id(open_id: str) -> str | None:
    if not enabled() or not open_id:
        return None
    with closing(connect()) as conn:
        r = conn.execute("SELECT username FROM feishu_links WHERE open_id = ?",
                         (open_id,)).fetchone()
    return str(r["username"]) if r else None


def link_feishu(username: str, ident: dict[str, Any]) -> None:
    """Bind a Feishu identity to an existing account. One Feishu identity binds
    one account; rebinding the same account replaces its old identity."""
    _require_db()
    name = (username or "").strip()
    open_id = str(ident.get("open_id") or "")
    if not open_id:
        raise UserDbError("飞书未返回 open_id")
    if get(name) is None:
        raise UserDbError(f"用户 {name} 不存在", 404)
    owner = user_by_open_id(open_id)
    if owner and owner != name:
        raise UserDbError(f"该飞书账号已绑定到 {owner}", 409)
    with closing(connect()) as conn:
        conn.execute(
            "INSERT INTO feishu_links VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(username) DO UPDATE SET open_id = excluded.open_id, "
            "union_id = excluded.union_id, tenant_key = excluded.tenant_key, "
            "name = excluded.name, avatar_url = excluded.avatar_url, bound_at = excluded.bound_at",
            (name, open_id, str(ident.get("union_id") or ""), str(ident.get("tenant_key") or ""),
             str(ident.get("name") or "")[:128], str(ident.get("avatar_url") or "")[:1024], _now()),
        )


def unlink_feishu(username: str) -> bool:
    if not enabled():
        return False
    with closing(connect()) as conn:
        cur = conn.execute("DELETE FROM feishu_links WHERE username = ?", ((username or "").strip(),))
    return cur.rowcount > 0
