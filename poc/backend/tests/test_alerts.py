# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Alerts: normalize, SQLite store, Zabbix poll tick, webhook ingest + detail routes."""

import asyncio
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import alerts_routes
from backend.alerts import broker, ingest, store
from fake_zabbix import FakeZabbix


@pytest.fixture(autouse=True)
def _db(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_ALERTS_DB", str(tmp_path / "alerts.db"))
    monkeypatch.setenv("RST_ALERT_SUMMARY", "0")
    monkeypatch.delenv("RST_INDEX_WHITELIST", raising=False)
    monkeypatch.delenv("RST_ALERT_INGEST_GROUPS", raising=False)
    monkeypatch.setattr(store, "_init_done", False)


def zev(eventid, clock=None, r_eventid="0", sev="4", host="sw-01", hostid="10"):
    return {"eventid": str(eventid), "objectid": "500", "name": f"{host}: Interface Gi0/1 link down",
            "severity": sev, "clock": str(clock or int(time.time())), "value": "1",
            "r_eventid": r_eventid, "hosts": [{"hostid": hostid, "name": host}]}


def test_normalize_keeps_the_acknowledged_flag():
    assert store.normalize({**zev(1), "acknowledged": "1"})["acknowledged"] is True
    assert store.normalize(zev(2))["acknowledged"] is False
    hook = store.normalize(
        {"event_id": "3", "event_value": "1", "event_ack_status": "Yes"}, origin="webhook")
    assert hook["acknowledged"] is True


def test_normalize_poll_and_webhook_converge_on_one_id():
    a = store.normalize(zev(42), origin="poll")
    b = store.normalize({"event_id": "42", "event_value": "1", "event_name": "x",
                         "event_nseverity": "5", "host_name": "sw-01", "host_id": "10",
                         "trigger_id": "500", "event_recovery_id": "*UNKNOWN*",
                         "host_ip": "{HOST.IP}"}, origin="webhook")
    assert a["alert_id"] == b["alert_id"] == "zbx-42"
    assert a["severity"] == "high" and b["severity"] == "critical"
    assert a["status"] == b["status"] == "problem"
    assert store.normalize({"event_id": "42", "event_value": "0"})["status"] == "resolved"
    assert store.normalize(zev(1, r_eventid="99"))["status"] == "resolved"


async def test_store_dedup_list_stats():
    now = int(time.time())
    assert await store.store_alert(store.normalize(zev(1, now - 60)))
    assert not await store.store_alert(store.normalize(zev(1, now - 60)))
    await store.store_alert(store.normalize(zev(2, now - 30, sev="5", host="core")))
    rows = await store.list_alerts()
    assert [r["eventid"] for r in rows] == ["2", "1"]
    assert [r["eventid"] for r in await store.list_alerts(severity="critical")] == ["2"]
    assert [r["eventid"] for r in await store.list_alerts(rule="Gi0/1", host="sw-01")] == ["1"]
    assert [r["eventid"] for r in await store.list_alerts(before=rows[0]["@timestamp"])] == ["1"]
    s = await store.stats()
    assert s["total"] == 2
    assert {x["key"]: x["count"] for x in s["by_severity"]} == {"high": 1, "critical": 1}
    assert sum(b["count"] for b in s["over_time"]) == 2


async def test_ack_flag_roundtrips_and_legacy_rows_default_clear():
    import os
    import sqlite3

    await store.store_alert(store.normalize({**zev(9), "acknowledged": "0"}))
    assert (await store.get_alert("zbx-9"))["acknowledged"] is False
    changed = await store.mark_acknowledged(["9", "missing"])
    assert [r["eventid"] for r in changed] == ["9"]
    assert (await store.list_alerts())[0]["acknowledged"] is True
    # Already flagged: nothing to publish again.
    assert await store.mark_acknowledged(["9"]) == []
    # Cleared in Zabbix itself — the sweep must be able to undo the flag.
    undone = await store.sync_acknowledged({"9": False})
    assert undone[0]["acknowledged"] is False

    # A database created before the column existed still opens, flag defaults off.
    path = os.environ["RST_ALERTS_DB"]
    conn = sqlite3.connect(path)
    conn.execute("DROP TABLE alerts")
    conn.execute(
        """
        CREATE TABLE alerts (
          alert_id TEXT PRIMARY KEY, eventid TEXT, triggerid TEXT, rule_name TEXT,
          severity TEXT, zabbix_severity INTEGER, ts REAL, host TEXT, hostid TEXT,
          origin TEXT, status TEXT, resolved_at TEXT, summary TEXT,
          summary_skipped INTEGER DEFAULT 0, ingested_at TEXT, raw_json TEXT)
        """
    )
    conn.execute(
        "INSERT INTO alerts (alert_id, eventid, triggerid, rule_name, severity, "
        "zabbix_severity, ts, host, hostid, origin, status, summary, summary_skipped, "
        "ingested_at, raw_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("zbx-3", "3", "500", "link down", "high", 4, time.time(), "sw-01", "10",
         "poll", "problem", "", 0, store.iso(time.time()), "{}"),
    )
    conn.commit()
    conn.close()
    store._init_done = False
    legacy = await store.get_alert("zbx-3")
    assert legacy["acknowledged"] is False
    assert (await store.mark_acknowledged(["3"]))[0]["eventid"] == "3"


async def test_sweep_mirrors_ack_and_unack(monkeypatch):
    await store.store_alert(store.normalize(zev(8)))
    await store.store_alert(store.normalize({**zev(18), "acknowledged": "1"}))

    def events(p):
        if "eventids" in p:
            wanted = set(p["eventids"])
            rows = []
            if "8" in wanted:
                rows.append({"eventid": "8", "r_eventid": "0", "acknowledged": "1"})
            if "18" in wanted:
                rows.append({"eventid": "18", "r_eventid": "0", "acknowledged": "0"})
            return rows
        return []

    fake = FakeZabbix({"event.get": events})
    monkeypatch.setattr(ingest, "get_client", lambda: fake)
    q = broker.subscribe()
    try:
        assert await ingest.tick() == 0
        assert (await store.get_alert("zbx-8"))["acknowledged"] is True
        assert (await store.get_alert("zbx-18"))["acknowledged"] is False
        pushed = {}
        while not q.empty():
            row = q.get_nowait()
            pushed[row["alert_id"]] = row["acknowledged"]
        assert pushed == {"zbx-8": True, "zbx-18": False}
        assert await ingest.tick() == 0
        assert q.empty()
    finally:
        broker.unsubscribe(q)


async def test_sync_keeps_an_ack_newer_than_the_snapshot(monkeypatch):
    clock = {"t": 1_000.0}
    monkeypatch.setattr(time, "time", lambda: clock["t"])
    await store.store_alert(store.normalize(zev(8)))
    clock["t"] = 1_100.0
    await store.mark_acknowledged(["8"])
    # Snapshot was taken before the ack landed.
    assert await store.sync_acknowledged({"8": False}, observed_at=1_050.0) == []
    assert (await store.get_alert("zbx-8"))["acknowledged"] is True
    # A sweep that starts after the ack still mirrors an unack done in Zabbix.
    cleared = await store.sync_acknowledged({"8": False}, observed_at=1_200.0)
    assert cleared[0]["acknowledged"] is False


async def test_sweep_does_not_publish_a_stale_unack_over_a_fresh_ack():
    await store.store_alert(store.normalize(zev(8)))
    seen = asyncio.Event()
    release = asyncio.Event()

    class Slow:
        async def call(self, method, params):
            assert method == "event.get"
            seen.set()
            await release.wait()
            return [{"eventid": "8", "r_eventid": "0", "acknowledged": "0"}]

    task = asyncio.create_task(ingest._sweep_resolved(Slow()))
    await seen.wait()
    assert (await store.mark_acknowledged(["8"]))[0]["acknowledged"] is True
    release.set()
    await task
    assert (await store.get_alert("zbx-8"))["acknowledged"] is True


async def test_poll_tick_advances_eventid_cursor_and_resolves(monkeypatch):
    pages = {None: [zev(5), zev(6)], 7: []}

    def events(p):
        if "eventids" in p:  # resolution sweep
            return [{"eventid": "5", "r_eventid": "9"}, {"eventid": "6", "r_eventid": "0"}]
        return pages[p.get("eventid_from")]

    fake = FakeZabbix({"event.get": events})
    monkeypatch.setattr(ingest, "get_client", lambda: fake)
    q = broker.subscribe()
    try:
        assert await ingest.tick() == 2
        first = fake.params_of("event.get")[0]
        assert "time_from" in first and first["value"] == 1
        assert await store.get_cursor("event_poll") == "6"
        assert (await store.get_alert("zbx-5"))["status"] == "resolved"
        assert (await store.get_alert("zbx-6"))["status"] == "problem"
        assert await ingest.tick() == 0
        assert [p for p in fake.params_of("event.get") if "eventid_from" in p][0]["eventid_from"] == 7
        pushed = [q.get_nowait() for _ in range(q.qsize())]
        assert {a["alert_id"] for a in pushed} == {"zbx-5", "zbx-6"}
        assert "raw" not in pushed[0]
    finally:
        broker.unsubscribe(q)


async def test_poll_requires_groups_when_whitelist_active(monkeypatch):
    monkeypatch.setenv("RST_INDEX_WHITELIST", "Network*")
    from backend import index_whitelist
    monkeypatch.setattr(index_whitelist, "get", index_whitelist.from_env)
    fake = FakeZabbix({"event.get": [zev(1)]})
    monkeypatch.setattr(ingest, "get_client", lambda: fake)
    assert await ingest.tick() == 0 and fake.calls == []


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(alerts_routes.router)
    return TestClient(app)


def test_webhook_auth_ingest_and_recovery(client, monkeypatch):
    body = {"event_id": "77", "event_value": "1", "event_name": "core: ICMP down",
            "event_nseverity": "5", "host_name": "core", "host_id": "1", "trigger_id": "9"}
    monkeypatch.delenv("RST_ALERT_WEBHOOK_SECRET", raising=False)
    assert client.post("/api/alerts/ingest", json=body).status_code == 403
    monkeypatch.setenv("RST_ALERT_WEBHOOK_SECRET", "s3cret")
    assert client.post("/api/alerts/ingest", json=body, headers={"X-RST-Alert-Token": "bad"}).status_code == 401
    h = {"X-RST-Alert-Token": "s3cret"}
    r = client.post("/api/alerts/ingest", json={"alerts": [body, body, {"event_name": "no id"}, "junk"]}, headers=h)
    assert r.json() | {} == {"ingested": 1, "received": 4, "dropped": 0, "malformed": 1,
                             "missing_event_id": 1, "dropped_not_whitelisted": 0,
                             "failed": 0, "without_summary": 0}
    assert client.get("/api/alerts/zbx-77").json()["status"] == "problem"
    client.post("/api/alerts/ingest", json={**body, "event_value": "0"}, headers=h)
    assert client.get("/api/alerts/zbx-77").json()["status"] == "resolved"
    assert client.get("/api/alerts").json()["alerts"][0]["alert_id"] == "zbx-77"
    assert client.get("/api/alerts/stats").json()["total"] == 1
    assert client.get("/api/alerts/nope").status_code == 404


def test_enrichment_and_zabbix_link(client, monkeypatch):
    monkeypatch.setenv("RST_ALERT_WEBHOOK_SECRET", "s")
    monkeypatch.setenv("ZABBIX_PUBLIC_URL", "https://zbx.example")
    client.post("/api/alerts/ingest", headers={"X-RST-Alert-Token": "s"},
                json={"event_id": "8", "event_value": "1", "host_id": "10", "host_name": "sw-01", "trigger_id": "500"})
    fake = FakeZabbix({
        "host.get": [{"hostid": "10", "host": "sw-01", "name": "sw-01", "status": "0",
                      "maintenance_status": "0", "hostgroups": [{"name": "Network/Core"}],
                      "interfaces": [{"type": "2", "ip": "10.0.0.1", "available": "2"}],
                      "inventory": {"hostid": "10", "vendor": "Cisco", "model": "", "location": "IDC-A"}}],
        "problem.get": [{"eventid": "8", "name": "x", "severity": "4", "clock": "1"}],
    })
    monkeypatch.setattr(alerts_routes, "get_client", lambda: fake)
    e = client.get("/api/alerts/zbx-8/enrichment").json()["enrichment"]
    assert e["groups"] == ["Network/Core"]
    assert e["inventory"] == {"vendor": "Cisco", "location": "IDC-A"}
    assert e["recent_problems"][0]["severity_name"] == "high"
    assert fake.params_of("host.get")[0]["hostids"] == ["10"]
    link = client.get("/api/alerts/zbx-8/zabbix-link").json()
    assert link["event_url"] == "https://zbx.example/tr_events.php?triggerid=500&eventid=8"
    assert "hostids%5B0%5D=10" in link["problems_url"]
    st = client.get("/api/alerts/ingest/status").json()
    assert st["webhook_enabled"] is True and st["source"] == "zabbix"


def test_media_type_download(client):
    r = client.get("/api/alerts/ingest/media-type")
    assert r.status_code == 200 and "media_type_rst_copilot.yaml" in r.headers["content-disposition"]
    assert "RST Copilot" in r.text and "{EVENT.ID}" in r.text


async def test_sweep_resolves_beyond_first_500(monkeypatch):
    now = int(time.time())
    store._init_sync()
    conn = store._connect()
    with conn:
        conn.executemany("INSERT INTO alerts (alert_id, eventid, ts, status) VALUES (?,?,?,'problem')",
                         [(f"zbx-{i}", str(i), now - 1000 + i) for i in range(1, 503)])
    conn.close()
    fake = FakeZabbix({"event.get": lambda p: [{"eventid": e, "r_eventid": "9"} for e in p["eventids"]]})
    await ingest._sweep_resolved(fake)
    assert len(fake.params_of("event.get")) == 2
    assert await store.list_alerts(status="problem") == []


# Found live: /api/alerts and /api/alerts/stats ignored both the selected host
# group and RST_INDEX_WHITELIST, so posture's recent-alerts grid showed every group.
def test_list_and_stats_scoped_by_group_and_whitelist(client, monkeypatch):
    from backend import index_whitelist
    monkeypatch.setenv("RST_ALERT_WEBHOOK_SECRET", "s")
    h = {"X-RST-Alert-Token": "s"}
    for eid, hid in (("1", "10"), ("2", "20")):
        client.post("/api/alerts/ingest", headers=h, json={
            "event_id": eid, "event_value": "1", "host_id": hid, "host_name": f"h{hid}", "trigger_id": "5"})
    groups = [{"groupid": "1", "name": "Network/Core"}, {"groupid": "2", "name": "Servers"}]
    members = {"1": [{"hostid": "10"}], "2": [{"hostid": "20"}]}
    fake = FakeZabbix({
        "hostgroup.get": lambda p: [g for g in groups if not p.get("filter") or g["name"] in p["filter"]["name"]],
        "host.get": lambda p: [h for g in p["groupids"] for h in members[g]],
    })
    monkeypatch.setattr(alerts_routes, "get_client", lambda: fake)

    async def gids(name):
        return [g["groupid"] for g in groups if g["name"] == name]
    monkeypatch.setattr(alerts_routes, "resolve_group_ids", gids)

    ids = lambda r: [a["eventid"] for a in r.json()["alerts"]]  # noqa: E731
    assert sorted(ids(client.get("/api/alerts"))) == ["1", "2"]
    assert ids(client.get("/api/alerts", params={"group": "Servers"})) == ["2"]
    assert client.get("/api/alerts/stats", params={"group": "Network/Core"}).json()["total"] == 1

    monkeypatch.setattr(index_whitelist, "get", lambda: index_whitelist.IndexWhitelist(["Network*"]))
    assert ids(client.get("/api/alerts")) == ["1"]
    assert client.get("/api/alerts/stats").json()["total"] == 1
    assert client.get("/api/alerts", params={"group": "Servers"}).status_code == 403
    assert client.get("/api/alerts/stats", params={"group": "Servers"}).status_code == 403
