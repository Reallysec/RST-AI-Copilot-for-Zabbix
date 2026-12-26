# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Change signals (plan A) over mocked Zabbix RPC + the repeat-ask retirement rule."""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import change_signals as cs
from backend import index_whitelist
from backend import zabbix_client as zc
from fake_zabbix import FakeZabbix

H = [{"hostid": "10", "name": "core-sw1"}]
SINCE = 1_000_000


def _item(itemid, key, vt, **kw):
    return {"itemid": itemid, "hostid": "10", "key_": key, "name": key, "value_type": str(vt), "hosts": H, **kw}


UPTIME = _item("1", "system.net.uptime[sysUpTime.0]", 3)
DESCR = _item("2", "system.descr[sysDescr.0]", 1)
IFACE = _item("3", "net.if.status[ifOperStatus.1]", 3)
CCM = _item("4", "cisco.cfg.running", 3, snmp_oid="1.3.6.1.4.1.9.9.43.1.1.1.0")
TRAP = _item("5", "snmptrap[hwCfgChgNotify]", 2)

HISTORY = {
    "1": [(SINCE - 100, "500000"), (SINCE + 60, "40"), (SINCE + 120, "100")],
    "2": [(SINCE - 3600, "Huawei VRP V200R019"), (SINCE + 300, "Huawei VRP V200R021")],
    "3": [(SINCE + 10, "1"), (SINCE + 20, "2"), (SINCE + 30, "1"), (SINCE + 40, "2")],
    "4": [(SINCE - 50, "1000"), (SINCE + 500, "2000")],
    "5": [(SINCE - 10, "old trap"), (SINCE + 700, "hwCfgChgNotify user=admin")],
}


def test_classify():
    assert cs.classify(UPTIME) == "uptime" and cs.classify(DESCR) == "text"
    assert cs.classify(IFACE) == "iface" and cs.classify(CCM) == "cfg_counter" and cs.classify(TRAP) == "cfg_trap"
    assert cs.classify(_item("9", "system.descr", 3)) is None  # numeric descr carries nothing
    assert cs.classify(_item("9", "net.if.in[x]", 3)) is None


@pytest.mark.parametrize("key,oid,want", [
    # Huawei config-change traps, resolved against HUAWEI-CONFIG-MAN-MIB / HUAWEI-DATASYNC-MIB
    (r'snmptrap["1\.3\.6\.1\.4\.1\.2011\.6\.10\.2\.1"]', "", "cfg_trap"),   # hwCfgManEventlog, regex-escaped
    ("snmptrap[.1.3.6.1.4.1.2011.5.25.191.3.1]", "", "cfg_trap"),               # hwCfgChgNotify
    ("snmptrap[hwCfgManEventlog]", "", "cfg_trap"),
    ("snmptrap[1.3.6.1.4.1.2011.6.10.2.12]", "", None),                         # inconsistency trap, not a change
    # CISCO-CONFIG-MAN-MIB: only Running/StartupLastChanged are change counters
    ("cisco.cfg.startup", ".1.3.6.1.4.1.9.9.43.1.1.3.0", "cfg_counter"),
    ("cisco.cfg.bumped", "1.3.6.1.4.1.9.9.43.1.1.5.0", None),                  # ccmHistoryEventEntriesBumped
])
def test_classify_vendor_config_oids(key, oid, want):
    assert cs.classify(_item("9", key, 3, snmp_oid=oid)) == want


@pytest.mark.parametrize("item,kind,detail", [
    (UPTIME, "reboot", {"uptime_after_s": 40.0}),
    (DESCR, "firmware_change", {"after": "Huawei VRP V200R021"}),
    (IFACE, "interface_flap", {"transitions": 3, "flapping": True}),
    (CCM, "config_change", {"after": "2000"}),
    (TRAP, "config_change", {"message": "hwCfgChgNotify user=admin"}),
])
def test_detect(item, kind, detail):
    sigs = cs.detect(item, HISTORY[item["itemid"]], SINCE)
    assert len(sigs) == 1 and sigs[0]["kind"] == kind and sigs[0]["host"] == "core-sw1"
    for k, v in detail.items():
        assert sigs[0]["detail"][k] == v


def test_detect_ignores_baseline_wrap_and_reset():
    # change before the window is baseline only
    assert cs.detect(DESCR, [(SINCE - 20, "a"), (SINCE - 10, "b")], SINCE) == []
    # 32-bit sysUpTime wrap is not a reboot
    assert cs.detect(UPTIME, [(SINCE + 1, "42940000"), (SINCE + 2, "5")], SINCE) == []
    # ccm counter dropping = the reboot reset it, not a config change
    assert cs.detect(CCM, [(SINCE + 1, "2000"), (SINCE + 2, "10")], SINCE) == []


def _fake():
    items = [UPTIME, DESCR, IFACE, CCM, TRAP]

    def item_get(p):
        s = p["search"]
        if "snmp_oid" in s:
            return [i for i in items if s["snmp_oid"] in i.get("snmp_oid", "")]
        return [i for i in items if s["key_"].lower() in i["key_"].lower()]

    def history_get(p):
        rows = [{"itemid": iid, "clock": str(c), "value": v}
                for iid in p["itemids"] for c, v in HISTORY[iid] if p["time_from"] <= c <= p["time_till"]]
        return sorted(rows, key=lambda r: -int(r["clock"]))[:p["limit"]]

    def event_get(p):
        assert p["evaltype"] == 2 and {t["tag"] for t in p["tags"]} == {"config_change", "change"}
        return [{"eventid": "77", "name": "Config changed", "clock": str(SINCE + 900), "hosts": H,
                 "tags": [{"tag": "config_change", "value": ""}]}]

    return FakeZabbix({"item.get": item_get, "history.get": history_get, "event.get": event_get,
                       "host.get": [{"hostid": "10", "hostgroups": [{"name": "Core"}]}],
                       "hostgroup.get": [{"groupid": "2", "name": "Core"}]})


async def test_collect_all_kinds_newest_first():
    fake = _fake()
    out = await cs.collect({"hostids": ["10"]}, SINCE, SINCE + 3600, fake)
    assert out["counts"] == {"reboot": 1, "firmware_change": 1, "interface_flap": 1, "config_change": 3}
    clocks = [s["clock"] for s in out["signals"]]
    assert clocks == sorted(clocks, reverse=True) and out["signals"][0]["source"] == "trigger_tag"
    # text baseline: history reaches back one lookback before the window
    assert all(p["time_from"] == SINCE - cs.TEXT_LOOKBACK_S for p in fake.params_of("history.get"))
    # read only
    assert {m for m, _ in fake.calls} <= {"item.get", "history.get", "event.get"}


async def test_safe_collect_never_raises():
    out = await cs.safe_collect({"hostids": ["10"]}, SINCE, SINCE + 1, FakeZabbix({"item.get": RuntimeError("down")}))
    assert out["signals"] == [] and "down" in out["error"]


@pytest.fixture
def api(monkeypatch):
    fake = _fake()
    monkeypatch.setattr(zc, "get_client", lambda: fake)
    zc.invalidate_mapping_cache()
    app = FastAPI()
    app.include_router(cs.router)
    return TestClient(app), fake


def test_route_by_host_and_group(api):
    client, _ = api
    r = client.get("/api/changes", params={"hostid": "10", "since": SINCE, "until": SINCE + 3600})
    assert r.status_code == 200 and r.json()["total"] == 6
    r = client.get("/api/changes", params={"group": "Core", "since": SINCE, "until": SINCE + 3600})
    assert r.status_code == 200 and r.json()["group"] == "Core"
    assert client.get("/api/changes").status_code == 400
    assert client.get("/api/changes", params={"hostid": "1;drop"}).status_code == 400


def test_route_respects_whitelist(api, monkeypatch):
    client, _ = api
    monkeypatch.setattr(index_whitelist, "get", lambda: index_whitelist.IndexWhitelist(["Edge*"]))
    assert client.get("/api/changes", params={"hostid": "10"}).status_code == 403
    assert client.get("/api/changes", params={"group": "Core"}).status_code == 403


# ── repeat-ask retirement (main.py) ─────────────────────────────────────────

@pytest.fixture
def main_mod(monkeypatch):
    from backend import main
    retired = []

    async def reject(q, index, owner, reason):
        retired.append(q)
        return 1

    monkeypatch.setattr(main.solutions, "reject_by_question", reject)
    main._recent_asks.clear()
    main.retired = retired
    return main


async def test_repeat_ask_after_failed_answer_retires(main_mod):
    m = main_mod
    await m._flag_repeat_ask("哪些接口错包最多", "Core", "a", now=100)
    await m._flag_repeat_ask("最近哪些接口错包多", "Core", "a", now=160)
    assert m.retired == ["哪些接口错包最多"]


async def test_repeat_ask_after_working_answer_keeps_example(main_mod):
    m = main_mod
    await m._flag_repeat_ask("哪些接口错包最多", "Core", "a", now=100)
    m._note_outcome("哪些接口错包最多", "Core", "a", ok=True)
    await m._flag_repeat_ask("最近哪些接口错包多", "Core", "a", now=160)
    assert m.retired == []


async def test_repeat_ask_after_thumbs_down_retires(main_mod):
    m = main_mod
    await m._flag_repeat_ask("哪些接口错包最多", "Core", "a", now=100)
    m._note_outcome("哪些接口错包最多", "Core", "a", ok=True)
    m._note_outcome("哪些接口错包最多", "Core", "a", thumbs_down=True)
    await m._flag_repeat_ask("最近哪些接口错包多", "Core", "a", now=160)
    assert m.retired == ["哪些接口错包最多"]


async def test_repeat_ask_outside_window_or_other_owner_ignored(main_mod):
    m = main_mod
    await m._flag_repeat_ask("哪些接口错包最多", "Core", "a", now=100)
    await m._flag_repeat_ask("最近哪些接口错包多", "Core", "b", now=160)
    await m._flag_repeat_ask("最近哪些接口错包多", "Core", "a", now=100 + m._REPEAT_WINDOW_S + 1)
    assert m.retired == []


async def test_reboot_from_lastvalue_when_history_misses_it():
    up = {**UPTIME, "lastvalue": "300", "lastclock": str(SINCE + 1000)}
    fake = FakeZabbix({"item.get": lambda p: [up] if "uptime" in p["search"].get("key_", "") else [],
                       "history.get": [], "event.get": []})
    out = await cs.collect({"hostids": ["10"]}, SINCE, SINCE + 3600, fake)
    assert out["counts"] == {"reboot": 1} and out["signals"][0]["clock"] == SINCE + 700
    # booted before the window: nothing
    up["lastvalue"] = "5000"
    assert (await cs.collect({"hostids": ["10"]}, SINCE, SINCE + 3600, fake))["total"] == 0
