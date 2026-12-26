# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Zabbix version layer (6.0 → 7.4) and the connection settings endpoints."""
from __future__ import annotations

import json

import httpx
import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import api_errors
from backend import zabbix_client as zc
from backend import zabbix_settings as zs
from backend.api_errors import ApiError
from backend.report_agg import sla_periods

_REAL_CLIENT = zc.ZabbixClient


def _client(version: str, handlers: dict | None = None, url="http://zbx/api_jsonrpc.php", **kw):
    """ZabbixClient over a mock transport; records every request."""
    seen: list[dict] = []

    def handle(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        seen.append({"body": body, "auth_header": req.headers.get("authorization")})
        m = body["method"]
        if m == "apiinfo.version":
            return httpx.Response(200, json={"jsonrpc": "2.0", "result": version, "id": body["id"]})
        if m == "user.login":
            return httpx.Response(200, json={"jsonrpc": "2.0", "result": "sess", "id": body["id"]})
        res = (handlers or {}).get(m, [])
        res = res(body["params"]) if callable(res) else res
        return httpx.Response(200, json={"jsonrpc": "2.0", "result": res, "id": body["id"]})

    cli = _REAL_CLIENT(url, **kw)
    cli._client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    return cli, seen


def test_parse_version_and_capabilities():
    assert zc.parse_version("7.0.5") == (7, 0, 5)
    assert zc.parse_version("6.0.0rc1") == (6, 0, 0)
    assert zc.parse_version(None) == (0, 0, 0)
    c60, c70, c72 = (zc.capabilities(zc.parse_version(v)) for v in ("6.0.30", "7.0.1", "7.2.0"))
    assert c60["auth_body"] and not c60["auth_header"] and not c60["select_host_groups"]
    assert c60["proxy_name_field"] == "host" and c70["proxy_name_field"] == "name"
    assert c70["proxy_groups"] and not c60["proxy_groups"]
    assert c72["auth_header"] and not c72["auth_body"]


@pytest.mark.parametrize("version,body_auth,header", [
    ("6.0.30", True, None), ("6.4.10", False, "Bearer tok"),
    ("7.0.5", False, "Bearer tok"), ("7.2.1", False, "Bearer tok"), ("7.4.0", False, "Bearer tok"),
])
async def test_auth_placement_per_version(version, body_auth, header):
    cli, seen = _client(version, {"host.get": []}, token="tok")
    await cli.call("host.get", {"output": ["hostid"]})
    call = [s for s in seen if s["body"]["method"] == "host.get"][0]
    assert ("auth" in call["body"]) is body_auth
    assert call["auth_header"] == header
    assert [s["body"]["method"] for s in seen].count("apiinfo.version") == 1  # cached


async def test_password_login_uses_username():
    cli, seen = _client("6.0.1", {"host.get": []}, user="Admin", password="pw")
    await cli.call("host.get", {})
    login = [s for s in seen if s["body"]["method"] == "user.login"][0]
    assert login["body"]["params"] == {"username": "Admin", "password": "pw"} and "auth" not in login["body"]
    assert [s for s in seen if s["body"]["method"] == "host.get"][0]["body"]["auth"] == "sess"


async def test_refuses_zabbix_5():
    cli, seen = _client("5.4.12", token="tok")
    with pytest.raises(ApiError) as e:
        await cli.call("host.get", {})
    assert e.value.code == "zabbix_version_unsupported" and "5.4.12" in e.value.detail
    assert all(s["body"]["method"] == "apiinfo.version" for s in seen)


async def test_60_translates_groups_and_proxy_fields():
    def host_get(p):
        assert "selectGroups" in p and "selectHostGroups" not in p
        assert p["output"] == ["hostid", "proxy_hostid"]
        return [{"hostid": "1", "proxy_hostid": "9", "groups": [{"name": "Core"}]}]

    def proxy_get(p):
        return [{"proxyid": "9", "host": "px1", "status": "5", "lastaccess": "1"}]

    cli, _ = _client("6.0.30", {"host.get": host_get, "proxy.get": proxy_get}, token="t")
    h = (await cli.call("host.get", {"output": ["hostid", "proxyid"], "selectHostGroups": ["name"]}))[0]
    assert h["proxyid"] == "9" and zc.host_groups_of(h) == ["Core"] and h["hostgroups"] == [{"name": "Core"}]
    p = (await cli.call("proxy.get", {"output": "extend"}))[0]
    assert p["name"] == "px1" and p["operating_mode"] == "0" and p["compatibility"] == ""


async def test_70_params_pass_through():
    captured = {}

    def host_get(p):
        captured.update(p)
        return []

    cli, _ = _client("7.0.5", {"host.get": host_get}, token="t")
    await cli.call("host.get", {"output": ["hostid", "proxyid"], "selectHostGroups": ["name"]})
    assert captured == {"output": ["hostid", "proxyid"], "selectHostGroups": ["name"]}
    assert cli.info()["supported"] and cli.info()["major"] == "7.0"


def test_sla_periods():
    day = 86400
    assert sla_periods("0", 0, 30 * day) == 31          # daily over 30 days (was capped at 20)
    assert sla_periods("0", 0, 365 * day) == 100        # API cap
    assert sla_periods("2", 0, 30 * day) == 2           # monthly
    assert sla_periods(None, 0, 1) == 2


# ───────────────────────── connection settings ─────────────────────────

def test_normalize_url():
    assert zs.normalize_url("https://zbx.example/") == "https://zbx.example/api_jsonrpc.php"
    assert zs.normalize_url("http://10.0.0.5/zabbix/api_jsonrpc.php") == "http://10.0.0.5/zabbix/api_jsonrpc.php"
    for bad in ("file:///etc/passwd", "gopher://x", "http://user:pw@zbx/", "http://zbx/?a=1", "zbx", ""):
        with pytest.raises(ApiError) as e:
            zs.normalize_url(bad)
        assert e.value.code == "zabbix_url_invalid"


@pytest.fixture
def settings_env(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_SETTINGS_FILE", str(tmp_path / "settings.yml"))
    monkeypatch.setenv("RST_SECRET_KEY_FILE", str(tmp_path / "key"))
    monkeypatch.delenv("RST_SECRET_KEY", raising=False)
    zs.secret_box.reset_cache()
    for k in ("ZABBIX_URL", "ZABBIX_TOKEN", "ZABBIX_USER", "ZABBIX_PASSWORD",
              "RST_GATEWAY_SHARED_SECRET", "RST_ADMIN_TOKEN", "RST_SSO_ENABLED", "RST_LOGIN_ENABLED"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(zs.audit, "fire_and_forget", lambda *_a, **_k: None)
    monkeypatch.setattr(zs.audit, "write_event", lambda *_a, **_k: None)
    app = FastAPI()
    api_errors.install(app)
    app.include_router(zs.router)
    yield TestClient(app), tmp_path
    zs.secret_box.reset_cache()


def test_save_encrypts_secrets_and_overlay_restores(settings_env, monkeypatch):
    client, tmp = settings_env
    r = client.post("/api/settings/zabbix", json={"url": "https://zbx.example", "token": "s3cret-token"})
    assert r.status_code == 200 and r.json()["token_set"] and "s3cret" not in r.text
    on_disk = (tmp / "settings.yml").read_text(encoding="utf-8")
    assert "s3cret-token" not in on_disk
    assert yaml.safe_load(on_disk)["zabbix"]["url"] == "https://zbx.example/api_jsonrpc.php"
    monkeypatch.delenv("ZABBIX_TOKEN")
    zs.apply_overlay()
    import os
    assert os.environ["ZABBIX_TOKEN"] == "s3cret-token"


def test_new_url_requires_secret_reentry(settings_env, monkeypatch):
    client, _ = settings_env
    monkeypatch.setenv("ZABBIX_URL", "https://old.example/api_jsonrpc.php")
    monkeypatch.setenv("ZABBIX_TOKEN", "kept")
    r = client.post("/api/settings/zabbix/test", json={"url": "https://evil.example"})
    assert r.status_code == 400 and r.json()["code"] == "secret_reentry_required"


def test_test_endpoint_reports_version_and_classifies_errors(settings_env, monkeypatch):
    client, _ = settings_env

    async def fake_test(url, creds):
        return {"url": url, "creds": sorted(creds)}

    monkeypatch.setattr(zs, "test_connection", fake_test)
    monkeypatch.setenv("ZABBIX_URL", "https://zbx.example/api_jsonrpc.php")
    monkeypatch.setenv("ZABBIX_TOKEN", "kept")
    # same URL: saved secret is reused
    assert client.post("/api/settings/zabbix/test", json={"url": "https://zbx.example"}).json()["creds"] == ["token"]
    # no URL (the settings page's "test current config", body {}): the active connection
    r = client.post("/api/settings/zabbix/test", json={})
    assert r.status_code == 200 and r.json() == {"url": "https://zbx.example/api_jsonrpc.php", "creds": ["token"]}
    # saving still needs an explicit URL
    assert client.post("/api/settings/zabbix", json={}).status_code == 422


async def test_test_connection_ok_and_failures(monkeypatch):
    def factory(version, handlers=None):
        def make(url, **kw):
            return _client(version, handlers, url=url, **kw)[0]
        return make

    monkeypatch.setattr(zs.zc, "ZabbixClient", factory("7.0.5", {"hostgroup.get": []}))
    ok = await zs.test_connection("http://zbx/api_jsonrpc.php", {"token": "t"})
    assert ok["ok"] and ok["version"] == "7.0.5" and ok["auth_checked"] and "capabilities" in ok

    monkeypatch.setattr(zs.zc, "ZabbixClient", factory("5.0.1"))
    old = await zs.test_connection("http://zbx/api_jsonrpc.php", {})
    assert not old["ok"] and old["code"] == "zabbix_version_unsupported"

    def boom(url, **kw):
        cli = _REAL_CLIENT(url, **kw)
        cli._client = httpx.AsyncClient(transport=httpx.MockTransport(
            lambda req: httpx.Response(200, text="<html>internal page</html>")))
        return cli

    monkeypatch.setattr(zs.zc, "ZabbixClient", boom)
    html = await zs.test_connection("http://zbx/api_jsonrpc.php", {})
    assert html["code"] == "zabbix_not_api" and "internal page" not in json.dumps(html)


def test_test_requires_admin(settings_env, monkeypatch):
    client, _ = settings_env
    monkeypatch.setenv("RST_ADMIN_TOKEN", "ops")  # admin-token mode, header missing
    assert client.post("/api/settings/zabbix/test", json={"url": "https://zbx.example"}).status_code == 403


def test_overlay_cleared_secret_beats_dotenv(settings_env, monkeypatch):
    client, _ = settings_env
    client.post("/api/settings/zabbix", json={"url": "https://zbx.example", "user": "ops", "password": "pw", "token": ""})
    monkeypatch.setenv("ZABBIX_TOKEN", "from-dotenv")  # what .env would re-set on restart
    zs.apply_overlay()
    import os
    assert "ZABBIX_TOKEN" not in os.environ and os.environ["ZABBIX_PASSWORD"] == "pw"


def test_same_url_matches_unnormalized_env(settings_env, monkeypatch):
    client, _ = settings_env
    monkeypatch.setenv("ZABBIX_URL", "https://zbx.example/")  # .env without the api path
    monkeypatch.setenv("ZABBIX_TOKEN", "kept")
    monkeypatch.setattr(zs, "test_connection", lambda url, creds: _async({"creds": sorted(creds)}))
    assert client.post("/api/settings/zabbix/test", json={"url": "https://zbx.example"}).json()["creds"] == ["token"]


async def _async(v):
    return v


def test_readyz_pings_live_after_version_cached(monkeypatch):
    from backend import main
    alive = {"v": True}

    async def ping():
        return alive["v"]

    async def info():
        return {"major": "7.0"}

    monkeypatch.setattr(main, "zabbix_ping", ping)
    monkeypatch.setattr(main, "zabbix_server_info", info)
    c = TestClient(main.app)
    assert c.get("/readyz").json()["zabbix_major"] == "7.0"
    alive["v"] = False
    assert c.get("/readyz").status_code == 503


# ── fresh install: deploy.sh asks nothing, the Zabbix connection comes from the UI ──

def test_empty_zabbix_url_is_not_configured(monkeypatch):
    monkeypatch.setenv("ZABBIX_URL", "")
    assert zc.configured() is False
    monkeypatch.delenv("ZABBIX_URL")  # unset = the dev default, still "configured"
    assert zc.configured() is True


def test_readyz_reports_not_configured(monkeypatch):
    from backend import main

    async def ping():  # must not be reached
        raise AssertionError("pinged an unconfigured Zabbix")

    monkeypatch.setenv("ZABBIX_URL", "")
    monkeypatch.setattr(main, "zabbix_ping", ping)
    r = TestClient(main.app).get("/readyz")
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "zabbix_not_configured"


def test_zabbix_error_says_not_configured(monkeypatch):
    monkeypatch.setenv("ZABBIX_URL", "")
    err = api_errors.zabbix_error(httpx.ConnectError("no url"))
    assert (err.code, err.status_code) == ("zabbix_not_configured", 503)
