# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Topology graph assembly + blast-radius algorithm."""

import pytest

from backend import topology

#   core(1) ── dist(2) ── acc(3) ── ap(4)
#                 └────── acc2(5)
#   srv(6): its triggers depend on acc(3)'s → downstream of 3
HOSTS = [{"hostid": str(i), "host": n, "name": n, "status": "0",
          "interfaces": [{"ip": f"10.0.0.{i}", "main": "1"}]}
         for i, n in [(1, "core"), (2, "dist"), (3, "acc"), (4, "ap"), (5, "acc2"), (6, "srv")]]
MAPS = [{"name": "campus", "selements": [
    {"selementid": "a", "elementtype": "0", "elements": [{"hostid": "1"}]},
    {"selementid": "b", "elementtype": "0", "elements": [{"hostid": "2"}]},
    {"selementid": "c", "elementtype": "0", "elements": [{"hostid": "3"}]},
    {"selementid": "x", "elementtype": "4", "elements": []},  # image — ignored
], "links": [{"selementid1": "a", "selementid2": "b"}, {"selementid1": "b", "selementid2": "c"},
             {"selementid1": "c", "selementid2": "x"}]}]
LLDP = [
    {"hostid": "3", "key_": "lldp.rem.sysname[1]", "lastvalue": "AP.corp.local", "value_type": "1"},
    {"hostid": "5", "key_": "cdp.neighbor[1]", "lastvalue": "dist", "value_type": "4"},
    {"hostid": "5", "key_": "lldp.rem.count", "lastvalue": "2", "value_type": "3"},  # numeric — ignored
    {"hostid": "4", "key_": "lldp.rem.sysname[2]", "lastvalue": "acc", "value_type": "1"},  # dup of 3↔4
]
DEPS = [("3", "6")]


def _graph():
    return topology.build_graph(HOSTS, MAPS, LLDP, DEPS)


def test_build_graph_edges():
    g = _graph()
    kinds = sorted((e["source"], e["target"], e["kind"]) for e in g["edges"])
    assert kinds == [("1", "2", "map"), ("2", "3", "map"), ("2", "5", "cdp"),
                     ("3", "4", "lldp"), ("3", "6", "dependency")]
    assert next(n for n in g["nodes"] if n["id"] == "4")["ip"] == "10.0.0.4"


def test_impact_physical_cut_and_dependency():
    res = topology.impact(_graph(), "2", roots={"1"})
    assert {(x["hostid"], x["via"]) for x in res["impacted"]} == {
        ("3", "link"), ("4", "link"), ("5", "link"), ("6", "dependency")}


def test_impact_leaf_and_without_roots():
    g = _graph()
    assert topology.impact(g, "4", roots=set())["count"] == 0
    # No roots: the largest remaining piece ({1,2,5}) is the network; {4} is cut off.
    res = topology.impact(g, "3", roots=set())
    assert {(x["hostid"], x["via"]) for x in res["impacted"]} == {("4", "link"), ("6", "dependency")}


def test_impact_roots_from_env(monkeypatch):
    monkeypatch.setenv("RST_TOPOLOGY_ROOTS", "ap")
    # With ap as core, losing dist cuts off core(1) and acc2(5) instead.
    res = topology.impact(_graph(), "2")
    assert {x["hostid"] for x in res["impacted"]} == {"1", "5"}


def test_impact_unknown_host():
    with pytest.raises(KeyError):
        topology.impact(_graph(), "99")


async def test_fetch_graph_resolves_dependency_hosts(monkeypatch):
    calls = []

    class Fake:
        async def call(self, method, params=None):
            calls.append(method)
            if method == "host.get":
                return HOSTS
            if method == "map.get":
                return []
            if method == "item.get":
                return []
            if method == "trigger.get" and "triggerids" in params:
                return [{"triggerid": "t3", "hosts": [{"hostid": "3"}]}]
            return [{"triggerid": "t6", "hosts": [{"hostid": "6"}], "dependencies": [{"triggerid": "t3"}]}]

    g = await topology.fetch_graph(Fake())
    assert [(e["source"], e["target"]) for e in g["edges"]] == [("3", "6")]


def test_impact_when_sole_root_fails_cuts_everything():
    # Core is the only root: losing it must not fall back to "largest piece survives".
    res = topology.impact(_graph(), "1", roots={"1"})
    assert {r["hostid"] for r in res["impacted"]} == {"2", "3", "4", "5", "6"}


def test_host_detail_endpoint(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend import topology_routes as tr

    class Fake:
        async def call(self, method, params=None):
            if method == "host.get":
                if params["hostids"] != ["10"]:
                    return []
                return [{"hostid": "10", "host": "sw1", "name": "SW 1", "status": "0",
                         "maintenance_status": "0", "hostgroups": [{"name": "Core"}],
                         "interfaces": [{"ip": "10.0.0.1", "main": "1"}]}]
            if method == "problem.get":
                return [{"eventid": "7", "name": "Link down", "severity": "4", "clock": "1", "acknowledged": "0"}]
            raise AssertionError(method)

    monkeypatch.setattr(tr, "get_client", lambda: Fake())
    monkeypatch.setenv("ZABBIX_PUBLIC_URL", "https://zbx.example")
    app = FastAPI()
    app.include_router(tr.router)
    client = TestClient(app)

    body = client.get("/api/topology/host", params={"hostid": "10"}).json()
    assert body["host"]["name"] == "SW 1" and body["host"]["enabled"] is True
    assert body["groups"] == ["Core"]
    assert body["problems"][0]["severity_name"] and body["problems"][0]["name"] == "Link down"
    assert body["links"]["problems_url"].startswith("https://zbx.example/zabbix.php?action=problem.view")
    assert client.get("/api/topology/host", params={"hostid": "11"}).status_code == 404
    assert client.get("/api/topology/host", params={"hostid": "1 or 1"}).status_code == 400


# Found live: star (core + leaves on LLDP, every leaf's triggers depending on the
# core) without RST_TOPOLOGY_ROOTS — losing the core labelled one arbitrary leaf
# "dependency" and the rest "link cut". The declared dependency wins for all.
def test_star_without_roots_uses_dependency_basis_consistently():
    leaves = [str(i) for i in range(2, 7)]
    graph = {
        "nodes": [{"id": i, "name": f"h{i}", "ip": None, "enabled": True} for i in ["1", *leaves]],
        "edges": [{"source": "1", "target": x, "kind": "lldp", "directed": False, "via": []} for x in leaves]
        + [{"source": "1", "target": x, "kind": "dependency", "directed": True, "via": []} for x in leaves],
    }
    res = topology.impact(graph, "1", roots=set())
    assert {x["via"] for x in res["impacted"]} == {"dependency"}
    assert res["count"] == len(leaves)
