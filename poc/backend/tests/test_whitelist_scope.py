# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""RST_INDEX_WHITELIST across routes: nothing about a host outside the allowed
host groups comes back, and out-of-scope ids read exactly like missing ones."""

import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import (alerts_routes, api_errors, baseline_routes, diagnostics_routes, index_whitelist,
                     investigate, maintenance_routes, main, reports, topology_routes)
from backend import zabbix_client as zc
from backend.alerts import store
from fake_zabbix import FakeZabbix

GROUPS = [{"groupid": "1", "name": "Network/Core"}, {"groupid": "2", "name": "Servers"},
          {"groupid": "3", "name": "Internet-Edge"}]
HOSTS = {"10": "1", "20": "2"}  # hostid -> groupid


def _gname(gid):
    return next(g["name"] for g in GROUPS if g["groupid"] == gid)


def _hostgroup_get(p):
    if p.get("filter"):
        return [g for g in GROUPS if g["name"] in p["filter"]["name"]]
    if p.get("search"):
        return [g for g in GROUPS if p["search"]["name"] in g["name"]]
    return GROUPS


def _host_get(p):
    ids = [h for h, g in HOSTS.items()
           if (not p.get("hostids") or h in p["hostids"]) and (not p.get("groupids") or g in p["groupids"])
           and (not p.get("filter") or f"h{h}" in p["filter"].get("name", [f"h{h}"]))]
    return [{"hostid": h, "host": f"h{h}", "name": f"h{h}", "status": "0", "maintenance_status": "0",
             "hostgroups": [{"name": _gname(HOSTS[h])}], "interfaces": [], "inventory": {}} for h in ids]


def _event_get(p):
    return [{"eventid": e, "hosts": [{"hostid": h}]} for e, h in (("100", "10"), ("200", "20"))
            if e in (p.get("eventids") or [])]


@pytest.fixture
def fake(monkeypatch):
    f = FakeZabbix({"hostgroup.get": _hostgroup_get, "host.get": _host_get, "event.get": _event_get})
    monkeypatch.setattr(zc, "get_client", lambda: f)
    zc._GROUP_IDS_CACHE.clear()
    monkeypatch.setattr(index_whitelist, "get", lambda: index_whitelist.IndexWhitelist(["Network*"]))
    return f


# ── resolve_group_ids: the root every group-taking route goes through ──
async def test_resolve_group_ids_drops_groups_outside_whitelist(fake):
    # Fuzzy / wildcard lookups can hit groups the whitelist doesn't allow.
    assert await zc.resolve_group_ids("Network/Core") == ["1"]
    assert await zc.resolve_group_ids("Network*") == ["1"]
    assert await zc.resolve_group_ids("Net") == ["1"]  # fuzzy hits 1 and 3 (Internet-Edge)
    # Allowed name, nothing in Zabbix: a sentinel, never [] (= "unscoped" to many callers).
    assert await zc.resolve_group_ids("Network/Nope") == index_whitelist.NO_GROUP


# ── 1. alert detail routes ──
@pytest.fixture
def alerts_client(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("RST_ALERTS_DB", str(tmp_path / "alerts.db"))
    monkeypatch.setenv("RST_ALERT_SUMMARY", "0")
    monkeypatch.setattr(store, "_init_done", False)
    monkeypatch.setattr(alerts_routes, "get_client", lambda: fake)
    app = FastAPI()
    app.include_router(alerts_routes.router)
    return TestClient(app)


async def _seed():
    now = int(time.time())
    for eid, hid in (("1", "10"), ("2", "20"), ("3", "")):
        await store.store_alert(store.normalize({
            "event_id": eid, "event_value": "1", "host_id": hid, "host_name": f"h{hid}" if hid else "",
            "trigger_id": "5", "event_date": "", "clock": now}, origin="webhook"))


@pytest.mark.parametrize("suffix", ["", "/enrichment", "/zabbix-link"])
def test_alert_detail_404_outside_whitelist(alerts_client, suffix):
    import asyncio
    asyncio.run(_seed())
    assert alerts_client.get(f"/api/alerts/zbx-1{suffix}").status_code == 200
    out = alerts_client.get(f"/api/alerts/zbx-2{suffix}")
    missing = alerts_client.get(f"/api/alerts/zbx-999{suffix}")
    assert out.status_code == missing.status_code == 404
    assert out.json() == missing.json()  # no existence oracle
    # Hostless webhook alert: the scoped list can't show it, so neither can detail.
    assert alerts_client.get(f"/api/alerts/zbx-3{suffix}").status_code == 404


def test_hostless_alert_visible_without_whitelist(alerts_client, monkeypatch):
    import asyncio
    asyncio.run(_seed())
    monkeypatch.setattr(index_whitelist, "get", lambda: index_whitelist.IndexWhitelist([]))
    assert alerts_client.get("/api/alerts/zbx-3").status_code == 200
    assert alerts_client.get("/api/alerts/zbx-2").status_code == 200


# ── 2. topology ──
@pytest.fixture
def topo_client(fake, monkeypatch):
    monkeypatch.setattr(topology_routes, "get_client", lambda: fake)
    app = FastAPI()
    app.include_router(topology_routes.router)
    return TestClient(app)


def test_topology_group_must_be_allowed(topo_client):
    assert topo_client.get("/api/topology", params={"group": "Servers"}).status_code == 403
    assert topo_client.get("/api/topology/impact", params={"hostid": "10", "group": "Servers"}).status_code == 403


def test_topology_unscoped_graph_only_has_allowed_hosts(topo_client, fake):
    r = topo_client.get("/api/topology")
    assert r.status_code == 200
    assert [n["id"] for n in r.json()["nodes"]] == ["10"]
    assert fake.params_of("host.get")[-1]["groupids"] == ["1"]
    # Root outside the whitelist: same 404 as a host that isn't in the graph.
    assert topo_client.get("/api/topology/impact", params={"hostid": "20"}).status_code == 404
    assert topo_client.get("/api/topology/impact", params={"hostid": "10"}).status_code == 200


def test_topology_host_404_outside_whitelist(topo_client):
    assert topo_client.get("/api/topology/host", params={"hostid": "10"}).status_code == 200
    out = topo_client.get("/api/topology/host", params={"hostid": "20"})
    missing = topo_client.get("/api/topology/host", params={"hostid": "30"})
    assert out.status_code == missing.status_code == 404
    assert out.json()["detail"].replace("20", "30") == missing.json()["detail"]


# ── 3. sweep ──
def test_diagnostics_prepare_404_outside_whitelist(fake, monkeypatch):
    fake.handlers["script.get"] = [{"scriptid": "1", "name": "Ping", "type": "0", "execute_on": "2", "scope": "2"}]
    monkeypatch.setattr(diagnostics_routes, "get_client", lambda: fake)
    monkeypatch.setattr(diagnostics_routes.audit, "fire_and_forget", lambda *a, **k: None)
    for k in ("RST_GATEWAY_SHARED_SECRET", "RST_ADMIN_TOKEN", "RST_SSO_ENABLED"):
        monkeypatch.delenv(k, raising=False)
    app = FastAPI()
    app.include_router(diagnostics_routes.router)
    c = TestClient(app)
    assert c.post("/api/diagnostics/run", json={"action": "ping", "hostid": "10"}).status_code == 200
    assert c.post("/api/diagnostics/run", json={"action": "ping", "hostid": "20"}).status_code == 404


async def test_baseline_reads_drop_hosts_outside_whitelist(fake, monkeypatch):
    rows = [{"hostid": "10", "host": "h10"}, {"hostid": "20", "host": "h20"}]

    async def latest_run():
        return {"run_id": "r", "eol": {"hosts": [dict(r) for r in rows]}}

    async def list_results(*a, **k):
        return [dict(r) for r in rows]

    monkeypatch.setattr(baseline_routes.store, "latest_run", latest_run)
    monkeypatch.setattr(baseline_routes.store, "list_results", list_results)
    monkeypatch.setattr(baseline_routes.store, "host_scores", list_results)
    assert [r["hostid"] for r in (await baseline_routes.baseline_results())["results"]] == ["10"]
    assert [r["hostid"] for r in (await baseline_routes.baseline_hosts())["hosts"]] == ["10"]
    assert [r["hostid"] for r in (await baseline_routes.baseline_summary())["run"]["eol"]["hosts"]] == ["10"]


async def test_baseline_snapshot_only_scores_allowed_hosts(fake, monkeypatch):
    from backend.baseline import engine

    async def hosts(_ids):
        return [{"hostid": "10"}, {"hostid": "20"}]

    async def sysdescr(_ids):
        return {}

    monkeypatch.setattr(zc, "get_hosts_with_inventory", hosts)
    monkeypatch.setattr(zc, "get_sysdescr", sysdescr)
    assert [h["hostid"] for h in await engine.fetch_snapshot()] == ["10"]


async def test_problem_ack_refuses_events_outside_whitelist(fake):
    await main._require_visible_events(["100"])
    for ids in (["200"], ["100", "200"], ["999"]):
        with pytest.raises(main.HTTPException) as e:
            await main._require_visible_events(ids)
        assert e.value.status_code == 404


def test_maintenance_list_hides_other_groups_hosts(fake, monkeypatch):
    async def list_maintenances(_gids):
        return [{"maintenanceid": "1", "name": "m", "active_since": "0", "active_till": str(2**31),
                 "hosts": [{"hostid": "10", "name": "h10"}, {"hostid": "20", "name": "h20"}],
                 "hostgroups": [{"name": "Network/Core"}, {"name": "Servers"}]}]

    monkeypatch.setattr(zc, "list_maintenances", list_maintenances)
    app = FastAPI()
    app.include_router(maintenance_routes.router)
    m = TestClient(app).get("/api/maintenance", params={"index": "Network/Core"}).json()["maintenances"][0]
    assert m["hosts"] == ["h10"] and m["groups"] == ["Network/Core"]


async def test_investigate_context_stays_in_group(fake, monkeypatch):
    monkeypatch.setattr(investigate, "get_client", lambda: fake)
    await investigate._gather_context({"hosts": [{"name": "h20"}]}, "Network/Core", 30)
    assert fake.params_of("host.get")[-1]["groupids"] == ["1"]
    assert not fake.params_of("event.get")  # h20 isn't in the group: no events pulled


async def test_periodic_report_scoped_to_allowed_groups(fake, monkeypatch):
    seen = []

    async def src(cli, t0, t1, groupids=None):
        seen.append(groupids)
        return {}

    for name in ("link_capacity", "problems", "availability"):
        monkeypatch.setattr(reports.report_agg, name, src)
    monkeypatch.setattr(reports.report_agg, "collect_degraded", lambda ctx: [])
    monkeypatch.setattr(reports.report_render, "assemble_markdown", lambda ctx: "")

    async def audit_summary(*a):
        return {}

    monkeypatch.setattr(reports, "_summarize_audit", audit_summary)
    await reports.generate("daily")
    assert seen == [["1"]] * 3


async def test_execute_search_pins_model_calls_to_the_group(fake):
    fake.handlers["item.get"] = lambda p: [{"itemid": "7"}] if p.get("groupids") == ["1"] else [{"itemid": "8"}]
    await zc.execute_search("Network/Core", {"method": "host.get", "params": {"groupids": ["2"]}})
    assert fake.params_of("host.get")[-1]["groupids"] == ["1"]
    await zc.execute_search("Network/Core", {"method": "history.get", "params": {"hostids": ["20"]}})
    assert fake.params_of("history.get")[-1]["itemids"] == ["7"]
    assert "hostids" not in fake.params_of("history.get")[-1]
    with pytest.raises(zc.ScopeResolutionError):
        await zc.execute_search("Network/Core", {"method": "hostgroup.get", "params": {}})


# ── 4. Zabbix error text stays server-side ──
def test_zabbix_error_hides_raw_text(caplog):
    err = api_errors.zabbix_error(zc.ZabbixApiError("No permissions to referred object: host 'secret-db'"))
    assert err.status_code == 502 and err.code == "zabbix_query_failed"
    assert "secret-db" not in err.detail and not err.params
    assert "secret-db" in caplog.text


def test_changes_route_does_not_echo_zabbix_text(fake, monkeypatch):
    from backend import change_signals
    fake.handlers["item.get"] = zc.ZabbixApiError("SQL statement execution has failed: secret")
    app = FastAPI()
    app.include_router(change_signals.router)
    r = TestClient(app).get("/api/changes", params={"hostid": "10"})
    assert r.status_code == 502 and "secret" not in r.text
    assert r.json()["detail"] == api_errors.MESSAGES["zabbix_query_failed"]


# Found in review: /api/inspection/item-keys with no group listed item keys from
# every host group, whitelist or not.
async def test_inspection_item_keys_without_group_stays_in_whitelist(fake):
    from backend import inspection_endpoints

    fake.handlers["item.get"] = lambda p: [{"key_": f"k{g}"} for g in (p.get("groupids") or ["1", "2"])]
    assert await inspection_endpoints.item_keys("") == ["k1"]
    assert fake.params_of("item.get")[-1]["groupids"] == ["1"]
