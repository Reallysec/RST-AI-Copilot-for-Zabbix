# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Posture summary aggregation over mocked Zabbix rows."""

import time

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import index_whitelist, posture_routes
from fake_zabbix import FakeZabbix

NOW = int(time.time())


def _ev(eid, trig, name, host, hostid, clock, sev="3", tags=None):
    return {"eventid": str(eid), "objectid": str(trig), "name": name, "severity": sev,
            "clock": str(clock), "hosts": [{"hostid": hostid, "name": host}], "tags": tags or []}


EVENTS = [
    _ev(1, 11, "Interface Gi0/1: Link down", "sw-01", "1", NOW - 100, sev="4"),
    _ev(2, 11, "Interface Gi0/1: Link down", "sw-01", "1", NOW - 600, sev="4"),
    _ev(3, 11, "Interface Gi0/1: Link down", "sw-01", "1", NOW - 1200, sev="4"),
    _ev(4, 22, "High CPU", "srv-01", "2", NOW - 300),
    _ev(5, 33, "BGP peer state", "rt-01", "3", NOW - 400, tags=[{"tag": "interface", "value": "xe-0/0/0"}]),
]
PROBLEMS = [{"eventid": "1", "severity": "4", "acknowledged": "0"},
            {"eventid": "4", "severity": "3", "acknowledged": "1"},
            {"eventid": "9", "severity": "5", "acknowledged": "0"}]
HOSTS = [{"hostid": "1", "name": "sw-01", "interfaces": [{"type": "2", "available": "2", "ip": "10.0.0.1", "error": "timeout"}]},
         {"hostid": "2", "name": "srv-01", "interfaces": [{"type": "1", "available": "1"}]},
         {"hostid": "3", "name": "rt-01", "interfaces": []}]
ICMP = [{"hostid": "3", "lastvalue": "0", "lastclock": str(NOW)},
        {"hostid": "2", "lastvalue": "1", "lastclock": str(NOW)}]


def test_summarize():
    s = posture_routes.summarize(PROBLEMS, EVENTS, HOSTS, ICMP, since=NOW - 86400, until=NOW)
    sev = {x["key"]: x["count"] for x in s["problems"]["by_severity"]}
    assert sev["critical"] == 1 and sev["high"] == 1 and sev["medium"] == 1
    assert s["problems"]["unacknowledged"] == 2
    assert s["unreachable_hosts"]["total"] == 2
    assert s["unreachable_hosts"]["by_type"] == {"snmp": 1, "icmp": 1}
    assert s["top_noisy_triggers"][0] == {"triggerid": "11", "name": "Interface Gi0/1: Link down",
                                         "host": "sw-01", "severity": "high", "count": 3}
    assert [f["host"] for f in s["top_flapping_interfaces"]] == ["sw-01"]  # rt-01 flapped once
    assert sum(b["count"] for b in s["timeline"]) == 5
    assert s["recent_problems"][0]["eventid"] == "1"


def test_route_scopes_to_group_and_enforces_whitelist(monkeypatch):
    fake = FakeZabbix({"problem.get": PROBLEMS, "event.get": EVENTS, "host.get": HOSTS, "item.get": ICMP})
    monkeypatch.setattr(posture_routes, "get_client", lambda: fake)

    async def groups(name):
        return ["7"] if name == "Network" else []
    monkeypatch.setattr(posture_routes, "resolve_group_ids", groups)
    monkeypatch.setenv("RST_INDEX_WHITELIST", "Network*")
    monkeypatch.setattr(index_whitelist, "get", index_whitelist.from_env)
    app = FastAPI()
    app.include_router(posture_routes.router)
    c = TestClient(app)
    assert c.get("/api/posture/summary").status_code == 400
    assert c.get("/api/posture/summary?group=Secret").status_code == 403
    r = c.get("/api/posture/summary?group=Network&hours=6")
    assert r.status_code == 200 and r.json()["hosts"]["monitored"] == 3
    assert all(p.get("groupids") == ["7"] for _, p in fake.calls)
    assert fake.params_of("event.get")[0]["time_from"] >= NOW - 6 * 3600 - 5
    assert r.json()["links"]["busy"] == 0


def test_busy_links_pairs_in_out_speed_by_ifindex():
    h = [{"hostid": "1", "name": "sw-01"}]
    items = [
        {"hostid": "1", "key_": "net.if.in[ifHCInOctets.3]", "name": "Gi0/3: in", "lastvalue": "850000000", "hosts": h},
        {"hostid": "1", "key_": "net.if.out[ifHCOutOctets.3]", "name": "Gi0/3: out", "lastvalue": "100", "hosts": h},
        {"hostid": "1", "key_": "net.if.speed[ifHighSpeed.3]", "lastvalue": "1000000000", "hosts": h},
        {"hostid": "1", "key_": "net.if.in[ifHCInOctets.4]", "lastvalue": "10", "hosts": h},
        {"hostid": "1", "key_": "net.if.speed[ifHighSpeed.4]", "lastvalue": "1000", "hosts": h},
        {"hostid": "1", "key_": "net.if.in[ifHCInOctets.5]", "lastvalue": "10", "hosts": h},  # no speed
    ]
    r = posture_routes.busy_links(items, threshold=80)
    assert r["total"] == 2 and r["busy"] == 1
    assert r["top"] == [{"hostid": "1", "host": "sw-01", "interface": "3", "name": "Gi0/3: in", "util_pct": 85.0}]
    assert posture_routes.summarize([], [], [], [], since=NOW - 3600, until=NOW)["links"]["total"] == 0
