# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Network-ops report sections: pure math + aggregation over a fake Zabbix RPC."""

import pytest

from backend import report_agg, report_render, reports


class FakeZabbix:
    def __init__(self, handlers):
        self.handlers = handlers
        self.calls = []

    async def call(self, method, params=None):
        self.calls.append((method, params))
        h = self.handlers[method]
        return h(params) if callable(h) else h


# ── pure helpers ──────────────────────────────────────────────────────────


def test_percentile_nearest_rank():
    assert report_agg.percentile([], 95) is None
    assert report_agg.percentile(list(range(1, 101)), 95) == 95
    assert report_agg.percentile([5], 95) == 5


def test_timeleft_linear():
    # +1 %/hour from 50% at t=0 → 100% at t=50h; asked at t=10h → 40h left.
    pts = [(h * 3600, 50 + h) for h in range(11)]
    assert report_agg.timeleft(pts, 100, now=10 * 3600) == pytest.approx(40 * 3600)
    assert report_agg.timeleft([(0, 60), (3600, 50)], 100, now=3600) is None  # falling
    assert report_agg.timeleft([(0, 120), (3600, 130)], 100, now=3600) == 0.0  # already over


def test_interface_id_pairs_snmp_and_agent_keys():
    assert report_agg.interface_id("net.if.in[ifHCInOctets.3]") == ("in", "3")
    assert report_agg.interface_id("net.if.speed[ifHighSpeed.3]") == ("speed", "3")
    assert report_agg.interface_id('net.if.out["eth0",bytes]') == ("out", "eth0")
    assert report_agg.interface_id("system.cpu.util") is None


def test_problem_stats_mtta_mttr_and_tops():
    events = [
        {"eventid": "1", "clock": 1000, "r_eventid": "11", "objectid": "t1", "name": "Link down",
         "severity": "4", "hosts": [{"hostid": "h1", "name": "sw1"}],
         "acknowledges": [{"clock": 1100, "action": "6"}, {"clock": 1050, "action": "4"}]},
        {"eventid": "2", "clock": 2000, "r_eventid": "0", "objectid": "t1", "name": "Link down",
         "severity": "4", "hosts": [{"hostid": "h1", "name": "sw1"}], "acknowledges": []},
        {"eventid": "3", "clock": 3000, "r_eventid": "13", "objectid": "t2", "name": "High CPU",
         "severity": "2", "hosts": [{"hostid": "h2", "name": "rt1"}],
         "acknowledges": [{"clock": 3300, "action": "2"}]},
    ]
    s = report_agg.problem_stats(events, {"11": 1600, "13": 3200})
    assert (s["total"], s["resolved"], s["open"], s["acknowledged"]) == (3, 2, 1, 2)
    assert s["mtta_s"] == 200  # (100 + 300) / 2 — message-only ack (action 4) ignored
    assert s["mttr_s"] == 400  # (600 + 200) / 2
    assert s["top_triggers"][0] == {"triggerid": "t1", "name": "Link down", "severity": "严重", "count": 2}
    assert s["top_hosts"][0]["host"] == "sw1"


def test_sli_rollup_sums_periods():
    getsli = {"serviceids": [7], "sli": [
        [{"uptime": 900, "downtime": 100, "excluded_downtimes": [{"name": "mw", "period_from": 1, "period_to": 2}]}],
        [{"uptime": 1000, "downtime": 0, "excluded_downtimes": []}],
    ]}
    rows = report_agg.sli_rollup(getsli, {"7": "Core WAN"}, slo=99.9)
    assert rows[0]["sli"] == 95.0 and rows[0]["downtime_s"] == 100
    assert rows[0]["slo_met"] is False and len(rows[0]["excluded_downtimes"]) == 1


# ── aggregation over fake RPC ─────────────────────────────────────────────


def _link_fake():
    items = [
        {"itemid": "1", "key_": "net.if.in[ifHCInOctets.3]", "name": "Gi0/3: in", "hostid": "h1",
         "hosts": [{"hostid": "h1", "name": "sw1"}]},
        {"itemid": "2", "key_": "net.if.out[ifHCOutOctets.3]", "name": "Gi0/3: out", "hostid": "h1",
         "hosts": [{"hostid": "h1", "name": "sw1"}]},
        {"itemid": "3", "key_": "net.if.speed[ifHighSpeed.3]", "name": "speed", "hostid": "h1",
         "lastvalue": "1000000000", "hosts": [{"hostid": "h1", "name": "sw1"}]},
        {"itemid": "4", "key_": "net.if.in[ifHCInOctets.4]", "name": "Gi0/4: in", "hostid": "h1",
         "hosts": [{"hostid": "h1", "name": "sw1"}]},
        {"itemid": "5", "key_": "net.if.speed[ifHighSpeed.4]", "name": "speed", "hostid": "h1",
         "lastvalue": "1000000000", "hosts": [{"hostid": "h1", "name": "sw1"}]},
    ]
    end = 100 * 3600
    trends = []
    for h in range(100):
        trends.append({"itemid": "1", "clock": h * 3600, "value_avg": 5e8 + h * 4e6})  # rising 0.4%/h
        trends.append({"itemid": "2", "clock": h * 3600, "value_avg": 1e8})
        trends.append({"itemid": "4", "clock": h * 3600, "value_avg": 1e7})
    return FakeZabbix({
        "item.get": items,
        "trend.get": lambda p: [t for t in trends if t["itemid"] in p["itemids"]],
    }), end


async def test_link_capacity_p95_busy_and_forecast():
    cli, end = _link_fake()
    res = await report_agg.link_capacity(cli, 0, end)
    assert res["degraded"] is None and res["total"] == 2
    top = res["top"][0]
    assert top["interface"] == "3" and top["host"] == "sw1"
    assert top["util_pct"] == pytest.approx(87.6, abs=0.5)  # P95 of 50%..89.6%
    assert [x["interface"] for x in res["busy"]] == ["3"]
    # Fit hits 90% at t=end, +0.4%/h → 25h to full.
    assert res["forecast"][0]["interface"] == "3"
    assert res["forecast"][0]["days_left"] == pytest.approx(25 / 24, abs=0.05)
    assert res["top"][1]["util_pct"] == 1.0


async def test_source_failure_degrades_not_raises():
    class Dead:
        async def call(self, method, params=None):
            raise ConnectionError("zabbix down")

    res = await report_agg.problems(Dead(), 0, 10)
    assert res["degraded"] == "zabbix down" and res["total"] == 0


async def test_availability_from_icmpping_trends():
    cli = FakeZabbix({
        "item.get": [{"itemid": "9", "hostid": "h1", "hosts": [{"name": "sw1"}]}],
        "trend.get": [{"itemid": "9", "clock": 0, "value_avg": 1, "num": 60},
                      {"itemid": "9", "clock": 3600, "value_avg": 0.5, "num": 60}],
    })
    res = await report_agg.availability(cli, 0, 7200)
    assert res["avg_pct"] == 75.0 and res["worst"][0]["host"] == "sw1"


async def test_generate_assembles_network_report(monkeypatch):
    cli, _ = _link_fake()
    cli.handlers.update({
        "event.get": [],
        "sla.get": [{"slaid": "1", "name": "WAN", "slo": "99.9"}],
        "sla.getsli": {"serviceids": ["7"], "sli": [[{"uptime": 10, "downtime": 0}]], "periods": []},
        "service.get": [{"serviceid": "7", "name": "Core WAN"}],
    })
    monkeypatch.setattr(reports, "get_client", lambda: cli)

    async def fake_summary(a, b):
        return reports._empty_summary()

    monkeypatch.setattr(reports.audit_store, "summarize", fake_summary)
    rep = await reports.generate("monthly")
    md = rep["markdown"]
    for heading in ("链路容量", "容量预测", "故障统计", "可用性", "SLA 可用性", "AI 用量"):
        assert heading in md
    assert "Core WAN" in md
    assert rep["summary"]["total"] == 0  # UI contract: summary is still the audit summary
    assert rep["network"]["sla"]["slas"][0]["services"][0]["slo_met"] is True

    daily = await reports.generate("daily")
    assert daily["network"]["sla"] is None and "SLA 可用性" not in daily["markdown"]


def test_render_degraded_banner():
    ctx = {
        "label": "过去 24 小时", "generated_at": "t", "start_at": "a", "end_at": "b",
        "links": report_agg.empty_links("timeout"), "problems": report_agg.empty_problems(),
        "availability": report_agg.empty_availability(), "sla": None,
        "audit": reports._empty_summary(), "providers": [],
    }
    md = report_render.assemble_markdown(ctx)
    assert "本报告数据不完整" in md and "链路容量：timeout" in md
