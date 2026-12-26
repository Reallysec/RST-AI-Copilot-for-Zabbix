# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import json, pytest
from backend.inspection import engine

@pytest.mark.asyncio
async def test_run_builds_report(monkeypatch):
    async def fake_run_check(check, default_group):
        return {"check_id": check["id"], "type": check["type"],
                "findings": [{"host": "web-1", "metric": "cpu", "value": 92,
                              "threshold": 85, "severity": "high", "detail": "cpu=92"}],
                "error": None}
    monkeypatch.setattr(engine.checks, "run_check", fake_run_check)
    async def fake_ai(rr, tmpl): return "AI 摘要"
    monkeypatch.setattr(engine, "_ai_summary", fake_ai)
    inserted = {}
    async def fake_insert(rep): inserted.update(rep)
    monkeypatch.setattr(engine.store, "insert", fake_insert)
    async def fake_latest(task_id): return None
    monkeypatch.setattr(engine.store, "latest_for_task", fake_latest, raising=False)
    async def fake_ping(): return True
    monkeypatch.setattr(engine.zabbix_client, "ping", fake_ping)
    task = {"id": "daily", "name": "每日", "host_group": "Linux servers",
            "checks": ["cpu_high"], "template": "default", "channels": []}
    cfg = {"checks": [{"id": "cpu_high", "type": "metric_threshold", "item_key": "system.cpu.util",
            "comparator": "gt", "threshold": 85, "host_group": "", "enabled": True, "severity": "high"}],
           "templates": [{"id": "default", "title": "巡检",
            "sections": ["findings", "suggestion"], "ai_tone_prompt": ""}], "channels": []}
    rep = await engine.run(task, cfg, notify_enabled=False)
    assert rep["findings_count"] == 1 and rep["severity_max"] == "high"
    assert "web-1" in rep["markdown"]
    assert json.loads(rep["payload_json"])["findings"][0]["host"] == "web-1"
    assert inserted["id"] == rep["id"]

def test_severity_counts_tallies_by_level():
    items = [
        {"severity": "critical"}, {"severity": "critical"},
        {"severity": "high"}, {"severity": "medium"}, {"severity": "high"},
    ]
    counts = engine.severity_counts(items)
    assert counts == {"critical": 2, "high": 2, "medium": 1}
    # critical 优先的固定键顺序
    assert list(counts.keys()) == ["critical", "high", "medium"]


def test_severity_counts_empty():
    assert engine.severity_counts([]) == {}


def test_compute_delta_new_resolved_persisting():
    prev = [{"host": "h1", "metric": "cpu", "detail": "cpu=90"},
            {"host": "h2", "metric": "mem", "detail": "mem=95"}]
    curr = [{"host": "h1", "metric": "cpu", "detail": "cpu=90"},   # 持续
            {"host": "h3", "metric": "disk", "detail": "disk=88"}]  # 新增
    delta = engine.compute_delta(curr, prev, prev_created_at="2026-07-03T00:00:00+00:00")
    new_details = {d["detail"] for d in delta["new"]}
    resolved_details = {d["detail"] for d in delta["resolved"]}
    assert new_details == {"disk=88"}
    assert resolved_details == {"mem=95"}
    assert delta["persisting_count"] == 1
    assert delta["prev_created_at"] == "2026-07-03T00:00:00+00:00"


def _cfg_with_alert(alert_severity=None):
    tmpl = {"id": "default", "title": "巡检", "sections": [], "ai_tone_prompt": ""}
    if alert_severity is not None:
        tmpl["alert_severity"] = alert_severity
    return {"checks": [{"id": "c", "type": "metric_threshold", "enabled": True}],
            "templates": [tmpl], "channels": []}


async def _run_with_findings(monkeypatch, findings, *, errors_check=False, alert_severity=None):
    async def fake_run_check(check, default_group):
        return {"check_id": check["id"], "type": "metric_threshold",
                "findings": findings, "error": "boom" if errors_check else None}
    monkeypatch.setattr(engine.checks, "run_check", fake_run_check)
    async def fake_ai(rr, tmpl): return "AI"
    monkeypatch.setattr(engine, "_ai_summary", fake_ai)
    async def fake_insert(rep): pass
    monkeypatch.setattr(engine.store, "insert", fake_insert)
    async def fake_latest(task_id): return None
    monkeypatch.setattr(engine.store, "latest_for_task", fake_latest, raising=False)
    async def fake_ping(): return True
    monkeypatch.setattr(engine.zabbix_client, "ping", fake_ping)
    task = {"id": "daily", "name": "每日", "host_group": "",
            "checks": ["c"], "template": "default", "channels": []}
    return await engine.run(task, _cfg_with_alert(alert_severity), notify_enabled=False)


def _f(sev):
    return {"host": "h", "metric": "m", "value": 1, "threshold": 0, "severity": sev, "detail": "d"}


@pytest.mark.asyncio
async def test_status_fail_when_severity_breaches_alert(monkeypatch):
    rep = await _run_with_findings(monkeypatch, [_f("critical")], alert_severity="high")
    assert rep["status"] == "fail"


@pytest.mark.asyncio
async def test_status_ok_when_below_alert(monkeypatch):
    rep = await _run_with_findings(monkeypatch, [_f("medium")], alert_severity="high")
    assert rep["status"] == "ok"


@pytest.mark.asyncio
async def test_status_ok_when_no_findings(monkeypatch):
    # 零异常且 alert_severity=low 不应误判 fail
    rep = await _run_with_findings(monkeypatch, [], alert_severity="low")
    assert rep["status"] == "ok"


@pytest.mark.asyncio
async def test_status_fail_takes_precedence_over_degraded(monkeypatch):
    rep = await _run_with_findings(monkeypatch, [_f("critical")], errors_check=True,
                                   alert_severity="high")
    assert rep["status"] == "fail"


@pytest.mark.asyncio
async def test_status_degraded_when_errors_no_breach(monkeypatch):
    rep = await _run_with_findings(monkeypatch, [_f("low")], errors_check=True,
                                   alert_severity="high")
    assert rep["status"] == "degraded"


@pytest.mark.asyncio
async def test_alert_severity_defaults_high_when_absent(monkeypatch):
    # 未配 alert_severity → 默认 high；medium 不 fail，critical fail
    assert (await _run_with_findings(monkeypatch, [_f("medium")]))["status"] == "ok"
    assert (await _run_with_findings(monkeypatch, [_f("critical")]))["status"] == "fail"


@pytest.mark.asyncio
async def test_run_sets_severity_counts(monkeypatch):
    async def fake_run_check(check, default_group):
        return {"check_id": check["id"], "type": "problem_summary",
                "findings": [{"host": "db-1", "metric": "problem", "value": None,
                              "threshold": 0, "severity": "critical", "detail": "满"},
                             {"host": "web-1", "metric": "problem", "value": None,
                              "threshold": 0, "severity": "medium", "detail": "高"}],
                "error": None}
    monkeypatch.setattr(engine.checks, "run_check", fake_run_check)
    captured = {}
    async def fake_ai(rr, tmpl):
        captured.update(rr)
        return "AI 摘要"
    monkeypatch.setattr(engine, "_ai_summary", fake_ai)
    async def fake_insert(rep): pass
    monkeypatch.setattr(engine.store, "insert", fake_insert)
    async def fake_latest(task_id): return None
    monkeypatch.setattr(engine.store, "latest_for_task", fake_latest, raising=False)
    async def fake_ping(): return True
    monkeypatch.setattr(engine.zabbix_client, "ping", fake_ping)
    task = {"id": "daily", "name": "每日", "host_group": "",
            "checks": ["problems"], "template": "default", "channels": []}
    cfg = {"checks": [{"id": "problems", "type": "problem_summary", "enabled": True}],
           "templates": [{"id": "default", "title": "巡检",
            "sections": ["overview"], "ai_tone_prompt": ""}], "channels": []}
    rep = await engine.run(task, cfg, notify_enabled=False)
    assert captured["severity_counts"] == {"critical": 1, "medium": 1}
    assert "严重 1" in rep["markdown"] and "中 1" in rep["markdown"]


@pytest.mark.asyncio
async def test_run_computes_delta_against_previous(monkeypatch):
    prev_payload = json.dumps({"findings": [{"host": "h", "metric": "m", "detail": "old=1"}],
                               "problems": []}, ensure_ascii=False)
    async def fake_latest(task_id):
        return {"id": "prev", "created_at": "2026-07-03T00:00:00+00:00",
                "payload_json": prev_payload}
    monkeypatch.setattr(engine.store, "latest_for_task", fake_latest, raising=False)
    captured = {}
    async def fake_ai(rr, tmpl):
        captured.update(rr)
        return "AI"
    rep = await _run_with_findings_and_ai(monkeypatch, [_f2("h", "m", "new=2")], fake_latest, fake_ai)
    assert captured["delta"]["prev_created_at"] == "2026-07-03T00:00:00+00:00"
    new_details = {d["detail"] for d in captured["delta"]["new"]}
    resolved = {d["detail"] for d in captured["delta"]["resolved"]}
    assert new_details == {"new=2"} and resolved == {"old=1"}


@pytest.mark.asyncio
async def test_run_delta_none_on_first_run(monkeypatch):
    async def fake_latest(task_id): return None
    captured = {}
    async def fake_ai(rr, tmpl):
        captured.update(rr); return "AI"
    await _run_with_findings_and_ai(monkeypatch, [_f2("h", "m", "x")], fake_latest, fake_ai)
    assert captured["delta"] is None


def _f2(host, metric, detail):
    return {"host": host, "metric": metric, "value": 1, "threshold": 0,
            "severity": "high", "detail": detail}


async def _run_with_findings_and_ai(monkeypatch, findings, fake_latest, fake_ai):
    async def fake_run_check(check, default_group):
        return {"check_id": check["id"], "type": "metric_threshold",
                "findings": findings, "error": None}
    monkeypatch.setattr(engine.checks, "run_check", fake_run_check)
    monkeypatch.setattr(engine, "_ai_summary", fake_ai)
    async def fake_insert(rep): pass
    monkeypatch.setattr(engine.store, "insert", fake_insert)
    monkeypatch.setattr(engine.store, "latest_for_task", fake_latest, raising=False)
    async def fake_ping(): return True
    monkeypatch.setattr(engine.zabbix_client, "ping", fake_ping)
    task = {"id": "daily", "name": "每日", "host_group": "",
            "checks": ["c"], "template": "default", "channels": []}
    cfg = {"checks": [{"id": "c", "type": "metric_threshold", "enabled": True}],
           "templates": [{"id": "default", "title": "巡检", "sections": ["trend"],
                          "ai_tone_prompt": ""}], "channels": []}
    return await engine.run(task, cfg, notify_enabled=False)


@pytest.mark.asyncio
async def test_run_skips_disabled_checks(monkeypatch):
    """Verify that disabled checks are not executed in scheduled tasks."""
    executed_check_ids = []
    async def fake_run_check(check, default_group):
        executed_check_ids.append(check["id"])
        return {"check_id": check["id"], "type": check["type"],
                "findings": [], "error": None}
    monkeypatch.setattr(engine.checks, "run_check", fake_run_check)
    async def fake_ai(rr, tmpl): return "AI 摘要"
    monkeypatch.setattr(engine, "_ai_summary", fake_ai)
    async def fake_insert(rep): pass
    monkeypatch.setattr(engine.store, "insert", fake_insert)
    async def fake_latest(task_id): return None
    monkeypatch.setattr(engine.store, "latest_for_task", fake_latest, raising=False)
    async def fake_ping(): return True
    monkeypatch.setattr(engine.zabbix_client, "ping", fake_ping)

    task = {"id": "daily", "name": "每日", "host_group": "",
            "checks": ["cpu_high", "disk_low"], "template": "default", "channels": []}
    cfg = {"checks": [
        {"id": "cpu_high", "type": "metric_threshold", "enabled": True},
        {"id": "disk_low", "type": "metric_threshold", "enabled": False},
    ], "templates": [{"id": "default", "title": "巡检", "sections": [], "ai_tone_prompt": ""}],
       "channels": []}

    await engine.run(task, cfg, notify_enabled=False)
    # Only enabled check should be executed
    assert "cpu_high" in executed_check_ids
    assert "disk_low" not in executed_check_ids
