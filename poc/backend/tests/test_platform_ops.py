# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Zabbix self-health check-up: verdict rules over mocked RPC, interpret degrade path, route gate."""
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import license_helpers
from backend import platform_ops_routes, zabbix_client
from backend.platform_ops import checks, interpret

NOW = time.time()


def _item(key, value, age=30, state=0):
    return {"key_": key, "lastvalue": str(value), "lastclock": str(int(NOW - age)), "state": str(state)}


HEALTHY_ITEMS = [
    _item("zabbix[queue]", 12), _item("zabbix[queue,10m]", 0),
    _item("zabbix[process,poller,avg,busy]", 20.5),
    _item("zabbix[process,history syncer,avg,busy]", 8),
    _item("zabbix[rcache,buffer,pused]", 30), _item("zabbix[wcache,history,pused]", 2),
    _item("zabbix[vcache,buffer,pused]", 40), _item("zabbix[vcache,cache,mode]", 0),
]


class FakeClient:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    async def call(self, method, params=None):
        self.calls.append((method, params))
        r = self.responses.get(method)
        if isinstance(r, Exception):
            raise r
        if callable(r):
            return r(params)
        return r


def _items_get(internal, enabled=1000, unsupported=None, unsupported_total=None):
    def fn(params):
        if params.get("filter", {}).get("state") == 1:
            if params.get("countOutput"):
                return str(len(unsupported or []) if unsupported_total is None else unsupported_total)
            return unsupported or []
        if params.get("countOutput"):
            return str(enabled)
        return internal
    return fn


@pytest.fixture
def fake(monkeypatch):
    def install(**responses):
        cli = FakeClient(responses)
        monkeypatch.setattr(zabbix_client, "get_client", lambda: cli)
        return cli
    return install


async def test_healthy_server_all_ok(fake):
    fake(**{"apiinfo.version": "7.0.5", "item.get": _items_get(HEALTHY_ITEMS),
            "hanode.get": [], "proxy.get": []})
    report = await checks.run_all()
    assert report["verdict"] == "ok", [c for c in report["checks"] if c["verdict"] != "ok"]
    assert report["counts"]["ok"] == len(report["checks"]) == 8


async def test_backed_up_server(fake):
    items = [
        _item("zabbix[queue]", 900), _item("zabbix[queue,10m]", 250),
        _item("zabbix[process,unreachable poller,avg,busy]", 97.2),
        _item("zabbix[process,poller,avg,busy]", 80),
        _item("zabbix[wcache,history,pused]", 78), _item("zabbix[vcache,cache,mode]", 1),
    ]
    unsupported = [{"itemid": str(i), "hosts": [{"name": "sw-01"}]} for i in range(300)]
    fake(**{"apiinfo.version": "7.0.5", "item.get": _items_get(items, 1000, unsupported),
            "hanode.get": [
                {"name": "n1", "address": "10.0.0.1", "status": "3", "lastaccess": str(int(NOW))},
                {"name": "n2", "address": "10.0.0.2", "status": "2", "lastaccess": str(int(NOW - 9999))}],
            "proxy.get": [
                {"name": "px-site-a", "lastaccess": str(int(NOW - 5000)), "version": "7.0.5", "compatibility": "1"},
                {"name": "px-site-b", "lastaccess": str(int(NOW - 10)), "version": "6.0.30", "compatibility": "2"}]})
    report = await checks.run_all()
    by_id = {c["id"]: c for c in report["checks"]}
    assert report["verdict"] == "fail"
    assert by_id["queue"]["verdict"] == "fail"
    assert by_id["process_busy"]["verdict"] == "fail"
    assert "unreachable poller 97.2%" in by_id["process_busy"]["summary"]
    assert by_id["cache_usage"]["verdict"] == "fail"           # value cache low-memory mode
    assert by_id["ha_nodes"]["verdict"] == "warn"
    assert by_id["proxies"]["verdict"] == "fail"
    assert "px-site-a 失联" in by_id["proxies"]["summary"]
    assert by_id["unsupported_items"]["verdict"] == "fail"     # 30% >= 20%


async def test_missing_permissions_degrade_to_unknown(fake):
    fake(**{"apiinfo.version": "7.0.0",
            "item.get": zabbix_client.ZabbixApiError("No permissions to referred object"),
            "hanode.get": zabbix_client.ZabbixApiError("No permissions to call hanode.get"),
            "proxy.get": []})
    report = await checks.run_all()
    by_id = {c["id"]: c for c in report["checks"]}
    assert by_id["queue"]["verdict"] == "unknown"
    assert by_id["ha_nodes"]["verdict"] == "unknown"
    assert "权限不足" in by_id["ha_nodes"]["summary"]
    assert by_id["server_version"]["verdict"] == "ok"


async def test_stale_internal_items_fail_self_monitoring(fake):
    stale = [_item("zabbix[queue]", 0, age=7200), _item("zabbix[queue,10m]", 0, age=7200)]
    fake(**{"apiinfo.version": "7.0.0", "item.get": _items_get(stale), "hanode.get": [], "proxy.get": []})
    by_id = {c["id"]: c for c in (await checks.run_all())["checks"]}
    assert by_id["self_monitoring"]["verdict"] == "fail"


async def test_interpret_healthy_short_circuits(monkeypatch):
    def boom():
        raise AssertionError("LLM must not be called for a healthy report")
    monkeypatch.setattr(interpret, "get_router", boom)
    out = await interpret.interpret({"checks": [{"id": "x", "verdict": "ok"}]})
    assert out["actions"] == [] and out["degraded"] is False


async def test_interpret_degrades_to_rule_fallback(monkeypatch):
    class Router:
        async def chat_completion(self, **kw):
            raise RuntimeError("provider down")

    async def no_rag(prompt, **kw):
        return prompt
    monkeypatch.setattr(interpret, "get_router", lambda: Router())
    monkeypatch.setattr(interpret, "augment_prompt", no_rag)
    report = {"checks": [
        {"id": "a", "title": "监控队列", "verdict": "warn", "summary": "s1", "advice": "a1"},
        {"id": "b", "title": "Proxy 状态", "verdict": "fail", "summary": "s2", "advice": "a2"}]}
    out = await interpret.interpret(report)
    assert out["degraded"] is True
    assert [a["title"] for a in out["actions"]] == ["Proxy 状态", "监控队列"]  # fail first


def test_route_open_without_license(monkeypatch):
    app = FastAPI()
    app.include_router(platform_ops_routes.router)
    license_helpers.set_license(monkeypatch, "unactivated")

    async def fake_run_all():
        return {"verdict": "ok", "counts": {}, "checks": []}
    monkeypatch.setattr(checks, "run_all", fake_run_all)
    r = TestClient(app).get("/api/platform/checkup")
    assert r.status_code == 200 and r.json()["verdict"] == "ok"


async def test_unsupported_ratio_uses_count_not_capped_listing(fake):
    # 6000 unsupported of 10000; the row listing is capped at 5000 and must not set the ratio.
    listing = [{"itemid": str(i), "hosts": [{"name": "sw-01"}]} for i in range(5000)]
    fake(**{"apiinfo.version": "7.0.5", "item.get": _items_get(HEALTHY_ITEMS, 10000, listing, 6000),
            "hanode.get": [], "proxy.get": []})
    by_id = {c["id"]: c for c in (await checks.run_all())["checks"]}
    assert by_id["unsupported_items"]["detail"]["unsupported"] == 6000
    assert by_id["unsupported_items"]["detail"]["unsupported_pct"] == 60.0


async def test_standalone_server_is_not_reported_as_ha(fake):
    fake(**{"apiinfo.version": "7.0.5", "item.get": _items_get(HEALTHY_ITEMS),
            "hanode.get": [{"name": "", "status": "3", "lastaccess": "0"}], "proxy.get": []})
    by_id = {c["id"]: c for c in (await checks.run_all())["checks"]}
    assert by_id["ha_nodes"]["verdict"] == "ok" and "单节点" in by_id["ha_nodes"]["summary"]


# Found live: check titles / summaries were Chinese in the English UI.
async def test_checkup_text_follows_output_lang(fake):
    from backend import output_lang
    fake(**{"apiinfo.version": "7.0.5", "item.get": _items_get(HEALTHY_ITEMS),
            "hanode.get": [], "proxy.get": []})
    output_lang.set_for_request("en")
    try:
        report = await checks.run_all()
    finally:
        output_lang.set_for_request(None)
    import re
    cjk = re.compile(r"[一-鿿]")
    for c in report["checks"]:
        assert not cjk.search(c["title"] + c["summary"] + c["advice"]), c
