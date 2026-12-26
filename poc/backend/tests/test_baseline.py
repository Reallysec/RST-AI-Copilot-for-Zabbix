# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Monitoring-health baseline: rule checks, EOL judge, SQLite store, snapshot over mocked RPC."""
import importlib
import time
from datetime import date

import pytest

from backend import zabbix_client
from backend.baseline import eol, rules

NOW = 1_790_000_000.0  # 2026-09-21
TODAY = date(2026, 10, 5)
ENV = {"now": NOW, "today": TODAY}


def _host(**kw):
    h = {"hostid": "1", "host": "sw-01", "device_class": "network", "inventory": {}, "inventory_mode": "0",
         "templates": [{"name": "Cisco IOS by SNMP"}], "interfaces": [], "groups": [], "sysdescr": "",
         "duplicates": [], "items": [{"key_": "icmpping", "state": "0", "lastclock": str(NOW - 60)}],
         "lld": [{"key_": "net.if.discovery", "state": "0"}],
         "triggers": [{"triggerid": "9", "status": "0", "dependencies": [{"triggerid": "8"}]}]}
    h.update(kw)
    return h


def _rule(rule_id):
    return next(r for r in rules.BUNDLED_RULES if r["rule_id"] == rule_id)


def test_healthy_network_host_passes_hygiene_rules():
    h = _host(inventory={"vendor": "Cisco", "model": "C9300", "serialno_a": "X", "location": "DC1"})
    for rid in ("BL-MON-001", "BL-MON-002", "BL-MON-003", "BL-MON-004", "BL-MON-005",
                "BL-MON-006", "BL-MON-007", "BL-MON-008", "BL-MON-009"):
        verdict, actual = rules.evaluate(_rule(rid), h, ENV)
        assert verdict == "pass", (rid, actual)


def test_failures_are_detected():
    h = _host(items=[{"key_": "ifInErrors", "state": "1", "lastclock": str(NOW - 10 * 86400)}],
              lld=[], templates=[{"name": "Linux by Zabbix agent"}],
              triggers=[{"triggerid": "1", "status": "1", "description": "Link down"}],
              duplicates=["sw-01-old"], inventory_mode="-1")
    for rid in ("BL-MON-001", "BL-MON-002", "BL-MON-003", "BL-MON-004", "BL-MON-005",
                "BL-MON-006", "BL-MON-007", "BL-MON-008", "BL-MON-009"):
        verdict, actual = rules.evaluate(_rule(rid), h, ENV)
        assert verdict == "fail", (rid, actual)


def test_network_only_rules_skip_servers():
    assert rules.evaluate(_rule("BL-MON-002"), _host(device_class="server"), ENV) is None
    assert rules.evaluate(_rule("BL-EOL-001"), _host(device_class="server"), ENV) is None


def test_validate_rule():
    ok = rules.validate_rule({"rule_id": "X-1", "title": "t", "check": "no_data", "params": {"hours": 2}})
    assert ok["severity"] == "medium" and ok["applies_to"] == "all"
    for bad in (
        {"rule_id": "a b", "title": "t", "check": "no_data", "params": {"hours": 1}},
        {"rule_id": "x", "title": "t", "check": "rm -rf", "params": {}},
        {"rule_id": "x", "title": "t", "check": "no_data", "params": {}},
        {"rule_id": "x", "title": "t", "check": "no_data", "params": {"hours": "1"}},
        {"rule_id": "x", "title": "t", "check": "no_data", "params": {"hours": 1, "sql": "x"}},
        {"rule_id": "x", "title": "t", "check": "template_linked", "params": {"patterns": {"network": "("}}},
    ):
        with pytest.raises(ValueError):
            rules.validate_rule(bad)


def test_bundled_rules_carry_english_title_until_renamed():
    assert all(r["title_en"] for r in rules.BUNDLED_RULES)
    # Rows seeded before title_en existed (and stored result rows) get it by rule_id.
    old = {"rule_id": "BL-MON-001", "title": "主机配置了 ICMP ping"}
    renamed = {"rule_id": "BL-MON-001", "title": "我们自己的叫法", "title_en": "stale"}
    custom = {"rule_id": "X-1", "title": "t"}
    rules.with_title_en([old, renamed, custom])
    assert old["title_en"] == "ICMP ping is configured"
    assert "title_en" not in renamed and "title_en" not in custom


# ─────────────────────────── EOL ───────────────────────────

CISCO_2960_12 = ("Cisco IOS Software, C2960 Software (C2960-LANBASEK9-M), Version 12.2(55)SE7, "
                 "RELEASE SOFTWARE (fc1)")


def test_parse_device_from_sysdescr():
    d = eol.parse_device({}, CISCO_2960_12)
    assert d == {"vendor": "cisco", "model": "C2960", "version": "12.2(55)SE7"}
    d = eol.parse_device({}, "Juniper Networks, Inc. ex2200-24t-4g Ethernet Switch, kernel JUNOS 12.3R12.4")
    assert d["vendor"] == "juniper" and d["model"].startswith("ex2200") and d["version"].startswith("12.3")
    d = eol.parse_device({}, "Huawei Versatile Routing Platform Software VRP (R) software, Version 5.170 "
                             "(S5720 V200R011C10SPC500)")
    assert d["vendor"] == "huawei" and d["version"] == "V200R011C10SPC500"


def test_eol_matrix():
    assert eol.compare_eol("2026-10-05", TODAY) == "pass"   # last day of support still passes
    assert eol.compare_eol("2026-10-04", TODAY) == "fail"
    assert eol.compare_eol("true", TODAY) == "fail"
    assert eol.compare_eol("false", TODAY) == "pass"
    assert eol.compare_eol("", TODAY) == "manual_review"
    assert eol.compare_eol("soon", TODAY) == "error"


def test_eol_judge_against_seed_catalog():
    v, actual, detail = eol.judge({"model": "WS-C2960-24TT-L"}, CISCO_2960_12, TODAY)
    assert v == "fail" and "cisco-ios" in actual and "[目录待核实]" in actual
    v, _, _ = eol.judge({}, "Linux nas 5.15", TODAY)
    assert v == "manual_review"
    v, actual, _ = eol.judge({}, "Arista Networks EOS version 4.31.2F running on DCS-7280SR3", TODAY)
    assert v == "manual_review" and "没有匹配" in actual
    entries = ({"vendor": "arista", "match": "DCS-7280", "_re": __import__("re").compile("DCS-7280"),
                "product": "p", "cycle": "c", "eol_raw": "2030-01-01"},)
    v, _, _ = eol.judge({}, "Arista Networks EOS version 4.31.2F running on DCS-7280SR3", TODAY, entries)
    assert v == "pass"


def test_seed_catalog_loads_and_verified_entries_carry_a_date():
    entries = eol.catalog()
    vendors = {e["vendor"] for e in entries}
    assert {"cisco", "huawei", "h3c", "juniper", "ruijie", "arista"} <= vendors
    assert all(e["source"].startswith("https://") for e in entries)
    for e in entries:
        if e["verified"]:
            date.fromisoformat(e["eol_raw"])


@pytest.mark.parametrize("model,verdict", [
    ("SRX550-645AP", "fail"), ("srx550", "fail"), ("SRX240H2", "fail"),
    # Same number, newer chassis: supported until 2028-03-15.
    ("SRX550-645AP-M", "pass"), ("SRX550-M-SYS-JE-AC", "pass"), ("srx550m", "pass"),
])
def test_srx550_m_is_not_judged_as_the_older_srx550(model, verdict):
    v, _, _ = eol.judge({"vendor": "Juniper", "model": model}, "", date(2026, 12, 20))
    assert v == verdict


@pytest.mark.parametrize("model", ["S5120-28P-SI", "S5120-28C-EI", "S5120-52C-PWR-EI", "S5120-9P-HPWR-SI"])
def test_h3c_s5120_variants_match_the_catalog(model):
    v, _, _ = eol.judge({"vendor": "H3C", "model": model}, "", date(2026, 12, 20))
    assert v == "fail"


# ─────────────────────────── store + engine ───────────────────────────

@pytest.fixture
def bl(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_BASELINE_DB", str(tmp_path / "baseline.db"))
    monkeypatch.setenv("RST_BASELINE_KEEP_RUNS", "2")
    from backend.baseline import engine, store
    store = importlib.reload(store)
    engine = importlib.reload(engine)
    return engine, store


async def test_run_stores_results_scores_and_eol(bl):
    engine, store = bl
    good = _host(hostid="1", host="sw-good", inventory={"vendor": "Cisco", "model": "C9300",
                                                         "serialno_a": "1", "location": "x"})
    old = _host(hostid="2", host="sw-old", sysdescr=CISCO_2960_12, items=[], lld=[])
    summary = await engine.run_baseline(snapshot=[good, old], now=NOW)
    assert summary["host_count"] == 2 and summary["rule_count"] == len(rules.BUNDLED_RULES)
    assert summary["eol"]["counts"]["fail"] == 1
    eol_by_host = {r["host"]: r["verdict"] for r in summary["eol"]["hosts"]}
    assert eol_by_host == {"sw-old": "fail", "sw-good": "manual_review"}  # C9300 not in seed catalog
    assert (await store.latest_run())["run_id"] == summary["run_id"]

    scores = await store.host_scores(summary["run_id"])
    assert [s["host"] for s in scores] == ["sw-old", "sw-good"]   # worst first
    assert scores[0]["score"] < scores[1]["score"]

    fails = await store.list_results(summary["run_id"], host="sw-old", verdict="fail")
    assert {r["rule_id"] for r in fails} >= {"BL-MON-001", "BL-MON-002", "BL-MON-005", "BL-EOL-001"}
    assert all(r["remediation"] for r in fails)


async def test_eol_rows_carry_device_and_unverified_flag(bl):
    engine, _ = bl
    old = _host(hostid="2", host="sw-old", sysdescr=CISCO_2960_12)
    unknown = _host(hostid="3", host="nas", sysdescr="Linux nas 5.15")
    summary = await engine.run_baseline(snapshot=[old, unknown], now=NOW)
    rows = {r["host"]: r for r in summary["eol"]["hosts"]}
    assert rows["sw-old"]["device"]["vendor"] == "cisco"
    assert rows["sw-old"]["unverified"] is True        # seed catalog is all verified=false
    assert rows["nas"]["device"]["vendor"] is None
    assert rows["nas"]["unverified"] is False          # no catalog match → nothing to verify


async def test_no_evaluable_rule_scores_none_not_100(bl):
    engine, store = bl
    for r in await store.list_rules():
        await store.delete_rule(r["rule_id"])
    summary = await engine.run_baseline(snapshot=[_host()], now=NOW)
    assert summary["score"] is None


async def test_runs_pruned_and_rules_seeded_once(bl, monkeypatch):
    engine, store = bl
    ids = [(await engine.run_baseline(snapshot=[_host()], now=NOW + i))["run_id"] for i in range(3)]
    runs = await store.list_runs()
    assert [r["run_id"] for r in runs] == ids[:0:-1]   # keep 2, newest first
    assert await store.list_results(ids[0]) == []

    await store.delete_rule("BL-MON-001")
    store._init_done = False                          # simulate a restart
    assert "BL-MON-001" not in {r["rule_id"] for r in await store.list_rules()}


async def test_fetch_snapshot_over_rpc(monkeypatch):
    from backend.baseline import engine

    hosts = [
        {"hostid": "1", "host": "sw-01", "name": "sw-01", "inventory": [], "inventory_mode": "-1",
         "interfaces": [{"type": "2", "ip": "10.0.0.1", "main": "1"}], "parentTemplates": [], "hostgroups": []},
        {"hostid": "2", "host": "sw-01-dup", "name": "sw-01 dup", "inventory": {"type": ""},
         "interfaces": [{"type": "1", "ip": "10.0.0.1", "main": "1"}], "parentTemplates": [], "hostgroups": []},
        {"hostid": "3", "host": "web", "name": "web", "inventory": {},
         "interfaces": [{"type": "1", "ip": "10.0.0.9", "main": "1"}], "parentTemplates": [], "hostgroups": []},
    ]

    class Cli:
        async def call(self, method, params=None):
            if method == "host.get":
                return hosts
            if method == "item.get" and "search" in params:
                return [{"hostid": "1", "lastvalue": CISCO_2960_12}]
            if method == "item.get":
                return [{"hostid": "1", "key_": "icmpping", "state": "0", "lastclock": "1"}]
            if method == "discoveryrule.get":
                return [{"hostid": "1", "key_": "net.if.discovery", "state": "0"}]
            if method == "trigger.get":
                return [{"triggerid": "5", "status": "0", "hosts": [{"hostid": "1"}, {"hostid": "3"}]}]
            raise AssertionError(method)

    monkeypatch.setattr(zabbix_client, "get_client", lambda: Cli())
    snap = {h["hostid"]: h for h in await engine.fetch_snapshot()}
    assert snap["1"]["device_class"] == "network" and snap["3"]["device_class"] == "server"
    assert snap["1"]["duplicates"] == ["sw-01 dup"] and snap["3"]["duplicates"] == []
    assert snap["1"]["inventory"] == {} and snap["1"]["sysdescr"] == CISCO_2960_12
    assert len(snap["1"]["items"]) == 1 and len(snap["3"]["triggers"]) == 1


def test_scheduler_off_by_default_and_registers_with_cron(monkeypatch):
    from backend.baseline import scheduler
    monkeypatch.delenv("RST_BASELINE_CRON", raising=False)
    assert scheduler.reload() is False
    monkeypatch.setenv("RST_BASELINE_CRON", "0 3 * * *")
    assert scheduler.reload() is True
    assert scheduler.get_scheduler().get_job(scheduler.JOB_ID) is not None
    monkeypatch.setenv("RST_BASELINE_CRON", "not a cron")
    assert scheduler.reload() is False
    assert scheduler.get_scheduler().get_job(scheduler.JOB_ID) is None


def test_router_lifespan_runs_inside_app_lifespan(tmp_path, monkeypatch):
    """main.py only adds include_router; init + scheduler registration ride on the router lifespan."""
    from contextlib import asynccontextmanager

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend import baseline_routes
    from backend.baseline import store
    calls = []
    monkeypatch.setattr(baseline_routes.scheduler, "reload", lambda: calls.append("reload"))
    monkeypatch.setenv("RST_BASELINE_DB", str(tmp_path / "b.db"))
    monkeypatch.setattr(store, "_init_done", False)

    @asynccontextmanager
    async def app_lifespan(_app):
        calls.append("app")
        yield

    app = FastAPI(lifespan=app_lifespan)
    app.include_router(baseline_routes.router)
    with TestClient(app) as c:
        assert calls == ["app", "reload"]
        assert c.get("/api/baseline/summary").json() == {"run": None}
        assert c.get("/api/baseline/rules").json()["count"] == len(rules.BUNDLED_RULES)
