# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Alert-storm correlation with synthetic problem sets."""

from backend import correlation
from fake_zabbix import FakeZabbix

T0 = 1_760_000_000


def ev(eventid, host, hostid, trig, clock, sev=4, name=None):
    return {"eventid": str(eventid), "objectid": str(trig), "name": name or f"{host} problem",
            "severity": str(sev), "clock": str(clock), "hosts": [{"hostid": str(hostid), "name": host}]}


def core_storm(n=200):
    events = [ev(1, "core-sw-01", 100, 9000, T0, sev=5, name="core-sw-01: ICMP 不可达")]
    deps = {}
    for i in range(n):
        tid = 10000 + i
        events.append(ev(2 + i, f"srv-{i:03d}", 1000 + i, tid, T0 + 5 + i % 60, sev=4,
                         name=f"srv-{i:03d}: Zabbix agent 不可用"))
        deps[str(tid)] = ["9000"]
    return events, deps


def test_core_switch_storm_collapses_to_one_incident_with_root():
    events, deps = core_storm()
    incidents = correlation.correlate(events, trigger_deps=deps, window_s=600)
    assert len(incidents) == 1
    inc = incidents[0]
    assert inc["basis"] == "dependency"
    assert inc["root"]["host"] == "core-sw-01"
    assert inc["root"]["severity"] == "critical"
    assert inc["hosts_affected"] == 201
    assert inc["event_count"] == 201
    assert inc["blast_radius"]["hosts"] == 201
    assert len(inc["symptom_hosts"]) == 200 and "core-sw-01" not in inc["symptom_hosts"]


def test_older_unrelated_problem_on_root_does_not_break_the_storm():
    # Found live: core-sw-01 had an interface-error problem open 40 min before it
    # went down. Proximity must use the clocks of the linked events, not the
    # host's earliest problem, or the storm never correlates.
    events, deps = core_storm(n=4)
    events.append(ev(99, "core-sw-01", 100, 9001, T0 - 2400, sev=2, name="core-sw-01: Gi0/1 errors"))
    neighbours = {str(1000 + i): ["core-sw-01"] for i in range(4)}
    for kw in ({"trigger_deps": deps}, {"neighbours": neighbours}):
        incidents = correlation.correlate(events, window_s=600, **kw)
        assert len(incidents) == 1, kw
        assert incidents[0]["root"]["host"] == "core-sw-01"
        assert incidents[0]["hosts_affected"] == 5


def test_dependency_root_is_upstream_most_in_a_chain():
    # core <- dist <- 3 access hosts: root must be core, not the busier dist.
    events = [ev(1, "core", 1, 1, T0 + 30), ev(2, "dist", 2, 2, T0)]
    deps = {"2": ["1"]}
    for i in range(3):
        events.append(ev(10 + i, f"acc{i}", 10 + i, 10 + i, T0 + 40))
        deps[str(10 + i)] = ["2"]
    [inc] = correlation.correlate(events, trigger_deps=deps)
    assert inc["root"]["host"] == "core"
    assert inc["hosts_affected"] == 5


def test_master_trigger_known_only_via_trigger_hosts():
    events = [ev(1, "core", 1, 1, T0), ev(2, "a", 2, 2, T0 + 10)]
    # trigger 2 depends on trigger 77 (a second trigger on host "core").
    [inc] = correlation.correlate(events, trigger_deps={"2": ["77"]},
                                  trigger_hosts={"77": {"hostid": "1", "name": "core"}})
    assert inc["root"]["host"] == "core"


def test_dependency_skips_a_quiet_middle_switch():
    # server ICMP (2) -> access-switch ICMP (50, no problem) -> core ICMP (60, no problem);
    # the core's only problem is an interface trigger. The chain still reaches the core.
    events = [ev(1, "core", 1, 1, T0), ev(2, "srv", 2, 2, T0 + 30)]
    deps = {"2": ["50"], "50": ["60"]}
    hosts = {"50": {"hostid": "5", "name": "access"}, "60": {"hostid": "1", "name": "core"}}
    [inc] = correlation.correlate(events, trigger_deps=deps, trigger_hosts=hosts)
    assert inc["basis"] == "dependency" and inc["root"]["host"] == "core"


def test_late_symptom_joins_a_still_open_upstream_problem():
    # Core interface problem opens at T0 and stays open; the access switch only starts
    # losing pings 12 minutes later, beyond the 10-minute window.
    core = {**ev(1, "core", 1, 1, T0), "r_eventid": "0"}
    late = ev(2, "access", 2, 2, T0 + 720)
    deps, hosts = {"2": ["60"]}, {"60": {"hostid": "1", "name": "core"}}
    [inc] = correlation.correlate([core, late], trigger_deps=deps, trigger_hosts=hosts)
    assert inc["root"]["host"] == "core"
    # Same timing, but the core problem had recovered: not one fault.
    closed = {**core, "r_eventid": "99"}
    assert correlation.correlate([closed, late], trigger_deps=deps, trigger_hosts=hosts) == []


def test_lldp_hub_is_root_and_unaffected_neighbours_are_at_risk():
    events = [ev(1, "core", 1, 1, T0 + 20)] + [ev(10 + i, f"acc{i}", 10 + i, 10 + i, T0 + i) for i in range(3)]
    neighbours = {"1": ["acc0.corp.local", "ACC1", "acc2", "acc9"]}
    [inc] = correlation.correlate(events, neighbours=neighbours)
    assert inc["basis"] == "lldp"
    assert inc["root"]["host"] == "core"
    assert inc["blast_radius"]["at_risk_neighbours"] == ["acc9"]


def test_group_burst_without_topology():
    events = [ev(i, f"h{i}", i, i, T0 + i * 10) for i in range(1, 8)]
    info = {str(i): {"host": f"h{i}", "groups": ["Site-A"]} for i in range(1, 8)}
    [inc] = correlation.correlate(events, host_info=info, min_storm_hosts=5)
    assert inc["basis"] == "group"
    assert inc["root"]["host"] == "h1"  # first to fail
    assert inc["blast_radius"]["host_groups"] == ["Site-A"]


def test_small_or_unrelated_sets_stay_uncorrelated():
    events = [ev(i, f"h{i}", i, i, T0 + i) for i in range(1, 4)]
    info = {str(i): {"groups": ["Site-A"]} for i in range(1, 4)}
    assert correlation.correlate(events, host_info=info, min_storm_hosts=5) == []
    # dependency exists but problems are 2h apart → not one incident
    far = [ev(1, "core", 1, 1, T0), ev(2, "a", 2, 2, T0 + 7200)]
    assert correlation.correlate(far, trigger_deps={"2": ["1"]}, window_s=600) == []


async def test_fetch_context_reads_deps_groups_and_neighbours(monkeypatch):
    events = [ev(1, "core", 1, 1, T0), ev(2, "a", 2, 2, T0 + 5)]

    # 2 (host a) -> 77 (quiet host m) -> 88 (host core): fetched one level at a time.
    def triggers(p):
        rows = {"1": {"triggerid": "1", "dependencies": []},
                "2": {"triggerid": "2", "dependencies": [{"triggerid": "77"}]},
                "77": {"triggerid": "77", "dependencies": [{"triggerid": "88"}], "hosts": [{"hostid": "9", "name": "m"}]},
                "88": {"triggerid": "88", "dependencies": [], "hosts": [{"hostid": "1", "name": "core"}]}}
        return [rows[t] for t in p["triggerids"]]

    def items(p):
        if p["search"]["key_"] == "lldp":
            return [{"hostid": "1", "key_": "lldp.rem.sysname[1]", "lastvalue": "a"},
                    {"hostid": "1", "key_": "lldp.rem.port[1]", "lastvalue": "Gi0/1"},
                    {"hostid": "1", "key_": "lldp.rem.count", "lastvalue": "3"}]
        return []

    fake = FakeZabbix({
        "trigger.get": triggers,
        "host.get": [{"hostid": "1", "host": "core", "hostgroups": [{"name": "Core"}]},
                     {"hostid": "2", "host": "a", "hostgroups": [{"name": "Access"}]}],
        "item.get": items,
    })
    monkeypatch.setattr(correlation, "get_client", lambda: fake)
    ctx = await correlation.fetch_context(events)
    assert ctx["trigger_deps"]["2"] == ["77"]
    assert ctx["trigger_hosts"]["88"]["hostid"] == "1" and ctx["trigger_deps"]["77"] == ["88"]
    assert ctx["neighbours"] == {"1": ["a"]}
    assert ctx["host_info"]["1"]["groups"] == ["Core"]
    [inc] = correlation.correlate(events, **ctx)
    assert inc["root"]["host"] == "core" and inc["basis"] == "dependency"


async def test_correlate_events_never_raises(monkeypatch):
    fake = FakeZabbix({"trigger.get": RuntimeError("boom"), "host.get": RuntimeError("x"),
                       "item.get": RuntimeError("y")})
    monkeypatch.setattr(correlation, "get_client", lambda: fake)
    assert await correlation.correlate_events([ev(1, "a", 1, 1, T0), ev(2, "b", 2, 2, T0)]) == []
    monkeypatch.setenv("RST_CORRELATION", "0")
    assert await correlation.correlate_events(core_storm()[0]) == []


async def test_fetch_context_drops_hosts_outside_whitelist(monkeypatch):
    # Caller-supplied alerts must not pull groups / LLDP values / deps for
    # hosts outside RST_INDEX_WHITELIST.
    from backend import index_whitelist
    monkeypatch.setenv("RST_INDEX_WHITELIST", "Network*")
    monkeypatch.setattr(index_whitelist, "get", index_whitelist.from_env)
    events = [ev(1, "core", 1, 1, T0), ev(2, "secret", 2, 2, T0 + 5)]
    fake = FakeZabbix({
        "host.get": [{"hostid": "1", "host": "core", "hostgroups": [{"name": "Network-core"}, {"name": "HR"}]},
                     {"hostid": "2", "host": "secret", "hostgroups": [{"name": "HR"}]}],
        "trigger.get": lambda p: [{"triggerid": t, "dependencies": []} for t in p["triggerids"]],
        "item.get": lambda p: [{"hostid": h, "key_": "lldp.rem.sysname[1]", "lastvalue": "x"}
                               for h in p["hostids"]],
    })
    monkeypatch.setattr(correlation, "get_client", lambda: fake)
    ctx = await correlation.fetch_context(events)
    assert ctx["host_info"] == {"1": {"host": "core", "groups": ["Network-core"]}}
    assert set(ctx["neighbours"]) == {"1"}
    assert all(p["triggerids"] == ["1"] for p in fake.params_of("trigger.get"))
