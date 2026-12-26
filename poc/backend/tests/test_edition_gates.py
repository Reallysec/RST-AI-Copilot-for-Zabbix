# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Edition gates, licensed vs unlicensed:

  agentic_investigation  several rounds of evidence; without it the same endpoint
                         answers with the basic investigation
  incident_report        incident report, and sending it to Feishu
  scheduled_reports      scheduled reports and scheduled inspection
  audit_forwarding       syslog / webhook SIEM sinks
  llm_failover           more than one enabled provider
  offline_issuance       offline (air-gapped) activation
  sso_oidc               also separation of duties, the auditor role, Feishu QR sign-in

Everything else is free and works without a license. How a license turns into these
is in tests/ee/test_licensing.py.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import license_helpers
from backend import (
    ee_loader, license_state as ls, llm_router,
)
from backend.api_errors import ApiError
from backend.inspection import scheduler as insp_scheduler


def _entitle(monkeypatch, *features):
    monkeypatch.setattr(ls, "premium_entitled", lambda f: "*" in features or f in features)


# ───────────────────────── free without a license ─────────────────────────


@pytest.fixture
def unlicensed(monkeypatch):
    from backend import main, permissions

    license_helpers.set_license(monkeypatch, "unactivated")
    monkeypatch.setattr(permissions, "permissions_for_role", lambda r: permissions.ALL_PERMISSIONS)
    return TestClient(main.app)


def test_trigger_generation_free(unlicensed, monkeypatch):
    from backend import detection_rule, main

    seen = []

    async def mapping(index):
        return {"items": [{"key_": "system.cpu.util", "name": "CPU", "host": "r1"}]}

    async def chat_completion(messages, **_kw):
        seen.extend(messages)
        msg = SimpleNamespace(content='{"rule": null, "explanation": "x", "confidence": "low"}')
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)]), None

    async def no_rag(prompt, top_k=3):
        return prompt
    monkeypatch.setattr(main, "get_mapping", mapping)
    monkeypatch.setattr(detection_rule, "augment_prompt", no_rag)
    monkeypatch.setattr(detection_rule, "get_router", lambda: SimpleNamespace(chat_completion=chat_completion))
    r = unlicensed.post("/api/detection-rule/generate", json={"index": "Core", "question": "cpu > 90%"})
    assert r.status_code == 200, r.text
    system, user = (m["content"] for m in seen)
    assert "触发器" in system
    assert "system.cpu.util" in user and "cpu > 90%" in user


def test_manual_reports_and_archives_free(unlicensed, monkeypatch):
    from backend import main, report_store
    from backend.inspection import store

    async def generate(period):
        return {"period": period}

    async def archived(**_kw):
        return [{"id": "r1"}]

    async def inspections(limit, offset):
        return [{"id": "i1"}]
    monkeypatch.setattr(main.gw_reports, "generate", generate)
    monkeypatch.setattr(report_store, "list_reports", archived)
    monkeypatch.setattr(store, "list_reports", inspections)
    assert unlicensed.post("/api/reports/generate", json={"period": "daily"}).json() == {"period": "daily"}
    assert unlicensed.get("/api/reports/history").json() == [{"id": "r1"}]
    assert unlicensed.get("/api/inspection/reports").json() == [{"id": "i1"}]


@pytest.mark.parametrize("method,path,body", [
    ("post", "/api/triage/batch", {"alerts": []}),
    ("post", "/api/inspection/run", {"task_id": "missing"}),
    ("post", "/api/triage/escalate", {}),
    ("post", "/api/investigate-alert/notify", {}),
    ("post", "/api/diagnostics/run", {"action": "nope", "hostid": "1"}),
    ("post", "/api/maintenance/apply", {"confirm_token": "x"}),
    ("post", "/api/trigger/create", {"index": "Core", "rule": {}}),
])
def test_free_routes_never_ask_for_a_license(unlicensed, method, path, body):
    r = getattr(unlicensed, method)(path, json=body)
    assert r.status_code != 403 and "needs" not in str(r.json().get("code", "")), r.text


# ───────────────────────── investigation / incident report ─────────────────────────


def test_unentitled_investigation_is_the_basic_one(unlicensed, monkeypatch):
    """Not an error: the free single-pass investigation answers. The entitled half
    is in tests/ee/test_agentic_investigate.py."""
    from backend import main

    async def basic(alert, index, window_minutes=None):
        return {"summary": "basic"}

    async def record(*_a, **_kw):
        return "a1"
    monkeypatch.setattr(main, "investigate_alert", basic)
    monkeypatch.setattr(main.analysis_store, "record", record)
    monkeypatch.delenv("RST_AGENTIC_INVESTIGATE", raising=False)
    for ee_installed in (ee_loader.EE_INSTALLED, False):
        monkeypatch.setattr(ee_loader, "EE_INSTALLED", ee_installed)
        r = unlicensed.post("/api/investigate-alert", json={"index": "Core", "alert": {"eventid": "1"}})
        assert (r.status_code, r.json()["summary"]) == (200, "basic")


@pytest.mark.parametrize("path,body", [
    ("/api/report/incident", {"index": "Core", "alert": {"eventid": "1"}}),
    ("/api/report/to-feishu", {"title": "t", "markdown": "x"}),
])
def test_incident_report_needs_enterprise(unlicensed, path, body):
    r = unlicensed.post(path, json=body)
    assert r.status_code == 403
    assert r.json()["code"] == "feature_needs_enterprise"
    assert r.json()["params"]["feature"] == "incident_report"


# ───────────────────────── open source build (no ee/) ─────────────────────────


def test_without_ee_every_enterprise_feature_is_off(unlicensed, monkeypatch):
    """Same answer as unlicensed, even with a valid license."""
    monkeypatch.setattr(ee_loader, "EE_INSTALLED", False)
    license_helpers.enterprise(monkeypatch)
    assert ee_loader.load_ee("incident_report") is None
    assert not any(ls.premium_entitled(f) for f in ls.ENTERPRISE_FEATURES)
    r = unlicensed.post("/api/report/incident", json={"index": "Core", "alert": {"eventid": "1"}})
    assert (r.status_code, r.json()["code"]) == (403, "feature_needs_enterprise")
    st = unlicensed.get("/api/license/status").json()
    assert st == {"status": "unactivated", "features": [], "edition": "community", "can_activate": False,
                  "entitled": {f: False for f in ls.ENTERPRISE_FEATURES}}
    assert not ls.is_offline_activation() and asyncio.run(ls.perform_heartbeat()) is False
    ls.report_release_verify_failed("forged")  # reports to nobody


def test_the_core_never_imports_ee_directly():
    """Only ee_loader.load_ee may reach it, or the open source build breaks."""
    import ast
    from pathlib import Path

    backend = Path(ee_loader.__file__).parent
    bad = []
    for p in backend.rglob("*.py"):
        if {"ee", "tests"} & set(p.relative_to(backend).parts):
            continue
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            names = ([a.name for a in n.names] if isinstance(n, ast.Import)
                     else [n.module or "", *(a.name for a in n.names)] if isinstance(n, ast.ImportFrom)
                     else [])
            if any("ee" in name.split(".") for name in names):
                bad.append(f"{p.name}:{n.lineno}")
    assert not bad, bad


# ───────────────────────── scheduled_reports (jobs: tests/ee/) ─────────────────────────


def test_without_ee_no_job_is_registered(monkeypatch, tmp_path):
    from backend import notify_routes

    monkeypatch.setattr(ee_loader, "EE_INSTALLED", False)
    monkeypatch.setenv("RST_NOTIFY_DB", str(tmp_path / "notify.db"))
    sched = insp_scheduler.get_scheduler()
    before = {j.id for j in sched.get_jobs()}
    assert insp_scheduler.reload() == 0
    # The schedule is still saved; it just drives nothing.
    body = notify_routes.ScheduleIn(periods=["daily"], hour=6, tz="UTC")
    saved = asyncio.run(notify_routes.put_schedule(body, None))
    assert saved["schedule"]["periods"] == ["daily"]
    assert {j.id for j in sched.get_jobs()} == before


# ───────────────────────── audit_forwarding (sinks: tests/ee/) ─────────────────────────


def test_without_ee_audit_stays_local(monkeypatch, caplog):
    from backend import audit

    monkeypatch.setattr(ee_loader, "EE_INSTALLED", False)
    monkeypatch.setenv("RST_AUDIT_SYSLOG_URL", "udp://siem.corp.example:514")
    audit.reset_sinks()
    assert audit._get_sinks() == [] and "audit_forwarding_not_included" in caplog.text
    audit.reset_sinks()


# ───────────────────────── llm_failover (the rest: tests/ee/) ─────────────────────────


def _router(n):
    return llm_router.LLMRouter(
        [llm_router.Provider(id=f"p{i}", base_url="", api_key="", model="m") for i in range(n)])


def test_failover_truncated_without_entitlement(monkeypatch):
    _entitle(monkeypatch)
    r = _router(3)
    assert [p.id for p in r._active_providers()] == ["p0"]
    st = r.status()
    assert st["failover_locked"] is True
    assert [p["active"] for p in st["providers"]] == [True, False, False]


@pytest.mark.parametrize("stream", [False, True])
async def test_without_failover_the_first_outage_surfaces(monkeypatch, stream):
    _entitle(monkeypatch)
    r = _router(2)
    asked = []

    def client(p):
        asked.append(p.id)
        raise RuntimeError("down")
    monkeypatch.setattr(r, "_get_client", client)
    with pytest.raises(llm_router.AllProvidersFailed):
        if stream:
            async for _ in r.chat_completion_stream(messages=[]):
                pass
        else:
            await r.chat_completion(messages=[])
    assert asked == ["p0"] and r.providers[0].consec_failures == 1


def test_single_provider_never_consults_license(monkeypatch):
    monkeypatch.setattr(ls, "premium_entitled", lambda f: pytest.fail("consulted"))
    assert len(_router(1)._active_providers()) == 1


# ───────────────────────── auditor role (sso_oidc) ─────────────────────────


def test_auditor_role_needs_enterprise(monkeypatch):
    from backend.permissions import require_auditor_entitled

    _entitle(monkeypatch)
    with pytest.raises(ApiError) as e:
        require_auditor_entitled("auditor")
    assert e.value.code == "feature_needs_enterprise"
    require_auditor_entitled("analyst")  # other roles unaffected
    _entitle(monkeypatch, "sso_oidc")
    require_auditor_entitled("auditor")
