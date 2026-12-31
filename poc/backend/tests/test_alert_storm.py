# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Alert summaries: default severity floor, one summary per storm incident,
webhook alerts outside the host-group whitelist dropped and counted."""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import alerts_routes, correlation, index_whitelist
from backend.alerts import ingest, store
from backend.alerts import summarize as summ
from fake_zabbix import FakeZabbix


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_ALERTS_DB", str(tmp_path / "alerts.db"))
    monkeypatch.setenv("RST_ALERT_SUMMARY", "1")
    monkeypatch.delenv("RST_ALERT_SUMMARY_MIN_SEVERITY", raising=False)
    monkeypatch.delenv("RST_INDEX_WHITELIST", raising=False)
    monkeypatch.delenv("RST_ALERT_INGEST_GROUPS", raising=False)
    monkeypatch.setattr(store, "_init_done", False)
    monkeypatch.setattr(ingest, "_recent_storms", {})
    monkeypatch.setitem(ingest._whitelist_dropped, "total", 0)


@pytest.fixture
def llm(monkeypatch):
    calls = []

    async def chat(**kw):
        calls.append(kw["messages"][0]["content"])
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="核心交换机宕机"))]), None

    monkeypatch.setattr(summ, "get_router", lambda: SimpleNamespace(chat_completion=chat))
    return calls


def zev(eventid, host, hostid, sev="4"):
    return {"eventid": str(eventid), "objectid": str(500 + eventid), "name": f"{host}: ICMP down",
            "severity": sev, "clock": str(int(time.time())), "value": "1", "r_eventid": "0",
            "hosts": [{"hostid": hostid, "name": host}]}


@pytest.mark.parametrize("sev,expected", [("1", False), ("2", True), ("4", True)])
def test_default_floor_is_warning(sev, expected):
    assert summ.min_severity_ok(int(sev)) is expected


async def test_info_alert_gets_no_summary(llm):
    a = store.normalize(zev(1, "sw", "10", sev="1"))
    assert await summ.summarize(a) == "" and llm == []


@pytest.mark.parametrize("kind", ["alert", "incident"])
@pytest.mark.parametrize("content,choice,logged", [
    (None, {"finish_reason": "length"}, ["alert_summary_empty: finish_reason=length"]),
    (None, {}, ["alert_summary_empty: finish_reason=None"]),
    ("核心交换机宕", {"finish_reason": "length"}, ["alert_summary_truncated: finish_reason=length"]),
    ("核心交换机宕机", {"finish_reason": "stop"}, []),
    ("核心交换机宕机", {}, []),
])
async def test_empty_or_cut_summary_is_logged(monkeypatch, caplog, kind, content, choice, logged):
    seen = {}

    async def chat(**kw):
        seen.update(kw)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content), **choice)]), None

    monkeypatch.setattr(summ, "get_router", lambda: SimpleNamespace(chat_completion=chat))
    a = store.normalize(zev(1, "core", "1"))
    with caplog.at_level("WARNING", logger="rst.alerts.summarize"):
        got = await (summ.summarize(a) if kind == "alert" else summ.summarize_incident({}, [a]))
    assert got == (content or "")
    # room for a model that thinks regardless, and an explicit "don't think"
    assert seen["max_tokens"] >= 4096 and seen["reasoning"] == "none"
    assert [r.getMessage() for r in caplog.records] == logged


async def test_storm_is_summarised_once_per_incident(monkeypatch, llm):
    events = [zev(1, "core", "1"), zev(2, "acc-a", "2"), zev(3, "acc-b", "3"), zev(4, "lonely", "9")]

    async def correlate(evs):
        assert {e["eventid"] for e in evs} == {"1", "2", "3", "4"}
        return [{"incident_id": "inc-1", "basis": "dependency", "eventids": ["1", "2", "3"],
                 "root": {"hostid": "1", "host": "core", "problems": ["core: ICMP down"]},
                 "symptom_hosts": ["acc-a", "acc-b"], "symptom_hostids": ["2", "3"], "hosts_affected": 3}]

    monkeypatch.setattr(correlation, "correlate_events", correlate)
    fake = FakeZabbix({"event.get": lambda p: [] if "eventids" in p or p.get("eventid_from") else events})
    monkeypatch.setattr(ingest, "get_client", lambda: fake)

    assert await ingest.tick() == 4
    # one call for the incident, one for the host outside it — not four
    assert len(llm) == 2 and sum("告警风暴" in c for c in llm) == 1
    for aid in ("zbx-1", "zbx-2", "zbx-3"):
        assert (await store.get_alert(aid))["summary"] == "核心交换机宕机"

    # The same storm trickling in through the webhook reuses the incident summary.
    later = store.normalize({"event_id": "5", "event_value": "1", "event_name": "acc-a: port down",
                             "event_nseverity": "4", "host_name": "acc-a", "host_id": "2"}, origin="webhook")
    shared = await ingest.storm_summaries([later])
    assert shared == {"zbx-5": "核心交换机宕机"} and len(llm) == 2


async def test_no_storm_logic_when_summaries_off(monkeypatch, llm):
    monkeypatch.setenv("RST_ALERT_SUMMARY", "0")

    async def boom(_evs):
        raise AssertionError("must not correlate")

    monkeypatch.setattr(correlation, "correlate_events", boom)
    assert await ingest.storm_summaries([store.normalize(zev(1, "a", "1")), store.normalize(zev(2, "b", "2"))]) == {}


def test_webhook_drops_alerts_outside_whitelist(monkeypatch):
    monkeypatch.setenv("RST_ALERT_SUMMARY", "0")
    monkeypatch.setenv("RST_ALERT_WEBHOOK_SECRET", "s")
    monkeypatch.setattr(index_whitelist, "get", lambda: index_whitelist.IndexWhitelist(["Network*"]))
    groups = {"10": "Network/Core", "20": "Servers"}
    fake = FakeZabbix({"host.get": lambda p: [
        {"hostid": h, "hostgroups": [{"name": groups[h]}]} for h in p["hostids"] if h in groups]})
    from backend import zabbix_client as zc
    monkeypatch.setattr(zc, "get_client", lambda: fake)
    app = FastAPI()
    app.include_router(alerts_routes.router)
    c = TestClient(app)
    body = [{"event_id": eid, "event_value": "1", "host_id": hid, "host_name": f"h{hid}", "trigger_id": "5"}
            for eid, hid in (("1", "10"), ("2", "20"), ("3", ""))]
    r = c.post("/api/alerts/ingest", headers={"X-RST-Alert-Token": "s"}, json={"alerts": body}).json()
    assert r["ingested"] == 1 and r["dropped_not_whitelisted"] == 2
    assert c.get("/api/alerts/ingest/status").json()["whitelist_dropped"] == 2
