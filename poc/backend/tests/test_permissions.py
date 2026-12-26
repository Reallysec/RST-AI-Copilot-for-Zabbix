# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""RBAC: the permission table (docs/rbac.md §3) and every route's requirement."""
from __future__ import annotations

import asyncio

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.requests import Request

from backend import auth, ee_loader, main, permissions
from backend import settings as gw_settings
from backend.permissions import ROLE_PERMISSIONS, permissions_for_role

ROLES = ("viewer", "analyst", "admin", "auditor")

# docs/rbac.md §3, transcribed independently of permissions.py.
SPEC = {
    "view":              ("viewer", "analyst", "admin"),
    "conversation.own":  ("viewer", "analyst", "admin"),
    "ai.use":            ("viewer", "analyst", "admin"),
    "problem.ack":       ("analyst", "admin"),
    "notify.push":       ("analyst", "admin"),
    "trigger.create":    ("analyst", "admin"),
    "maintenance.apply": ("analyst", "admin"),
    "script.execute":    ("analyst", "admin"),
    "job.run":           ("analyst", "admin"),
    "library.write":     ("analyst", "admin"),
    "kb.manage":         ("admin",),
    "config.manage":     ("admin",),
    "user.manage":       ("admin",),
    "license.manage":    ("admin",),
    "audit.view":        ("admin", "auditor"),
}

# Routes that deliberately carry no permission: probes, the login flow, public
# licence status, the self-authenticating webhook, and own-password change.
PUBLIC = {
    "GET /healthz", "GET /api/health", "GET /readyz", "GET /metrics", "GET /api/me",
    "POST /api/auth/login", "POST /api/auth/logout", "POST /api/auth/password",
    "GET /api/license/status", "POST /api/alerts/ingest",
    # Feishu QR login: start/callback are the login flow itself (signed state + nonce
    # cookie); bind mode and unbind check for a password session themselves.
    "POST /api/auth/feishu/start", "GET /api/auth/feishu/callback", "POST /api/auth/feishu/unbind",
}

# Every /api route → required permission. A new route fails the test until it
# is added here (and given a require(...)).
EXPECTED = {
    "POST /api/generate": "ai.use", "POST /api/generate/stream": "ai.use",
    "POST /api/explain-log": "ai.use", "POST /api/investigate-alert": "ai.use",
    "POST /api/investigate-alert/stream": "ai.use", "POST /api/detection-rule/generate": "ai.use",
    "POST /api/detection-rule/generate/stream": "ai.use", "POST /api/triage/batch": "ai.use",
    "POST /api/triage/batch/stream": "ai.use", "POST /api/report/incident": "ai.use",
    "POST /api/explain-result": "ai.use", "POST /api/suggest-angles": "ai.use",
    "POST /api/maintenance/draft": "ai.use", "POST /api/monitor-assist/item-key": "ai.use",
    "POST /api/monitor-assist/item-key/stream": "ai.use", "POST /api/monitor-assist/lld-draft": "ai.use",
    "POST /api/monitor-assist/lld-draft/stream": "ai.use",
    "POST /api/monitor-assist/template-recommend": "ai.use",
    "POST /api/monitor-assist/unsupported": "ai.use", "POST /api/platform/interpret": "ai.use",
    "POST /api/execute": "view", "POST /api/zabbix-link": "view", "POST /api/field-dict": "view",
    "GET /api/hosts": "view", "GET /api/analysis": "view", "GET /api/analysis/{rec_id}": "view",
    "GET /api/state/{kind}": "view", "GET /api/state/{kind}/{key}": "view",
    "PUT /api/state/{kind}/{key}": "view", "DELETE /api/state/{kind}/{key}": "view",
    "GET /api/conversations": "view", "GET /api/conversations/{conv_id}": "view",
    "POST /api/feedback": "view", "GET /api/dashboards": "view", "POST /api/reports/generate": "view",
    "GET /api/reports/history": "view", "GET /api/reports/history/{report_id}": "view",
    "GET /api/engines": "view", "GET /api/indices": "view", "GET /api/masking/info": "view",
    "GET /api/alerts": "view", "GET /api/alerts/{alert_id}": "view",
    "GET /api/alerts/{alert_id}/enrichment": "view", "GET /api/alerts/{alert_id}/zabbix-link": "view",
    "GET /api/alerts/stats": "view", "GET /api/alerts/stream": "view",
    "GET /api/alerts/ingest/status": "view", "GET /api/baseline/hosts": "view",
    "GET /api/baseline/results": "view", "GET /api/baseline/rules": "view",
    "GET /api/baseline/runs": "view", "GET /api/baseline/summary": "view", "GET /api/changes": "view",
    "GET /api/diagnostics/actions": "view", "GET /api/inspection/config": "view",
    "GET /api/inspection/item-keys": "view", "GET /api/inspection/reports": "view",
    "GET /api/inspection/reports/{report_id}": "view", "GET /api/kb/documents": "view",
    "POST /api/kb/search": "view", "GET /api/maintenance": "view", "GET /api/notify/config": "view",
    "GET /api/notify/deliveries": "view", "GET /api/platform/checkup": "view",
    "GET /api/posture/summary": "view", "GET /api/reports/sla": "view", "GET /api/topology": "view",
    "GET /api/topology/host": "view", "GET /api/topology/impact": "view",
    "DELETE /api/conversations/{conv_id}": "conversation.own",
    "POST /api/problem/ack": "problem.ack",
    "POST /api/trigger/create": "trigger.create",
    "POST /api/maintenance/apply": "maintenance.apply", "DELETE /api/maintenance/{maintenanceid}": "maintenance.apply",
    "POST /api/diagnostics/run": "script.execute",
    "POST /api/investigate-alert/notify": "notify.push", "POST /api/report/to-feishu": "notify.push",
    "POST /api/triage/escalate": "notify.push",
    "POST /api/notify/deliveries/{delivery_id}/retry": "notify.push",
    "POST /api/baseline/run": "job.run", "POST /api/inspection/run": "job.run",
    "POST /api/dashboards": "library.write",
    "POST /api/kb/upload": "kb.manage", "DELETE /api/kb/{doc_id}": "kb.manage",
    "GET /api/feedback/failed-cases": "config.manage",
    "DELETE /api/feedback/failed-cases/{case_id}": "config.manage",
    "GET /api/llm/providers": "config.manage", "POST /api/llm/reload": "config.manage",
    "POST /api/llm/providers/save": "config.manage", "POST /api/llm/providers/test": "config.manage",
    "GET /api/settings": "config.manage",
    "POST /api/settings": "config.manage", "POST /api/admin/content/import": "config.manage",
    "POST /api/admin/content/rollback/{version}": "config.manage",
    "GET /api/admin/content/status": "config.manage", "POST /api/admin/enrichment/assets": "config.manage",
    "GET /api/admin/enrichment/entries": "config.manage",
    "GET /api/admin/enrichment/status": "config.manage",
    "GET /api/admin/enrichment/summary": "config.manage", "POST /api/admin/release/check": "config.manage",
    "POST /api/admin/release/download": "config.manage", "GET /api/admin/release/status": "config.manage",
    "GET /api/alerts/ingest/media-type": "config.manage", "POST /api/baseline/rules": "config.manage",
    "DELETE /api/baseline/rules/{rule_id}": "config.manage", "GET /api/embedding/config": "config.manage",
    "POST /api/embedding/save": "config.manage", "POST /api/embedding/test": "config.manage",
    "POST /api/inspection/config": "config.manage", "POST /api/inspection/test-notify": "config.manage",
    "PUT /api/notify/schedule": "config.manage", "PUT /api/notify/smtp": "config.manage",
    "PUT /api/notify/egress": "config.manage",
    "POST /api/notify/targets": "config.manage", "DELETE /api/notify/targets/{target_id}": "config.manage",
    "POST /api/notify/targets/{target_id}/test": "config.manage",
    "GET /api/settings/zabbix": "config.manage", "POST /api/settings/zabbix": "config.manage",
    "POST /api/settings/zabbix/test": "config.manage",
    "GET /api/settings/feishu": "config.manage", "POST /api/settings/feishu": "config.manage",
    "POST /api/settings/feishu/test": "config.manage",
    "DELETE /api/users/{username}/feishu": "user.manage",
    "GET /api/admin/update": "config.manage", "POST /api/admin/update/check": "config.manage",
    "GET /api/admin/upgrade/history": "config.manage",
    "GET /api/admin/upgrade/notice": "config.manage", "POST /api/admin/upgrade/notice": "config.manage",
    "GET /api/admin/upgrade": "config.manage", "POST /api/admin/upgrade": "config.manage",
    "POST /api/admin/upgrade/package": "config.manage", "DELETE /api/admin/upgrade/package": "config.manage",
    "POST /api/users": "user.manage", "GET /api/users": "user.manage",
    "DELETE /api/users/{username}": "user.manage", "PATCH /api/users/{username}": "user.manage",
    "GET /api/audit/events": "audit.view",
}
# ee/license_routes.py: the open source build has nothing to activate.
if ee_loader.EE_INSTALLED:
    EXPECTED |= dict.fromkeys((
        "GET /api/license/server-guid", "GET /api/license/host-fingerprint", "POST /api/license/activate",
        "POST /api/license/reload", "POST /api/license/deactivate"), "license.manage")
    EXPECTED["GET /api/admin/license/acceptances"] = "audit.view"


def _walk(routes):
    for r in routes:
        if hasattr(r, "endpoint") and hasattr(r, "methods"):
            yield r
        inner = getattr(r, "original_router", None)
        if inner is not None:
            yield from _walk(inner.routes)


def _route_perms() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for r in _walk(main.app.routes):
        if not (r.path.startswith("/api") or r.path in ("/healthz", "/readyz", "/metrics")):
            continue
        perms = [getattr(d.call, "rst_permission", None) for d in r.dependant.dependencies]
        for m in sorted(r.methods - {"HEAD", "OPTIONS"}):
            out[f"{m} {r.path}"] = [p for p in perms if p]
    return out


ROUTES = _route_perms()


def test_role_table_matches_spec():
    for perm, roles in SPEC.items():
        for role in ROLES:
            assert (perm in ROLE_PERMISSIONS[role]) == (role in roles), (perm, role)
    assert permissions.ALL_PERMISSIONS == set(SPEC)


def test_every_route_declares_exactly_its_permission():
    unknown = sorted(k for k in ROUTES if k not in EXPECTED and k not in PUBLIC)
    assert not unknown, f"routes missing from the RBAC table (add require(...) + EXPECTED): {unknown}"
    for key, perms in ROUTES.items():
        if key in PUBLIC:
            assert perms == [], f"{key} is public but declares {perms}"
        else:
            assert perms == [EXPECTED[key]], f"{key}: declares {perms}, expected {EXPECTED[key]}"
    assert not (set(EXPECTED) - set(ROUTES)), "EXPECTED lists routes that no longer exist"


def test_no_mutating_route_without_permission():
    bare = [k for k, p in ROUTES.items() if not p and not k.startswith("GET ") and k not in PUBLIC]
    assert not bare


def _dep(key):
    for r in _walk(main.app.routes):
        for m in r.methods or ():
            if f"{m} {r.path}" == key:
                return next(d.call for d in r.dependant.dependencies if hasattr(d.call, "rst_permission"))
    raise KeyError(key)


def _req() -> Request:
    return Request({"type": "http", "headers": []})


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("key", sorted(EXPECTED))
def test_route_allows_exactly_the_spec_roles(monkeypatch, role, key):
    monkeypatch.delenv("RST_ROLE_OVERRIDES", raising=False)
    monkeypatch.delenv("RST_SEPARATION_OF_DUTIES", raising=False)
    monkeypatch.setattr(auth, "effective_role", lambda _r: role)
    allowed = role in SPEC[EXPECTED[key]]
    check = _dep(key)
    if allowed:
        asyncio.run(check(_req()))
    else:
        with pytest.raises(HTTPException) as e:
            asyncio.run(check(_req()))
        assert e.value.status_code == 403


def test_no_role_opinion_is_viewer():
    assert permissions_for_role(None) == ROLE_PERMISSIONS["viewer"]
    assert permissions_for_role("root") == ROLE_PERMISSIONS["viewer"]


# ───────────────────────── role_overrides: tighten only ─────────────────────────


def test_overrides_only_remove(monkeypatch):
    monkeypatch.setenv("RST_ROLE_OVERRIDES",
                       "analyst:problem.ack,analyst:script.execute,viewer:ai.use,"
                       "viewer:config.manage,analyst:user.manage,admin:problem.ack")
    analyst = permissions_for_role("analyst")
    assert "problem.ack" not in analyst and "script.execute" not in analyst
    assert "trigger.create" in analyst and "user.manage" not in analyst
    assert "ai.use" not in permissions_for_role("viewer")
    assert "config.manage" not in permissions_for_role("viewer")
    assert "problem.ack" in permissions_for_role("admin")
    for role in ROLES:
        assert permissions_for_role(role) <= ROLE_PERMISSIONS[role]


@pytest.mark.parametrize("bad", [
    "viewer:config.manage", "analyst:user.manage", "admin:problem.ack",
    "analyst:view", "auditor:audit.view", "nonsense",
])
def test_overrides_reject_anything_but_tightening(bad):
    with pytest.raises(ValueError):
        permissions.parse_overrides(bad, strict=True)


def test_settings_save_refuses_widening_override(monkeypatch, tmp_path):
    monkeypatch.setenv("RST_SETTINGS_FILE", str(tmp_path / "settings.yml"))
    with pytest.raises(ValueError):
        gw_settings.save({"rbac.role_overrides": "viewer:problem.ack"})
    gw_settings.save({"rbac.role_overrides": "analyst:maintenance.apply"})
    assert "maintenance.apply" not in permissions_for_role("analyst")
    gw_settings.save({"rbac.role_overrides": ""})
    assert "maintenance.apply" in permissions_for_role("analyst")


# ───────────────────────── end to end: one account per role ─────────────────────────


@pytest.fixture
def accounts(monkeypatch, tmp_path):
    from backend import session_auth, user_db

    for k in ("RST_GATEWAY_SHARED_SECRET", "RST_ADMIN_TOKEN", "RST_SSO_ENABLED",
              "RST_ROLE_OVERRIDES", "RST_SEPARATION_OF_DUTIES"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("RST_LOGIN_ENABLED", "1")
    monkeypatch.setenv("RST_USER_DB", str(tmp_path / "users.db"))
    for role in ROLES:
        user_db.create_user(f"u-{role}", "x", role)
    c = TestClient(main.app)

    def as_(role):
        return {"Cookie": f"{session_auth.COOKIE_NAME}={session_auth.issue_token(f'u-{role}')}"}
    return c, as_


def test_me_lists_permissions_per_role(accounts):
    c, as_ = accounts
    for role in ROLES:
        me = c.get("/api/me", headers=as_(role)).json()
        assert me["role"] == role
        assert set(me["permissions"]) == ROLE_PERMISSIONS[role]


@pytest.mark.parametrize("role,method,path,body,denied", [
    ("auditor", "GET", "/api/audit/events", None, False),
    ("auditor", "GET", "/api/analysis", None, True),
    ("auditor", "GET", "/api/settings", None, True),
    ("viewer", "GET", "/api/analysis", None, False),
    ("viewer", "POST", "/api/problem/ack", {"eventids": []}, True),
    ("viewer", "GET", "/api/audit/events", None, True),
    ("analyst", "POST", "/api/problem/ack", {"eventids": []}, False),
    ("analyst", "GET", "/api/users", None, True),
    ("analyst", "GET", "/api/settings", None, True),
    ("admin", "GET", "/api/settings", None, False),
    ("admin", "GET", "/api/audit/events", None, False),
])
def test_http_role_gates(accounts, role, method, path, body, denied):
    c, as_ = accounts
    r = c.request(method, path, headers=as_(role), json=body)
    assert (r.status_code == 403) == denied, (r.status_code, r.text[:200])


def test_http_override_blocks_analyst_ack(accounts, monkeypatch):
    c, as_ = accounts
    monkeypatch.setenv("RST_ROLE_OVERRIDES", "analyst:problem.ack")
    assert c.post("/api/problem/ack", headers=as_("analyst"), json={"eventids": []}).status_code == 403
    assert c.post("/api/problem/ack", headers=as_("admin"), json={"eventids": []}).status_code == 400


def test_viewer_cannot_write_team_state(accounts):
    c, as_ = accounts
    assert c.put("/api/state/triage_status/x", headers=as_("viewer"), json={}).status_code == 403


# ───────────────────────── SoD pinned by the environment ─────────────────────────


@pytest.fixture
def sod_pinned(monkeypatch, tmp_path):
    monkeypatch.setenv("RST_SETTINGS_FILE", str(tmp_path / "settings.yml"))
    monkeypatch.setenv("RST_SEPARATION_OF_DUTIES", "1")
    monkeypatch.setattr(gw_settings, "_ENV_LOCKED", {"rbac.separation_of_duties": "1"})
    return tmp_path


def test_env_pinned_sod_cannot_be_switched_off(sod_pinned):
    from backend.api_errors import ApiError
    import os

    with pytest.raises(ApiError) as e:
        gw_settings.save({"rbac.separation_of_duties": ""})
    assert e.value.code == "setting_locked_by_env" and e.value.status_code == 409
    assert os.environ["RST_SEPARATION_OF_DUTIES"] == "1"
    # The form sends the unchanged value back: accepted as a no-op, nothing persisted.
    gw_settings.save({"rbac.separation_of_duties": "true", "rbac.role_overrides": ""})
    assert "separation_of_duties" not in (sod_pinned / "settings.yml").read_text(encoding="utf-8")


def test_env_pinned_sod_wins_over_settings_yml(sod_pinned):
    import os

    (sod_pinned / "settings.yml").write_text("rbac:\n  separation_of_duties: ''\n", encoding="utf-8")
    gw_settings.apply_overlay()
    assert os.environ["RST_SEPARATION_OF_DUTIES"] == "1"
    assert gw_settings.env_locked() == {"rbac.separation_of_duties": "RST_SEPARATION_OF_DUTIES"}


def test_ui_toggle_applies_when_env_unset(monkeypatch, tmp_path):
    import os

    monkeypatch.setenv("RST_SETTINGS_FILE", str(tmp_path / "settings.yml"))
    monkeypatch.delenv("RST_SEPARATION_OF_DUTIES", raising=False)
    monkeypatch.setattr(gw_settings, "_ENV_LOCKED", {})
    gw_settings.save({"rbac.separation_of_duties": "true"})
    assert os.environ["RST_SEPARATION_OF_DUTIES"] == "true"
    gw_settings.save({"rbac.separation_of_duties": ""})
    assert "RST_SEPARATION_OF_DUTIES" not in os.environ
    assert gw_settings.env_locked() == {}
