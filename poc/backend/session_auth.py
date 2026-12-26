# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Password login (session cookie) for named accounts.

Ported from the Elastic build. Differences that matter here:

* **Opt-in.** The Zabbix gateway already ships three working modes (shared
  secret behind Caddy, RST_ADMIN_TOKEN, SSO forward-auth). Turning a login page
  on for all of them on upgrade would lock every existing deployment out, so
  password login is on only when the operator asks for it:
  `RST_LOGIN_ENABLED=1`, or setting `RST_ADMIN_PASSWORD_HASH` (an explicit act).
  SSO still wins — with SSO on, password login is off.
* **PBKDF2-SHA256** (stdlib) instead of scrypt.
* Accounts and sessions live in SQLite (`user_db`, `session_store`).

Configuration
-------------
    RST_LOGIN_ENABLED         1/true turns password login on
    RST_ADMIN_USERNAME        seed account name, default "admin"
    RST_ADMIN_PASSWORD_HASH   PBKDF2 hash for the seed account; unset = shipped default
    RST_ALLOW_DEFAULT_PASSWORD 1 lets a remote client log in with the shipped password
    RST_SESSION_TTL_HOURS     session lifetime, default 12

Generate the hash (never put the plaintext in .env):

    python -m backend.session_auth 'your-password'

Session token: `v2.<session-id>.<expiry-epoch>.<hmac>` — see session_store.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import logging
import os
import sys
import time

from starlette.requests import Request
from starlette.responses import Response

from . import session_store

logger = logging.getLogger("rst.session_auth")

# Product-specific: browsers scope cookies by host, not port, so sibling RST
# products on the same host would overwrite each other's session.
COOKIE_NAME = "rst_zabbix_session"
_TOKEN_VERSION = "v2"

# OWASP 2023 figure for PBKDF2-HMAC-SHA256. ~0.3s per hash in CPython; only
# login, password change and account creation pay it.
PBKDF2_ITERATIONS = 600_000

DEFAULT_TTL_HOURS = 12.0

# Login throttle: per source IP and per account name.
_MAX_FAILURES = 10
_FAILURE_WINDOW_S = 300.0
_failures: dict[str, list[float]] = {}
_MAX_TRACKED_KEYS = 2048


def _truthy(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes")


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


# ───────────────────────────── password hashing ─────────────────────────────


def hash_password(password: str, iterations: int | None = None) -> str:
    """Self-describing PBKDF2-SHA256 hash string for `password`."""
    n = iterations or PBKDF2_ITERATIONS
    salt = os.urandom(16)
    key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, n)
    return f"pbkdf2_sha256${n}${_b64e(salt)}${_b64e(key)}"


def verify_password(password: str, stored: str) -> bool:
    """Constant-time check. A malformed hash is "no match", never an exception."""
    try:
        algo, n, salt_b64, key_b64 = stored.strip().split("$")
        if algo != "pbkdf2_sha256":
            return False
        expected = _b64d(key_b64)
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), _b64d(salt_b64), int(n), len(expected),
        )
    except Exception:  # noqa: BLE001 — any malformed field means "no match"
        return False
    return hmac.compare_digest(actual, expected)


# ───────────────────────────── configuration ─────────────────────────────

# Shipped default credential: admin / Admin@123. Fixed salt is fine — the
# password it protects is printed in the docs. A remote login with it is
# refused (see default_password_blocks).
DEFAULT_PASSWORD = "Admin@123"
DEFAULT_PASSWORD_HASH = (
    "pbkdf2_sha256$600000$cnN0LWRlZmF1bHQtc2FsdA$T2EnZ9tIPbbCHUnS96mFF1POv_zr5fi0v663XpYh-k4"
)
DEFAULT_USERNAME = "admin"


def password_hash() -> str:
    return os.environ.get("RST_ADMIN_PASSWORD_HASH", "").strip() or DEFAULT_PASSWORD_HASH


def username() -> str:
    return os.environ.get("RST_ADMIN_USERNAME", "").strip() or DEFAULT_USERNAME


def using_default_password() -> bool:
    """True while any enabled account still has the shipped password hash."""
    from . import user_db

    return user_db.any_with_hash(DEFAULT_PASSWORD_HASH)


_FORWARDING_HEADERS = ("x-forwarded-for", "x-real-ip", "forwarded")


def is_local_request(request: Request) -> bool:
    """True only when both the TCP peer and the real client are on loopback.

    Forwarding headers from an untrusted peer are ignored (a client talking
    straight to the gateway can write `X-Forwarded-For: 127.0.0.1`); a proxy on
    the same host connects from loopback for everyone, so for a trusted peer
    the forwarded client must be loopback too.
    """
    from .trusted_proxy import client_ip, peer

    try:
        return all(h and ipaddress.ip_address(h).is_loopback for h in (peer(request), client_ip(request)))
    except ValueError:
        return False  # unknown source = remote; fail closed


def default_password_blocks(request: Request, user: str) -> bool:
    """True when this login must be refused for still using the shipped password.

    Per account (unlike the Elastic build, which looked at the env var): once
    the seeded admin changes its password through the UI the block lifts.
    Loopback stays open so the operator at the machine can do that first login.
    """
    from . import user_db

    if user_db.password_hash_of(user.strip()) != DEFAULT_PASSWORD_HASH:
        return False
    if _truthy("RST_ALLOW_DEFAULT_PASSWORD"):
        return False
    return not is_local_request(request)


def verify_credentials(user: str, password: str) -> bool:
    """Check both halves, always paying the full hash cost (no user enumeration by timing)."""
    from . import user_db

    rec = user_db.get(user.strip())
    stored = str(rec["password_hash"]) if rec else DEFAULT_PASSWORD_HASH
    pw_ok = verify_password(password, stored)
    return bool(rec) and not rec.get("disabled") and pw_ok


def login_enabled() -> bool:
    """Password login is opt-in (see module doc) and never on alongside SSO."""
    from .auth import sso_enabled  # lazy: auth imports this module

    if sso_enabled():
        return False
    # SSO asked for but not in effect (lapsed licence, build without it): people
    # must sign in here. Otherwise everyone who passes the proxy carries the
    # shared secret, and that alone would make them admin.
    return _truthy("RST_LOGIN_ENABLED") or _truthy("RST_SSO_ENABLED") or bool(
        os.environ.get("RST_ADMIN_PASSWORD_HASH", "").strip()
    )


def ttl_seconds() -> float:
    raw = os.environ.get("RST_SESSION_TTL_HOURS", "").strip()
    try:
        hours = float(raw) if raw else DEFAULT_TTL_HOURS
    except ValueError:
        logger.warning("session_ttl_invalid — RST_SESSION_TTL_HOURS=%r, using %sh",
                       raw, DEFAULT_TTL_HOURS)
        hours = DEFAULT_TTL_HOURS
    if hours <= 0:
        hours = DEFAULT_TTL_HOURS
    return hours * 3600.0


# ───────────────────────────── session token ─────────────────────────────


def account_password_hash(user: str) -> str:
    from . import user_db

    return user_db.password_hash_of(user) or password_hash()


def issue_token(user: str | None = None, now: float | None = None) -> str:
    """Issue a session. The role is NOT trusted from the session — it is read
    live from user_db on every request, so a demotion takes effect at once."""
    from . import user_db

    t = now if now is not None else time.time()
    name = user if user is not None else username()
    exp = int(t + ttl_seconds())
    roles = [user_db.role_of(name) or user_db.DEFAULT_ROLE]
    sid = session_store.create(
        name, roles, float(exp),
        session_store.password_fingerprint(account_password_hash(name)), now=t,
    )
    payload = f"{_TOKEN_VERSION}.{sid}.{exp}"
    sig = hmac.new(session_store.signing_key(), payload.encode(), hashlib.sha256).digest()
    return f"{payload}.{_b64e(sig)}"


def token_identity(token: str, now: float | None = None) -> dict[str, object] | None:
    """Signature, then expiry, then the server-side record, then the live account."""
    try:
        version, sid, exp_s, sig_b64 = token.split(".")
        if version != _TOKEN_VERSION:
            return None
        payload = f"{version}.{sid}.{exp_s}"
        expected = hmac.new(
            session_store.signing_key(), payload.encode(), hashlib.sha256,
        ).digest()
        if not hmac.compare_digest(_b64d(sig_b64), expected):
            return None
        t = now if now is not None else time.time()
        if t >= int(exp_s):
            return None
    except Exception:  # noqa: BLE001 — anything unparseable is not a session
        return None
    rec = session_store.lookup(sid, now=now)
    if not rec:
        return None
    name = str(rec.get("username") or "")
    # Password changed since issue → session dead.
    if rec.get("pw_fp") != session_store.password_fingerprint(account_password_hash(name)):
        return None
    from . import user_db

    role = user_db.role_of(name)
    if role is None:  # deleted or disabled
        return None
    return {"username": name, "roles": [role], "source": "password", "sid": sid}


def session_identity(request: Request) -> dict[str, object] | None:
    """Identity of this request's session cookie (sid stripped), or None."""
    if not login_enabled():
        return None
    ident = token_identity(request.cookies.get(COOKIE_NAME, ""))
    if ident is not None:
        ident.pop("sid", None)
    return ident


def session_valid(request: Request) -> bool:
    return session_identity(request) is not None


def revoke_session(request: Request) -> None:
    ident = token_identity(request.cookies.get(COOKIE_NAME, ""))
    if ident and ident.get("sid"):
        session_store.revoke(str(ident["sid"]))


def request_is_https(request: Request) -> bool:
    """True when the BROWSER used HTTPS. Caddy terminates TLS and forwards plain
    HTTP, so honour the leftmost X-Forwarded-Proto. Forging it only hurts the
    forger (the browser drops a Secure cookie on plain HTTP)."""
    fwd = request.headers.get("x-forwarded-proto", "")
    if fwd:
        return fwd.split(",")[0].strip().lower() == "https"
    return request.url.scheme == "https"


def set_session_cookie(response: Response, request: Request, user: str | None = None) -> None:
    response.set_cookie(
        COOKIE_NAME,
        issue_token(user),
        max_age=int(ttl_seconds()),
        httponly=True,
        samesite="lax",
        secure=request_is_https(request),
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/")


# ───────────────────────────── login throttle ─────────────────────────────


def _account_key(user: str) -> str:
    return f"user:{user.strip().casefold()}"


def _spent(key: str, now: float | None = None) -> bool:
    t = now if now is not None else time.time()
    recent = [ts for ts in _failures.get(key, []) if t - ts < _FAILURE_WINDOW_S]
    _failures[key] = recent
    return len(recent) >= _MAX_FAILURES


def throttled(ip: str, user: str = "", now: float | None = None) -> bool:
    """Either budget (per IP, per account) spent → refuse.

    ponytail: in-process budgets; a restart clears them and >1 worker would
    each hold their own. Move to SQLite when the gateway runs multiple workers.
    """
    if _spent(ip, now):
        return True
    return bool(user.strip()) and _spent(_account_key(user), now)


def _prune(now: float) -> None:
    if len(_failures) <= _MAX_TRACKED_KEYS:
        return
    stale = [k for k, ts in _failures.items() if all(now - t >= _FAILURE_WINDOW_S for t in ts)]
    for k in stale:
        del _failures[k]


def record_failure(ip: str, user: str = "", now: float | None = None) -> None:
    t = now if now is not None else time.time()
    _prune(t)
    _failures.setdefault(ip, []).append(t)
    if user.strip():
        _failures.setdefault(_account_key(user), []).append(t)


def clear_failures(ip: str, user: str = "") -> None:
    """After a success: forget the account's failures, and only this attempt for the
    address. Clearing the address would let one valid account reset the budget
    between guesses at others."""
    if _failures.get(ip):
        _failures[ip].pop()
    if user.strip():
        _failures.pop(_account_key(user), None)


def _reset_throttle_for_tests() -> None:
    _failures.clear()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: python -m backend.session_auth '<password>'", file=sys.stderr)
        raise SystemExit(2)
    print(hash_password(sys.argv[1]))
    print("写进 .env 时把每个 $ 双写成 $$(docker compose 会把 $x 当变量展开)。", file=sys.stderr)
