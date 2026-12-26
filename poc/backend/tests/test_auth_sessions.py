# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Multi-user auth: login / session / CSRF / roles / users CRUD / legacy modes."""

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from backend import api_errors, auth, auth_routes, session_auth, session_store, user_db
import license_helpers
from backend import ee_loader, license_state as ls
from backend.csrf import OriginCheckMiddleware
from backend.permissions import require

ADMIN_PW = "admin-pass-1"


def _build_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(auth.SharedSecretMiddleware)
    app.add_middleware(OriginCheckMiddleware)
    app.include_router(auth_routes.router)
    api_errors.install(app)

    @app.get("/api/thing", dependencies=[require("view")])
    async def read_thing():
        return {"ok": True}

    @app.post("/api/settings", dependencies=[require("config.manage")])
    async def write_settings():
        return {"ok": True}

    @app.post("/api/trigger/create", dependencies=[require("trigger.create")])
    async def write_thing():
        return {"ok": True}

    @app.post("/api/generate", dependencies=[require("ai.use")])
    async def ask():
        return {"ok": True}

    @app.put("/api/state/pref/ui", dependencies=[require("view")])
    async def pref():
        return {"ok": True}

    @app.put("/api/state/triage_status/x", dependencies=[require("library.write")])
    async def team_state():
        return {"ok": True}

    @app.get("/api/audit/events", dependencies=[require("audit.view")])
    async def audit_events():
        return {"ok": True}

    return app


_AUTH_ENV = (
    "RST_GATEWAY_SHARED_SECRET", "RST_ADMIN_TOKEN", "RST_SSO_ENABLED", "RST_SSO_ENFORCE",
    "RST_LOGIN_ENABLED", "RST_ADMIN_PASSWORD_HASH", "RST_ADMIN_USERNAME",
    "RST_ALLOW_DEFAULT_PASSWORD", "RST_TRUSTED_USER_HEADER", "RST_CORS_ORIGINS",
    "RST_RBAC_ADMIN_GROUPS", "RST_RBAC_ANALYST_GROUPS", "RST_RBAC_VIEWER_GROUPS",
    "RST_RBAC_AUDITOR_GROUPS", "RST_ROLE_OVERRIDES", "RST_SEPARATION_OF_DUTIES",
)


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    for k in _AUTH_ENV:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("RST_USER_DB", str(tmp_path / "users.db"))
    # TestClient's peer is "testclient": treat it as the proxy hop, like Caddy.
    monkeypatch.setenv("RST_TRUSTED_PROXIES", "testclient,127.0.0.0/8")
    monkeypatch.setenv("RST_AUDIT_ENABLED", "false")
    monkeypatch.setattr(session_auth, "PBKDF2_ITERATIONS", 1000)
    session_auth._reset_throttle_for_tests()
    # Enterprise license unless a test says otherwise.
    license_helpers.enterprise(monkeypatch)


@pytest.fixture
def login_env(monkeypatch):
    monkeypatch.setenv("RST_ADMIN_PASSWORD_HASH", session_auth.hash_password(ADMIN_PW))


@pytest.fixture
def client():
    return TestClient(_build_app())


def _req(peer, headers=None):
    return Request({"type": "http", "method": "POST", "path": "/", "client": (peer, 1),
                    "headers": [(k.encode(), v.encode()) for k, v in (headers or {}).items()]})


def _login(c, user="admin", pw=ADMIN_PW):
    return c.post("/api/auth/login", json={"username": user, "password": pw})


# ───────────────────────────── hashing ─────────────────────────────


def test_pbkdf2_roundtrip_and_malformed():
    h = session_auth.hash_password("s3cret!!")
    assert h.startswith("pbkdf2_sha256$1000$")
    assert session_auth.verify_password("s3cret!!", h)
    assert not session_auth.verify_password("wrong", h)
    assert not session_auth.verify_password("x", "garbage")


def test_shipped_default_hash_matches_documented_password():
    assert session_auth.verify_password(session_auth.DEFAULT_PASSWORD,
                                        session_auth.DEFAULT_PASSWORD_HASH)


# ───────────────────────────── legacy modes ─────────────────────────────


def test_legacy_demo_mode_unchanged(client):
    assert client.get("/api/thing").status_code == 200
    assert client.post("/api/settings").status_code == 200  # demo: admin
    me = client.get("/api/me").json()
    assert me["login_enabled"] is False and me["is_admin"] is True and me["role"] == "admin"
    assert client.post("/api/auth/login", json={"username": "a", "password": "b"}).status_code == 404


def test_legacy_shared_secret_and_admin_token(client, monkeypatch):
    monkeypatch.setenv("RST_GATEWAY_SHARED_SECRET", "sek")
    assert client.get("/api/thing").status_code == 401
    h = {"X-RST-Gateway-Token": "sek"}
    assert client.get("/api/thing", headers=h).status_code == 200
    assert client.post("/api/settings", headers=h).status_code == 200  # Caddy = admin
    monkeypatch.delenv("RST_GATEWAY_SHARED_SECRET")
    monkeypatch.setenv("RST_ADMIN_TOKEN", "tok")
    assert client.post("/api/settings").status_code == 403
    assert client.post("/api/settings", headers={"X-RST-Admin-Token": "tok"}).status_code == 200


def test_env_hash_replaces_seeded_default(monkeypatch, tmp_path):
    """Seeded with the shipped default, hash set later: the env hash applies."""
    monkeypatch.setenv("RST_LOGIN_ENABLED", "1")
    assert user_db.password_hash_of("admin") == session_auth.DEFAULT_PASSWORD_HASH
    monkeypatch.setenv("RST_ADMIN_PASSWORD_HASH", session_auth.hash_password(ADMIN_PW))
    monkeypatch.setattr(user_db, "_inited_for", None)  # simulate restart
    assert session_auth.verify_credentials("admin", ADMIN_PW)


# ───────────────────────────── login / session ─────────────────────────────


def test_login_gate_and_session(client, login_env):
    assert client.get("/api/thing").status_code == 401
    assert client.get("/api/me").json()["login_enabled"] is True
    assert _login(client, pw="nope").status_code == 401
    r = _login(client)
    assert r.status_code == 200
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "samesite=lax" in cookie.lower() and "Secure" not in cookie
    assert client.get("/api/thing").status_code == 200
    me = client.get("/api/me").json()
    assert me["user"] == {"username": "admin", "roles": ["admin"], "source": "password"}
    assert me["role"] == "admin" and me["is_admin"] and me["multi_user"]
    assert client.post("/api/settings").status_code == 200
    # Logout withdraws the session server-side: replaying the old cookie fails.
    token = client.cookies.get(session_auth.COOKIE_NAME)
    assert client.post("/api/auth/logout").status_code == 200
    client.cookies.set(session_auth.COOKIE_NAME, token)
    assert client.get("/api/thing").status_code == 401


def test_admin_token_bypasses_login_gate(client, login_env, monkeypatch):
    monkeypatch.setenv("RST_ADMIN_TOKEN", "tok")
    assert client.post("/api/settings", headers={"X-RST-Admin-Token": "tok"}).status_code == 200


def test_shared_secret_does_not_replace_login(client, login_env, monkeypatch):
    monkeypatch.setenv("RST_GATEWAY_SHARED_SECRET", "sek")
    h = {"X-RST-Gateway-Token": "sek"}
    assert client.get("/api/thing", headers=h).status_code == 401
    assert client.post("/api/auth/login", headers=h,
                       json={"username": "admin", "password": ADMIN_PW}).status_code == 200
    assert client.get("/api/thing", headers=h).status_code == 200


def test_secure_cookie_behind_https_proxy(client, login_env):
    r = client.post("/api/auth/login", headers={"X-Forwarded-Proto": "https"},
                    json={"username": "admin", "password": ADMIN_PW})
    assert "Secure" in r.headers["set-cookie"]


def test_tampered_and_expired_tokens_rejected(login_env):
    user_db.get("admin")  # seed
    tok = session_auth.issue_token("admin")
    assert session_auth.token_identity(tok)["username"] == "admin"
    assert session_auth.token_identity(tok[:-2] + "AA") is None
    assert session_auth.token_identity(tok, now=10**11) is None


def test_login_throttle(client, login_env):
    for _ in range(10):
        assert _login(client, pw="bad").status_code == 401
    assert _login(client).status_code == 429


def test_default_password_blocks_remote(client, monkeypatch):
    monkeypatch.setenv("RST_LOGIN_ENABLED", "1")
    r = _login(client, pw=session_auth.DEFAULT_PASSWORD)  # testclient = not loopback
    assert r.status_code == 403
    assert session_auth.default_password_blocks(_req("127.0.0.1"), "admin") is False
    # A spoofed XFF from a remote peer, or any proxy hop, is not "local".
    assert session_auth.default_password_blocks(
        _req("203.0.113.9", {"x-forwarded-for": "127.0.0.1"}), "admin") is True
    assert session_auth.default_password_blocks(
        _req("127.0.0.1", {"x-forwarded-for": "203.0.113.9"}), "admin") is True
    monkeypatch.setenv("RST_ALLOW_DEFAULT_PASSWORD", "1")
    assert _login(client, pw=session_auth.DEFAULT_PASSWORD).status_code == 200


def test_change_password_revokes_other_sessions(client, login_env):
    other = TestClient(client.app)
    assert _login(client).status_code == 200
    assert _login(other).status_code == 200
    assert client.post("/api/auth/password",
                       json={"current_password": "wrong", "new_password": "newpass-123"}).status_code == 401
    assert client.post("/api/auth/password",
                       json={"current_password": ADMIN_PW, "new_password": "short"}).status_code == 400
    r = client.post("/api/auth/password",
                    json={"current_password": ADMIN_PW, "new_password": "newpass-123"})
    assert r.status_code == 200
    assert client.get("/api/thing").status_code == 200  # re-issued
    assert other.get("/api/thing").status_code == 401   # signed out
    assert _login(other, pw="newpass-123").status_code == 200


@pytest.mark.parametrize("login_flag", ["true", None])
def test_sso_settings_without_the_module_leave_only_password_login(login_env, monkeypatch, login_flag):
    """Open source build on an SSO deployment: no identity header counts, and passing
    the proxy (shared secret) is not a sign-in, let alone an admin one."""
    monkeypatch.setattr(ee_loader, "EE_INSTALLED", False)
    monkeypatch.setenv("RST_GATEWAY_SHARED_SECRET", "sek")
    monkeypatch.setenv("RST_SSO_ENABLED", "true")
    monkeypatch.setenv("RST_SSO_ENFORCE", "true")
    monkeypatch.setenv("RST_TRUSTED_USER_HEADER", "X-Remote-User")
    monkeypatch.setenv("RST_RBAC_ADMIN_GROUPS", "ops-admins")
    if login_flag:
        monkeypatch.setenv("RST_LOGIN_ENABLED", login_flag)
    else:
        monkeypatch.delenv("RST_ADMIN_PASSWORD_HASH")
    h = {"X-RST-Gateway-Token": "sek", "X-Forwarded-Email": "a@x",
         "X-Forwarded-Groups": "ops-admins", "X-Remote-User": "admin"}
    c = TestClient(_build_app(), headers=h)
    me = c.get("/api/me").json()
    assert me["user"] is None and me["sso_enabled"] is False and me["login_enabled"] is True
    assert me["permissions"] == []
    assert c.get("/api/thing").status_code == 401
    assert c.post("/api/settings").status_code == 401
    if login_flag:
        assert _login(c).status_code == 200
        assert c.post("/api/settings").status_code == 200


def test_sso_fallback_refuses_shipped_password_remotely(client, monkeypatch):
    monkeypatch.setenv("RST_SSO_ENABLED", "true")
    monkeypatch.setenv("RST_LOGIN_ENABLED", "true")
    license_helpers.set_license(monkeypatch, "valid", {"features": ["alert_triage"]})
    assert session_auth.login_enabled() is True
    assert _login(client, pw=session_auth.DEFAULT_PASSWORD).status_code == 403


# ───────────────────────────── CSRF ─────────────────────────────


def test_origin_check(client):
    assert client.post("/api/generate").status_code == 200                      # no Origin
    assert client.post("/api/generate", headers={"Origin": "http://testserver"}).status_code == 200
    assert client.post("/api/generate", headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.post("/api/generate", headers={"Origin": "null"}).status_code == 403
    assert client.get("/api/thing", headers={"Origin": "https://evil.example"}).status_code == 200


def test_origin_allowlist(client, monkeypatch):
    monkeypatch.setenv("RST_CORS_ORIGINS", "https://ui.corp.local")
    assert client.post("/api/generate", headers={"Origin": "https://ui.corp.local"}).status_code == 200


# ───────────────────────────── users / roles ─────────────────────────────


def test_users_crud_and_viewer_gate(client, login_env):
    assert _login(client).status_code == 200
    r = client.post("/api/users", json={"username": "vic", "password": "viewer-pw-1", "role": "viewer"})
    assert r.status_code == 200, r.text
    assert {u["username"] for u in r.json()["users"]} == {"admin", "vic"}
    assert all("password_hash" not in u for u in r.json()["users"])
    assert client.post("/api/users", json={"username": "vic", "password": "viewer-pw-1",
                                           "role": "viewer"}).status_code == 409
    assert client.post("/api/users", json={"username": "x", "password": "longenough",
                                           "role": "root"}).status_code == 400
    assert client.post("/api/users", json={"username": "x", "password": "short",
                                           "role": "viewer"}).status_code == 400

    v = TestClient(client.app)
    assert _login(v, "vic", "viewer-pw-1").status_code == 200
    assert v.get("/api/thing").status_code == 200
    assert v.post("/api/generate").status_code == 200           # read-shaped POST
    assert v.put("/api/state/pref/ui").status_code == 200        # personal state
    assert v.put("/api/state/triage_status/x").status_code == 403  # team state
    assert v.post("/api/trigger/create").status_code == 403
    assert v.get("/api/users").status_code == 403
    assert v.post("/api/auth/password", json={"current_password": "viewer-pw-1",
                                              "new_password": "viewer-pw-2"}).status_code == 200

    # Promote to analyst: takes effect on the viewer's next request, no re-login.
    assert client.patch("/api/users/vic", json={"role": "analyst"}).status_code == 200
    assert v.post("/api/trigger/create").status_code == 200
    assert v.post("/api/settings").status_code == 403  # analyst is not admin

    # Disable → sessions gone.
    assert client.patch("/api/users/vic", json={"disabled": True}).status_code == 200
    assert v.get("/api/thing").status_code == 401

    assert client.delete("/api/users/vic").status_code == 200
    assert client.delete("/api/users/vic").status_code == 404
    assert client.patch("/api/users/ghost", json={"role": "viewer"}).status_code == 404


def test_last_admin_and_self_protection(client, login_env):
    assert _login(client).status_code == 200
    assert client.delete("/api/users/admin").status_code == 400          # self
    assert client.patch("/api/users/admin", json={"disabled": True}).status_code == 400
    with pytest.raises(user_db.UserDbError):
        user_db.update_user("admin", role="viewer")
    with pytest.raises(user_db.UserDbError):
        user_db.delete_user("admin")
    user_db.create_user("a2", session_auth.hash_password("x" * 8), "admin")
    user_db.update_user("admin", role="analyst")  # another admin exists now
    assert user_db.role_of("admin") == "analyst"


def test_accounts_are_not_capped_by_the_license(client, login_env, monkeypatch):
    """Every edition has unlimited users; `max_users` on a license is ignored."""
    assert _login(client).status_code == 200
    for status, payload in ((ls.STATUS_UNACTIVATED, None),
                            (ls.STATUS_VALID, {"features": ["reports"], "max_users": 1}),
                            ("expired", {"features": ["*"], "max_users": 1})):
        license_helpers.set_license(monkeypatch, status, payload)
        name = f"u-{status}"
        r = client.post("/api/users", json={"username": name, "password": "bbbbbbbb", "role": "analyst"})
        assert r.status_code == 200 and "seats" not in r.json()
        other = TestClient(client.app)
        assert _login(other, name, "bbbbbbbb").status_code == 200
        assert other.get("/api/thing").status_code == 200
        for disabled in (True, False):
            assert client.patch(f"/api/users/{name}", json={"disabled": disabled}).status_code == 200


def test_session_store_revoke_all(login_env):
    user_db.get("admin")
    t1 = session_auth.issue_token("admin")
    session_auth.issue_token("admin")
    assert session_store.revoke_all("admin") == 2
    assert session_auth.token_identity(t1) is None


def test_main_app_wiring():
    from backend import main

    paths = main.app.openapi()["paths"]
    for p in ("/api/me", "/api/auth/login", "/api/auth/logout", "/api/auth/password",
              "/api/users", "/api/users/{username}"):
        assert p in paths
    me = TestClient(main.app).get("/api/me").json()
    assert {"login_enabled", "role", "multi_user", "app_version"} <= set(me)
