# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Remote diagnostics: allowlist, confirm step, rate limit, audit."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import diagnostics_routes as dr


class FakeZabbix:
    def __init__(self, script=None):
        self.script = script or {"scriptid": "1", "name": "Ping", "type": "0", "execute_on": "2", "scope": "2"}
        self.executed = []

    async def call(self, method, params=None):
        if method == "host.get":
            return [{"hostid": "10", "name": "sw1", "proxyid": "5",
                     "interfaces": [{"ip": "10.0.0.1", "main": "1"}]}]
        if method == "script.get":
            return [self.script] if params["filter"]["name"][0] == self.script["name"] else []
        if method == "script.execute":
            self.executed.append(params)
            return {"response": "success", "value": "3 packets transmitted, 3 received"}
        raise AssertionError(method)


@pytest.fixture
def env(monkeypatch):
    fake = FakeZabbix()
    from backend import zabbix_client
    monkeypatch.setattr(zabbix_client, "get_client", lambda: fake)
    monkeypatch.setattr(dr, "get_client", lambda: fake)
    events = []

    async def write_event(action, **kw):
        events.append((action, kw.get("outcome")))

    monkeypatch.setattr(dr.audit, "write_event", write_event)
    for k in ("RST_GATEWAY_SHARED_SECRET", "RST_ADMIN_TOKEN", "RST_SSO_ENABLED"):
        monkeypatch.delenv(k, raising=False)
    dr._pending.clear()
    dr._runs.clear()
    app = FastAPI()
    app.include_router(dr.router)
    return TestClient(app), fake, events


def test_two_step_run(env):
    client, fake, events = env
    r = client.post("/api/diagnostics/run", json={"action": "ping", "hostid": "10"})
    assert r.status_code == 200 and r.json()["confirm_required"]
    assert r.json()["runs_on"] == "Zabbix proxy" and not fake.executed
    tok = r.json()["confirm_token"]

    r = client.post("/api/diagnostics/run", json={"action": "ping", "hostid": "10", "confirm_token": tok})
    assert r.status_code == 200 and "received" in r.json()["output"]
    assert fake.executed == [{"scriptid": "1", "hostid": "10"}]
    # single use
    r = client.post("/api/diagnostics/run", json={"action": "ping", "hostid": "10", "confirm_token": tok})
    assert r.status_code == 409
    assert ("diagnostics_prepare", "success") in events and ("diagnostics_run", "success") in events
    assert ("diagnostics_run", "fail") in events


def test_token_bound_to_host(env):
    client, fake, _ = env
    tok = client.post("/api/diagnostics/run", json={"action": "ping", "hostid": "10"}).json()["confirm_token"]
    r = client.post("/api/diagnostics/run", json={"action": "ping", "hostid": "11", "confirm_token": tok})
    assert r.status_code == 409 and not fake.executed


def test_rejects_unlisted_action_and_agent_script(env):
    client, fake, _ = env
    assert client.post("/api/diagnostics/run", json={"action": "rm -rf /", "hostid": "10"}).status_code == 400
    fake.script["execute_on"] = "0"  # runs on agent → refused
    assert client.post("/api/diagnostics/run", json={"action": "ping", "hostid": "10"}).status_code == 403


def test_rate_limit(env, monkeypatch):
    client, fake, _ = env
    monkeypatch.setenv("RST_DIAG_RPM", "1")
    for expected in (200, 429):
        tok = client.post("/api/diagnostics/run", json={"action": "ping", "hostid": "10"}).json()["confirm_token"]
        r = client.post("/api/diagnostics/run", json={"action": "ping", "hostid": "10", "confirm_token": tok})
        assert r.status_code == expected
    assert len(fake.executed) == 1


def test_role_check(env, monkeypatch):
    from backend import auth

    client, _, _ = env
    body = {"action": "ping", "hostid": "10"}
    for role, status in (("viewer", 403), ("analyst", 200)):
        monkeypatch.setattr(auth, "effective_role", lambda _r, role=role: role)
        assert client.post("/api/diagnostics/run", json=body).status_code == status


def test_rejects_script_without_manual_host_scope(env):
    client, fake, events = env
    fake.script["scope"] = "1"  # action operation, not a manual host action
    r = client.post("/api/diagnostics/run", json={"action": "ping", "hostid": "10"})
    assert r.status_code == 403 and "手动主机操作" in r.json()["detail"]
    assert "confirm_token" not in r.json()
