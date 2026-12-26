# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""飞书扫码登录 / 绑定 / 设置 / 私信渠道。飞书 Open API 全部打桩。"""

import asyncio
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import api_errors, auth, auth_routes, feishu_app, feishu_auth, session_auth, user_db
import license_helpers
from backend import ee_loader
from backend.csrf import OriginCheckMiddleware
from backend.notify import channels, feishu_dm
from backend.notify.errors import ChannelError

ADMIN_PW = "admin-pass-1"
IDENT = {"open_id": "ou_abc123456", "union_id": "on_1", "name": "张三", "en_name": "",
         "avatar_url": "https://x/a.png", "email": "", "enterprise_email": "zhangsan@corp.cn",
         "tenant_key": "t1"}


def _build_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(auth.SharedSecretMiddleware)
    app.add_middleware(OriginCheckMiddleware)
    app.include_router(auth_routes.router)
    app.include_router(feishu_app.router)
    app.include_router(feishu_auth.router)
    api_errors.install(app)
    return app


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    for k in ("RST_GATEWAY_SHARED_SECRET", "RST_ADMIN_TOKEN", "RST_SSO_ENABLED", "RST_LOGIN_ENABLED",
              "RST_ADMIN_USERNAME", "RST_FEISHU_APP_ID", "RST_FEISHU_APP_SECRET"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("RST_USER_DB", str(tmp_path / "users.db"))
    monkeypatch.setenv("RST_SETTINGS_FILE", str(tmp_path / "settings.yml"))
    monkeypatch.setenv("RST_SECRET_KEY_FILE", str(tmp_path / ".key"))
    monkeypatch.setenv("RST_TRUSTED_PROXIES", "testclient,127.0.0.0/8")
    monkeypatch.setenv("RST_AUDIT_ENABLED", "false")
    monkeypatch.setattr(session_auth, "PBKDF2_ITERATIONS", 1000)
    monkeypatch.setenv("RST_ADMIN_PASSWORD_HASH", session_auth.hash_password(ADMIN_PW))
    session_auth._reset_throttle_for_tests()
    license_helpers.enterprise(monkeypatch)
    feishu_app.reset_cache()

    async def fake_exchange(code, redirect_uri):
        assert redirect_uri.endswith("/api/auth/feishu/callback")
        return dict(IDENT)

    monkeypatch.setattr(feishu_app, "exchange_code", fake_exchange)


@pytest.fixture
def client():
    return TestClient(_build_app())


def _admin(c):
    assert c.post("/api/auth/login", json={"username": "admin", "password": ADMIN_PW}).status_code == 200


def _configure(c, **over):
    _admin(c)
    body = {"app_id": "cli_x", "app_secret": "sec", "domain": "feishu", "login_enabled": True,
            "auto_provision": True, "default_role": "viewer", "tenant_key": "", "public_url": "", **over}
    r = c.post("/api/settings/feishu", json=body)
    assert r.status_code == 200, r.text
    c.post("/api/auth/logout")
    c.cookies.clear()
    return r.json()


def _scan(c, mode="login"):
    r = c.post(f"/api/auth/feishu/start?mode={mode}")
    assert r.status_code == 200, r.text
    state = r.json()["state"]
    q = parse_qs(urlparse(r.json()["authorize_url"]).query)
    assert q["client_id"] == ["cli_x"] and q["state"] == [state]
    return c.get(f"/api/auth/feishu/callback?code=c0de&state={state}", follow_redirects=False)


def _linked_user():
    user_db.create_user("zhangsan@corp.cn", session_auth.hash_password("whatever-1"), "viewer")
    user_db.link_feishu("zhangsan@corp.cn", dict(IDENT))


def test_state_sign_and_expiry():
    s = feishu_auth.make_state("login", "n1", now=1000)
    assert feishu_auth.read_state(s, now=1001)["n"] == "n1"
    assert feishu_auth.read_state(s, now=1000 + 601) is None
    body, sig = s.split(".")
    assert feishu_auth.read_state(f"{body}.{sig[:-2]}AA", now=1001) is None


def test_settings_masks_secret_and_keeps_it(client):
    snap = _configure(client)
    assert snap["configured"] and snap["app_secret_set"] and "app_secret" not in snap
    assert snap["callback_url"].endswith("/api/auth/feishu/callback")
    _admin(client)
    # 不重填密钥 = 沿用；换 app_id 不重填 = 拒绝
    assert client.post("/api/settings/feishu", json={"app_id": "cli_x", "app_secret": None}).json()["app_secret_set"]
    assert client.post("/api/settings/feishu", json={"app_id": "cli_other"}).status_code == 400
    assert "sec" not in open(feishu_app.gw_settings._yaml_path(), encoding="utf-8").read().split("app_secret:")[1].split("\n")[0]


def test_start_refused_when_not_configured(client):
    assert client.post("/api/auth/feishu/start").status_code == 404


def test_bind_then_unbind(client):
    _configure(client)
    _admin(client)
    assert client.post("/api/auth/feishu/start?mode=bind").status_code == 200
    r = _scan(client, "bind")
    assert r.headers["location"] == "/v2/profile?feishu=bound"
    assert user_db.feishu_of("admin")["open_id"] == IDENT["open_id"]
    users = client.get("/api/users").json()["users"]
    assert next(u for u in users if u["username"] == "admin")["feishu"]["name"] == "张三"
    assert client.post("/api/auth/feishu/unbind").json() == {"ok": True}
    assert user_db.feishu_of("admin") is None


def test_without_ee_binding_works_and_sign_in_does_not(client, monkeypatch):
    """QR sign-in is Enterprise; an account already bound can't be entered by a scan."""
    _configure(client)
    _linked_user()
    monkeypatch.setattr(ee_loader, "EE_INSTALLED", False)
    assert client.get("/api/me").json()["feishu"]["login"] is False
    assert client.post("/api/auth/feishu/start?mode=login").status_code == 404
    client.cookies.set("rst_zabbix_fs_state", "n1")
    state = feishu_auth.make_state("login", "n1")
    r = client.get(f"/api/auth/feishu/callback?code=c&state={state}", follow_redirects=False)
    assert "not_enabled" in r.headers["location"]
    assert not client.get("/api/me").json()["authenticated"]
    client.cookies.clear()
    _admin(client)
    user_db.unlink_feishu("zhangsan@corp.cn")
    assert _scan(client, "bind").headers["location"] == "/v2/profile?feishu=bound"


def test_bind_requires_session(client):
    _configure(client)
    assert client.post("/api/auth/feishu/start?mode=bind").status_code == 401


def test_feishu_identity_binds_only_one_account(client):
    _configure(client)
    _linked_user()
    _admin(client)
    assert _scan(client, "bind").headers["location"] == "/v2/profile?feishu_error=already_bound"


def test_delete_user_drops_link(client):
    _configure(client)
    _linked_user()
    user_db.delete_user("zhangsan@corp.cn")
    assert user_db.user_by_open_id(IDENT["open_id"]) is None


# ───────────────────────────── 私信渠道 ─────────────────────────────

def test_dm_channel_sends_to_bound_accounts(client, monkeypatch):
    _configure(client)
    _linked_user()
    sent = []

    async def fake_send(open_id, card):
        sent.append((open_id, card["header"]["title"]["content"]))

    monkeypatch.setattr(feishu_app, "send_card_to_user", fake_send)
    assert not channels.uses_webhook("feishu_dm")
    assert feishu_dm.validate_usernames("zhangsan@corp.cn, admin") == ["zhangsan@corp.cn", "admin"]
    from backend.notify import payload as payload_mod

    body = channels.render("feishu_dm", payload_mod.from_alert({"severity": "high", "rule_name": "CPU"}))
    asyncio.run(channels.send("feishu_dm", {"recipients": ["zhangsan@corp.cn", "admin"]}, body))
    assert [s[0] for s in sent] == [IDENT["open_id"]]  # admin 没绑定，跳过
    with pytest.raises(ChannelError) as e:
        asyncio.run(channels.send("feishu_dm", {"recipients": ["admin"]}, body))
    assert e.value.retryable is False


def test_dm_rejects_unknown_account(client):
    with pytest.raises(api_errors.ApiError):
        feishu_dm.validate_usernames(["ghost"])


