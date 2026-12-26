# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Maintenance assistant: params building, draft → confirm → apply, role gate (mocked LLM + RPC)."""
from __future__ import annotations

import json
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend import api_errors, audit
from backend import maintenance_assist as ma
from backend import maintenance_routes as mr
from backend import zabbix_client as zc

NOW = datetime(2026, 10, 5, 10, 0).astimezone()


def test_build_params_once_with_tags():
    intent = {"name": "core upgrade", "start": "2026-10-06T22:00", "duration_minutes": 120,
              "recurrence": "once", "collect_data": True, "tags": [{"tag": "service", "operator": "equals", "value": "bgp"}]}
    params, preview, warnings = ma.build_params(intent, [{"hostid": "10", "name": "r1"}], [], NOW)
    start = int(datetime(2026, 10, 6, 22, 0).astimezone().timestamp())
    assert params["timeperiods"] == [{"timeperiod_type": 0, "start_date": start, "period": 7200}]
    assert params["active_since"] == start and params["active_till"] == start + 7200
    assert params["maintenance_type"] == 0 and params["hosts"] == [{"hostid": "10"}]
    assert params["tags"] == [{"tag": "service", "operator": 0, "value": "bgp"}]
    assert preview["duration_minutes"] == 120 and warnings == []


def test_build_params_weekly_no_data_drops_tags():
    intent = {"start": "2026-10-10T02:00", "duration_minutes": 60, "recurrence": "weekly",
              "weekdays": ["sat", "sun"], "collect_data": False, "tags": [{"tag": "x"}]}
    params, preview, warnings = ma.build_params(intent, [], [{"groupid": "2", "name": "Core"}], NOW)
    tp = params["timeperiods"][0]
    assert tp == {"timeperiod_type": 3, "every": 1, "start_time": 7200, "period": 3600, "dayofweek": 96}
    assert params["maintenance_type"] == 1 and "tags" not in params
    assert any("标签" in w for w in warnings) and any("30 天" in w for w in warnings)


def test_build_params_clamps_bad_duration():
    params, _, warnings = ma.build_params({"start": "garbage", "duration_minutes": "x"}, [], [], NOW)
    assert params["timeperiods"][0]["period"] == 3600 and len(warnings) == 2


class FakeZbx:
    def __init__(self):
        self.calls = []

    async def call(self, method, params=None):
        self.calls.append((method, params))
        if method == "hostgroup.get":
            return [{"groupid": "2", "name": "Core"}]
        if method == "host.get":
            if params.get("filter"):
                return [{"hostid": "10", "name": "r1"}] if params["filter"].get("name") == ["r1"] else []
            return [{"hostid": "10", "name": "r1"}, {"hostid": "11", "name": "r2"}]
        if method == "maintenance.create":
            return {"maintenanceids": ["77"]}
        if method == "maintenance.get":
            return [{"maintenanceid": "77", "name": "m", "maintenance_type": "0", "active_since": "1", "active_till": "4102444800",
                     "hosts": [{"name": "r1"}], "hostgroups": [], "timeperiods": [], "tags": []},
                    {"maintenanceid": "1", "name": "old", "active_since": "1", "active_till": "2"}]
        return []


@pytest.fixture
def client(monkeypatch):
    fake = FakeZbx()
    events = []
    monkeypatch.setattr(zc, "get_client", lambda: fake)
    zc.invalidate_mapping_cache()
    monkeypatch.setattr(audit, "write_event", lambda action, **kw: (action, kw))
    monkeypatch.setattr(audit, "fire_and_forget", events.append)
    intent = {"name": "r1 upgrade", "hosts": ["r1", "ghost"], "start": "2027-01-01T01:00",
              "duration_minutes": 30, "recurrence": "once", "collect_data": True}

    async def chat(**kw):
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(intent)))]), None

    monkeypatch.setattr(ma, "get_router", lambda: SimpleNamespace(chat_completion=chat))
    app = FastAPI()
    app.include_router(mr.router)
    api_errors.install(app)
    c = TestClient(app)
    c.fake, c.events = fake, events
    return c


def test_draft_does_not_write_and_apply_uses_stored_params(client):
    d = client.post("/api/maintenance/draft", json={"index": "Core", "question": "明天凌晨 1 点 r1 升级半小时"}).json()
    assert d["preview"]["hosts"] == ["r1"] and any("ghost" in w for w in d["warnings"])
    assert d["confirm_token"]
    assert not any(m == "maintenance.create" for m, _ in client.fake.calls)

    r = client.post("/api/maintenance/apply", json={"confirm_token": d["confirm_token"]})
    assert r.status_code == 200 and r.json()["maintenanceids"] == ["77"]
    created = [p for m, p in client.fake.calls if m == "maintenance.create"]
    assert created == [d["params"]]
    assert ("maintenance_apply" in [e[0] for e in client.events])

    # single use
    again = client.post("/api/maintenance/apply", json={"confirm_token": d["confirm_token"]})
    assert again.status_code == 409


def test_failed_create_keeps_the_token_for_a_retry(client):
    d = client.post("/api/maintenance/draft", json={"index": "Core", "question": "r1 升级"}).json()
    real = client.fake.call

    async def failing(method, params=None):
        if method == "maintenance.create":
            raise RuntimeError("DB locked")
        return await real(method, params)

    client.fake.call = failing
    assert client.post("/api/maintenance/apply", json={"confirm_token": d["confirm_token"]}).status_code == 400
    client.fake.call = real
    r = client.post("/api/maintenance/apply", json={"confirm_token": d["confirm_token"]})
    assert r.status_code == 200 and r.json()["maintenanceids"] == ["77"]


def test_apply_without_valid_token_never_creates(client):
    r = client.post("/api/maintenance/apply", json={"confirm_token": "forged"})
    assert r.status_code == 409
    assert not any(m == "maintenance.create" for m, _ in client.fake.calls)


def test_apply_requires_operator_role(client, monkeypatch):
    d = client.post("/api/maintenance/draft", json={"index": "Core", "question": "x"}).json()

    from backend import auth
    monkeypatch.setattr(auth, "effective_role", lambda _r: "viewer")
    assert client.post("/api/maintenance/apply", json={"confirm_token": d["confirm_token"]}).status_code == 403
    assert not any(m == "maintenance.create" for m, _ in client.fake.calls)


def test_token_bound_to_owner():
    ma._drafts["t"] = {"params": {}, "preview": {}, "owner": "alice", "index": "Core", "exp": 9e12}
    assert ma.take_draft("t", "bob") is None
    assert ma.take_draft("t", "alice") is not None


def test_list_filters_past_and_scopes_group(client):
    body = client.get("/api/maintenance", params={"index": "Core"}).json()
    assert body["total"] == 1 and body["maintenances"][0]["status"] == "active"
    get = [p for m, p in client.fake.calls if m == "maintenance.get"][0]
    assert get["groupids"] == ["2"]


def _req(headers):
    from starlette.requests import Request
    # Arrives from loopback: a trusted proxy hop by default (RST_TRUSTED_PROXIES).
    return Request({"type": "http", "client": ("127.0.0.1", 1),
                    "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()]})


def require_operator(request):
    """maintenance.apply via the permission table (was auth.require_operator)."""
    from backend.permissions import can
    if not can(request, "maintenance.apply"):
        raise HTTPException(status_code=403, detail="no")


def test_require_operator_ignores_forged_groups_without_sso(monkeypatch):
    from backend import license_state as ls
    monkeypatch.setattr(ls, "premium_entitled", lambda f: True)  # SSO entitled
    monkeypatch.delenv("RST_SSO_ENABLED", raising=False)
    monkeypatch.delenv("RST_GATEWAY_SHARED_SECRET", raising=False)
    monkeypatch.setenv("RST_ADMIN_TOKEN", "s3cret")  # admin-token mode: is_admin is False without the header
    forged = _req({"X-Forwarded-User": "eve", "X-Forwarded-Groups": "analyst"})
    with pytest.raises(HTTPException) as e:
        require_operator(forged)
    assert e.value.status_code == 403
    # SSO on without the gateway secret: headers still unverified.
    monkeypatch.setenv("RST_SSO_ENABLED", "true")
    monkeypatch.setenv("RST_RBAC_ANALYST_GROUPS", "analyst")
    with pytest.raises(HTTPException):
        require_operator(forged)


@pytest.mark.parametrize("role,ok", [("admin", True), ("analyst", True), ("viewer", False), (None, False)])
def test_require_operator_session_roles(monkeypatch, role, ok):
    """Password-login mode: the live account role decides."""
    from backend import auth
    for k in ("RST_SSO_ENABLED", "RST_GATEWAY_SHARED_SECRET", "RST_ADMIN_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("RST_LOGIN_ENABLED", "true")
    monkeypatch.setattr(auth, "effective_role", lambda _r: role)
    if ok:
        require_operator(_req({}))
    else:
        with pytest.raises(HTTPException):
            require_operator(_req({}))


def test_list_without_index_rejected_when_whitelist_active(client, monkeypatch):
    from backend import index_whitelist
    monkeypatch.setattr(index_whitelist, "get", lambda: index_whitelist.IndexWhitelist(["Core"]))
    assert client.get("/api/maintenance").status_code == 400
    assert not any(m == "maintenance.get" for m, _ in client.fake.calls)


def test_build_params_until_before_start_falls_back():
    intent = {"start": "2026-10-10T02:00", "duration_minutes": 60, "recurrence": "daily", "until": "2026-10-01"}
    params, _, warnings = ma.build_params(intent, [{"hostid": "10", "name": "r1"}], [], NOW)
    assert params["active_till"] > params["active_since"] and any("早于" in w for w in warnings)


# Found live: with the LLM down the draft answered 502 with the provider's raw
# error (status line, request id) in the UI. It now uses the shared mapping.
def test_draft_llm_outage_is_503_without_provider_text(client, monkeypatch):
    from backend import api_errors
    from backend.llm_router import AllProvidersFailed

    async def boom(**_kw):
        raise AllProvidersFailed("401 Unauthorized request_id=req-secret-123")

    monkeypatch.setattr(ma, "get_router", lambda: SimpleNamespace(chat_completion=boom))
    client.app.add_exception_handler(api_errors.ApiError, lambda _r, e: __import__(
        "fastapi").responses.JSONResponse(status_code=e.status_code, content=api_errors.error_body(e)))
    r = client.post("/api/maintenance/draft", json={"index": "Core", "question": "r1 升级"})
    assert r.status_code == 503 and r.json()["code"] == "llm_unavailable"
    assert "req-secret-123" not in r.text and "401" not in r.text


# ── cancel (DELETE /api/maintenance/{id}) ──

def _with_maintenance(client, m):
    real = client.fake.call

    async def call(method, params=None):
        if method == "maintenance.get" and params.get("maintenanceids"):
            client.fake.calls.append((method, params))
            return [m] if m and params["maintenanceids"] == [m["maintenanceid"]] else []
        if method == "maintenance.delete":
            client.fake.calls.append((method, params))
            return {"maintenanceids": params}
        return await real(method, params)

    client.fake.call = call


def _deleted(client):
    return [p for m, p in client.fake.calls if m == "maintenance.delete"]


_OURS = {"maintenanceid": "77", "name": "r1 upgrade", "description": f"why\n\n{ma.MARKER}",
         "hosts": [{"hostid": "10", "name": "r1"}], "hostgroups": [{"groupid": "2", "name": "Core"}]}


def test_created_maintenance_carries_the_marker_and_lists_as_managed():
    params, _, _ = ma.build_params({"description": "x" * 5000}, [{"hostid": "10", "name": "r1"}], [], NOW)
    assert params["description"].endswith(ma.MARKER) and len(params["description"]) <= 2048
    s = ma.summarize({**_OURS, "active_since": "1", "active_till": "2"})
    assert s["managed"] is True and s["description"] == "why"
    assert ma.summarize({"description": "operator's own"})["managed"] is False


def test_cancel_deletes_our_maintenance_and_audits(client):
    _with_maintenance(client, _OURS)
    r = client.delete("/api/maintenance/77")
    assert r.status_code == 200 and r.json() == {"maintenanceids": ["77"]}
    assert _deleted(client) == [["77"]]
    assert "maintenance_cancel" in [e[0] for e in client.events]


def test_cancel_refuses_a_maintenance_we_did_not_create(client):
    _with_maintenance(client, {**_OURS, "description": "set up by hand"})
    r = client.delete("/api/maintenance/77")
    assert r.status_code == 403 and r.json()["code"] == "maintenance_not_managed"
    assert _deleted(client) == []


def test_cancel_unknown_or_bad_id_is_404(client):
    _with_maintenance(client, None)
    for mid in ("404", "1;drop"):
        r = client.delete(f"/api/maintenance/{mid}")
        assert r.status_code == 404 and r.json()["code"] == "maintenance_not_found"
    assert _deleted(client) == []


def test_cancel_requires_maintenance_apply(client, monkeypatch):
    _with_maintenance(client, _OURS)
    from backend import auth
    monkeypatch.setattr(auth, "effective_role", lambda _r: "viewer")
    assert client.delete("/api/maintenance/77").status_code == 403
    assert _deleted(client) == []


def test_cancel_scoped_by_whitelist(client, monkeypatch):
    from backend import index_whitelist
    monkeypatch.setattr(index_whitelist, "get", lambda: index_whitelist.IndexWhitelist(["Edge"]))

    async def allowed(ids):
        return [i for i in ids if i != "10"]

    monkeypatch.setattr(index_whitelist, "allowed_hostids", allowed)
    _with_maintenance(client, _OURS)
    r = client.delete("/api/maintenance/77")
    assert r.status_code == 403 and r.json()["code"] == "maintenance_out_of_scope"
    assert _deleted(client) == []
    monkeypatch.setattr(index_whitelist, "get", lambda: index_whitelist.IndexWhitelist(["Core"]))

    async def all_ok(ids):
        return ids

    monkeypatch.setattr(index_whitelist, "allowed_hostids", all_ok)
    assert client.delete("/api/maintenance/77").status_code == 200
