# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Errors that reach the UI carry api_errors codes (English UI translates them)
instead of hardcoded Chinese detail text."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import api_errors, change_signals, output_lang, posture_routes, topology_routes
from fake_zabbix import FakeZabbix


def _client(router):
    app = FastAPI()
    app.include_router(router)
    api_errors.install(app)
    return TestClient(app)


def test_changes_errors_are_coded():
    c = _client(change_signals.router)
    r = c.get("/api/changes", params={"hostid": "abc"})
    assert r.status_code == 400 and r.json()["code"] == "hostid_not_numeric"
    r = c.get("/api/changes")
    assert r.status_code == 400 and r.json()["code"] == "hostid_or_group_required"


def test_topology_errors_are_coded(monkeypatch):
    c = _client(topology_routes.router)
    assert c.get("/api/topology/host", params={"hostid": "x"}).json()["code"] == "hostid_not_numeric"
    monkeypatch.setattr(topology_routes, "get_client", lambda: FakeZabbix({"host.get": []}))
    r = c.get("/api/topology/host", params={"hostid": "42"})
    assert r.status_code == 404 and r.json() == {
        "detail": "主机 42 不存在", "code": "host_not_found", "params": {"hostid": "42"}}


def test_posture_icmp_reason_follows_output_lang():
    output_lang.set_for_request("en")
    try:
        out = posture_routes.summarize(
            [], [], [{"hostid": "1", "name": "sw1", "interfaces": []}],
            [{"hostid": "1", "lastvalue": "0", "lastclock": "100"}], since=0, until=3600)
    finally:
        output_lang.set_for_request(None)
    [host] = out["unreachable_hosts"]["hosts"]
    assert host["reasons"] == [{"type": "icmp", "ip": None, "error": "ICMP ping failed"}]


# Leftover from the whitelist work: base routes echoed Zabbix's raw error text
# (host names, item keys, SQL fragments). They now answer with a code; the raw
# text stays in the server log (and the execute audit event).
def test_base_routes_do_not_echo_zabbix_errors(monkeypatch):
    from backend import llm, main
    from backend import zabbix_client as zc

    for k in ("RST_LOGIN_ENABLED", "RST_GATEWAY_SHARED_SECRET", "RST_ADMIN_TOKEN", "RST_SSO_ENABLED",
              "RST_INDEX_WHITELIST"):
        monkeypatch.delenv(k, raising=False)
    secret = "SELECT * FROM hosts WHERE name='core-secret'"
    monkeypatch.setattr(zc, "get_client", lambda: FakeZabbix({"hostgroup.get": RuntimeError(secret),
                                                              "host.get": RuntimeError(secret)}))
    monkeypatch.setattr(zc, "list_hosts", lambda _g: (_ for _ in ()).throw(RuntimeError(secret)))

    async def boom(*a, **kw):
        raise RuntimeError(secret)

    async def no_fix(*a, **kw):
        return None

    monkeypatch.setattr(main, "execute_search", boom)
    monkeypatch.setattr(llm, "repair_zabbix_call", no_fix)
    c = TestClient(main.app)
    for r in (c.get("/api/indices"), c.get("/api/hosts", params={"index": "Core"}),
              c.post("/api/execute", json={"index": "Core", "dsl": {"method": "host.get", "params": {}}})):
        assert "core-secret" not in r.text, r.text
        assert r.json().get("code") in ("zabbix_query_failed", "zabbix_call_rejected"), r.text
