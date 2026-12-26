# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Triage folds a correlated alert storm into its root cluster; without
incidents it behaves as before."""

from backend import correlation, triage
from fake_zabbix import FakeZabbix
from test_correlation import core_storm


def _wrap(events):
    return [{"_id": e["eventid"], "_source": e} for e in events]


async def _no_rag(prompt, top_k=3):
    return prompt


async def test_storm_scores_only_root_and_reports_incident(monkeypatch):
    events, deps = core_storm(200)

    def triggers(p):
        if "selectDependencies" in p:
            return [{"triggerid": t, "dependencies": [{"triggerid": m} for m in deps.get(t, [])]}
                    for t in p["triggerids"]]
        return []

    fake = FakeZabbix({"trigger.get": triggers})
    monkeypatch.setattr(correlation, "get_client", lambda: fake)
    monkeypatch.setattr(triage, "augment_prompt", _no_rag)

    prepared = await triage.prepare(_wrap(events), max_alerts=500, max_clusters_to_llm=30)
    ctx = prepared["ctx"]
    assert [c["subject_value"] for c in ctx["to_score"]] == ["core-sw-01"]
    assert len(ctx["collapsed"]) == 200
    assert "告警风暴根因" in prepared["user"]

    root_cid = ctx["to_score"][0]["cluster_id"]
    llm = {"clusters": [{"cluster_id": root_cid, "severity": "critical", "priority_rank": 1,
                         "recommendation": "先恢复核心交换机"}]}
    result = triage.finalize(llm, ctx)
    assert result["total_clusters"] == 201
    assert result["scored_clusters"] == 1
    assert result["collapsed_clusters"] == 200
    [inc] = result["incidents"]
    assert inc["root"]["host"] == "core-sw-01"
    assert inc["root_cluster_ids"] == [root_cid]
    assert inc["collapsed_alerts"] == 200
    # the card shows the severity the queue shows for its root row, not Zabbix's level
    assert inc["severity"] == result["clusters"][0]["severity"] == "critical"
    assert result["clusters"][0]["is_root_cause"] is True
    assert result["clusters"][0]["symptom_hosts"] == 200


async def test_no_incidents_keeps_previous_behaviour(monkeypatch):
    async def none(_alerts):
        return []
    monkeypatch.setattr(correlation, "correlate_events", none)
    monkeypatch.setattr(triage, "augment_prompt", _no_rag)
    events, _ = core_storm(3)
    prepared = await triage.prepare(_wrap(events), max_alerts=100, max_clusters_to_llm=30)
    assert len(prepared["ctx"]["to_score"]) == 4
    assert "告警风暴" not in prepared["user"]
    result = triage.finalize({"clusters": []}, prepared["ctx"])
    assert result["incidents"] == [] and result["collapsed_clusters"] == 0
    assert result["scored_clusters"] == 4



import pytest  # noqa: E402


@pytest.fixture
def llm_down(monkeypatch):
    """main.app client with an LLM that always fails."""
    from fastapi.testclient import TestClient

    from backend import main
    from backend.llm_router import AllProvidersFailed

    async def boom(*_a, **_k):
        raise AllProvidersFailed("All 1 enabled providers failed. Last error: 401")

    monkeypatch.setattr(main, "triage_alerts", boom)
    return TestClient(main.app)


# Found live: with no working LLM key these answered 500 "... failed" while
# every other LLM endpoint says 503 + where to fix the provider.
# The incident report's half is in tests/ee/test_incident_report.py.
def test_llm_outage_maps_to_503(llm_down):
    r = llm_down.post("/api/triage/batch", json={"alerts": []})
    assert r.status_code == 503, r.text
    assert "/v2/ai-settings" in r.json()["detail"]


# Found live: with the LLM down the 告警收敛 page came back empty although
# correlation had already found the storm. Without a model the incidents and
# clusters must still show, unscored, flagged degraded.
async def test_llm_down_returns_unscored_incidents(monkeypatch):
    events, deps = core_storm(20)

    def triggers(p):
        if "selectDependencies" in p:
            return [{"triggerid": t, "dependencies": [{"triggerid": m} for m in deps.get(t, [])]}
                    for t in p["triggerids"]]
        return []

    monkeypatch.setattr(correlation, "get_client", lambda: FakeZabbix({"trigger.get": triggers}))
    monkeypatch.setattr(triage, "augment_prompt", _no_rag)

    class DownRouter:
        async def chat_completion(self, **_k):
            raise RuntimeError("All providers failed: 401 req-id abc123")

    monkeypatch.setattr(triage, "get_router", lambda: DownRouter())
    result = await triage.triage_alerts(_wrap(events), max_alerts=500)
    assert result["degraded"] is True and result["degraded_reason"] == "llm_unavailable"
    assert result["scored_clusters"] == 0
    [inc] = result["incidents"]
    assert inc["root"]["host"] == "core-sw-01" and inc["collapsed_alerts"] == 20
    top = result["clusters"][0]
    assert top["subject_value"] == "core-sw-01" and top["is_root_cause"] is True
    assert top["severity"] == "critical"  # from Zabbix severity 5, not "info"
    assert "abc123" not in str(result)


# Found live: a core switch down since yesterday vanished from a 60-minute
# triage window because only problems that *started* inside it were fetched.
async def test_fetch_includes_open_problems_started_before_window(monkeypatch):
    import time as _t
    now = int(_t.time())
    recent = {"eventid": "20", "objectid": "2", "name": "new", "severity": "3", "clock": str(now - 60),
              "hosts": [{"hostid": "1", "name": "a"}]}
    old = {"eventid": "10", "objectid": "1", "name": "core down", "severity": "5",
           "clock": str(now - 86400), "hosts": [{"hostid": "2", "name": "core"}]}

    def event_get(p):
        if "eventids" in p:
            assert "time_from" not in p and p["severities"] == [3, 5]
            return [old] if "10" in p["eventids"] else []
        return [recent]

    fake = FakeZabbix({"event.get": event_get,
                       "problem.get": [{"eventid": "10"}, {"eventid": "20"}]})
    monkeypatch.setattr(triage, "get_client", lambda: fake)

    async def gids(_index):
        return ["7"]
    monkeypatch.setattr(triage, "resolve_group_ids", gids)
    rows = await triage._fetch_alerts("Core", {"severities": [3, 5]}, 60, 100)
    assert [r["_id"] for r in rows] == ["20", "10"]
    [pg] = fake.params_of("problem.get")
    assert pg["groupids"] == ["7"] and pg["time_till"] <= now - 3600 + 5


def test_stream_llm_error_yields_degraded_done(monkeypatch):
    import json as _json
    from fastapi.testclient import TestClient
    import license_helpers
    from backend import llm, main

    async def err(*_a, **_k):
        yield {"type": "error", "message": "LLM streaming failed: 401 request id xyz"}

    async def none(_alerts):
        return []
    license_helpers.enterprise(monkeypatch)
    monkeypatch.setattr(llm, "stream_structured", err)
    monkeypatch.setattr(correlation, "correlate_events", none)
    monkeypatch.setattr(triage, "augment_prompt", _no_rag)
    events, _ = core_storm(2)
    r = TestClient(main.app).post("/api/triage/batch/stream", json={"alerts": _wrap(events)})
    frames = [_json.loads(x[6:]) for x in r.text.split("\n\n") if x.startswith("data: ")]
    done = frames[-1]
    assert done["type"] == "done" and done["result"]["degraded"] is True
    assert len(done["result"]["clusters"]) == 3 and "xyz" not in r.text


def test_root_ranks_first_and_model_severity_is_capped():
    def cluster(cid, host, sev):
        return {"cluster_id": cid, "rule_id": "r", "subject_field": "_host", "subject_value": host, "count": 1,
                "alert_ids": [cid], "first_seen": None, "last_seen": None, "_latest_src": {"severity": sev}}
    ctx = {"to_score": [cluster("noise", "bak-01", "1"), cluster("root", "core-sw-01", "2")],
           "total_clusters": 2, "truncated": False, "skipped": [], "total_alerts": 2,
           "incidents": [], "collapsed": [], "role": {}, "root_cids": {"inc": ["root"]}}
    llm = {"clusters": [{"cluster_id": "noise", "severity": "high", "priority_rank": 1},
                        {"cluster_id": "root", "severity": "high", "priority_rank": 2}]}
    out = triage.finalize(llm, ctx)["clusters"]
    assert [c["cluster_id"] for c in out] == ["root", "noise"]
    assert out[0]["severity"] == "high"   # storm root: not capped
    assert out[1]["severity"] == "low"    # Info trigger: at most one level up


def test_queue_follows_final_severity_when_no_storm():
    # Without a storm root, a group the model ranked #1 but whose severity got capped
    # to "low" must not sit above a "high" group.
    a = {"cluster_id": "noise", "severity": "low", "priority_rank": 1, "count": 1}
    b = {"cluster_id": "svc", "severity": "high", "priority_rank": 2, "count": 1}
    out = triage._renormalize_ranks([a, b])
    assert [c["cluster_id"] for c in out] == ["svc", "noise"] and out[0]["priority_rank"] == 1


async def test_chat_handoff_rows_without_hosts_still_find_the_storm(monkeypatch):
    # Chat → 送去分诊 hands over problem.get rows, which have no `hosts`.
    events, deps = core_storm(5)
    by_id = {e["eventid"]: e["hosts"] for e in events}
    bare = [{k: v for k, v in e.items() if k != "hosts"} for e in events]

    def triggers(p):
        if "selectDependencies" in p:
            return [{"triggerid": t, "dependencies": [{"triggerid": m} for m in deps.get(t, [])]}
                    for t in p["triggerids"]]
        return []

    fake = FakeZabbix({
        "trigger.get": triggers,
        "event.get": lambda p: [{"eventid": i, "hosts": by_id[i]} for i in p["eventids"]],
    })
    monkeypatch.setattr(correlation, "get_client", lambda: fake)
    monkeypatch.setattr(triage, "get_client", lambda: fake)
    monkeypatch.setattr(triage, "augment_prompt", _no_rag)

    prepared = await triage.prepare(_wrap(bare), max_alerts=100, max_clusters_to_llm=30)
    assert [c["subject_value"] for c in prepared["ctx"]["to_score"]] == ["core-sw-01"]
    assert len(prepared["ctx"]["collapsed"]) == 5
    assert "selectHosts" in fake.params_of("event.get")[0]
