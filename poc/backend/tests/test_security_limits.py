# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Limits an ordinary or anonymous caller must not get around: which Zabbix reads
are possible, request size, and work done per request."""
import asyncio
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ValidationError

from backend import auth_routes, body_limit, main, schemas, session_auth
from backend import triage
from backend import zabbix_client as zc
from backend.field_masking import mask_doc
from backend.validator import strip_secrets, validate_dsl
from test_whitelist_scope import fake  # noqa: F401 — fixture


@pytest.mark.parametrize("method", ["usermacro.get", "mediatype.get", "user.get", "script.get",
                                    "token.get", "auditlog.get", "host.update", "Problem.get"])
def test_only_listed_methods(method):
    with pytest.raises(ValueError):
        validate_dsl({"method": method, "params": {}})


def test_no_oracle_on_secret_fields():
    validate_dsl({"method": "host.get", "params": {"filter": {"name": ["a"]}}})
    with pytest.raises(ValueError):
        validate_dsl({"method": "host.get", "params": {"search": {"tls_psk": "a"}}})


def test_strip_secrets_nested():
    assert strip_secrets({"key_": "ssh.run[x]", "params": "mysql -pX"}) == {"key_": "ssh.run[x]"}
    assert strip_secrets({"name": "web", "url": "https://x/?key=K", "http_proxy": "http://u:p@px"}) == {"name": "web"}
    row = {"name": "h", "macros": [{"macro": "{$P}", "value": "x"}],
           "interfaces": [{"ip": "10.0.0.1", "details": {"version": "2", "community": "x"}}]}
    assert strip_secrets(row) == {"name": "h", "interfaces": [{"ip": "10.0.0.1", "details": {"version": "2"}}]}


async def test_execute_strips_and_caps(fake):  # noqa: F811
    fake.handlers["item.get"] = [{"itemid": "1", "name": "n", "password": "x"}]
    out = await zc.execute_search("Network/Core", {"method": "item.get", "params": {"limit": 10**8}})
    assert fake.params_of("item.get")[-1]["limit"] == zc._MAX_RESULT_ROWS + 1
    assert out["hits"]["hits"][0]["_source"] == {"itemid": "1", "name": "n"}


@pytest.mark.parametrize("groupids", [None, ["2"], []])
async def test_triage_query_cannot_leave_the_allowed_groups(fake, monkeypatch, groupids):  # noqa: F811
    monkeypatch.setattr(triage, "get_client", lambda: fake)
    fake.handlers["problem.get"] = []
    await triage._fetch_alerts("Network/Core", {"params": {
        "groupids": groupids, "limit": 10**8, "selectHosts": "extend", "severities": [5]}}, 60, 50)
    p = fake.params_of("event.get")[-1]
    assert p["groupids"] == ["1"] and p["limit"] == 50 and p["severities"] == [5]
    assert p["selectHosts"] == ["hostid", "name"]


async def test_trigger_cannot_name_another_host(fake):  # noqa: F811
    fake.handlers["trigger.create"] = {"triggerids": ["9"]}
    for rule in ({"expression": "last(/h20/icmpping)=0"},
                 {"expression": "last(/Network/Core/icmpping)=0", "recovery_expression": "last( /h20/icmpping)=1"}):
        with pytest.raises(zc.ZabbixApiError):
            await zc.create_trigger("Network/Core", rule)
    assert not fake.params_of("trigger.create")
    out = await zc.create_trigger("Network/Core", {"expression": "last(/Network/Core/vfs.fs.size[/,pused])>90"})
    assert out["expression"] == "last(/h10/vfs.fs.size[/,pused])>90"


@pytest.mark.parametrize("text", ["a." * 100_000, "a" * 200_000 + "@", "eyJ-" * 10_000, "x@" + "a." * 100_000],
                         ids=["dots", "run", "jwt", "domain"])
def test_masking_time_is_bounded(text):
    t = time.perf_counter()
    mask_doc({"m": text}, "cloud")
    assert time.perf_counter() - t < 3


def test_masking_still_finds_the_same_things():
    # Joined here so that secret scanners don't take the sample for a real token.
    jwt = ".".join(["eyJhbGciOiJIUzI1NiJ9", "eyJzdWIiOiIxMjM0In0", "c2lnbmF0dXJl"])
    out = mask_doc({"m": f"to ops.team+x@corp.example.com token {jwt}"}, "cloud")["m"]
    assert "ops.team" not in out and "***@corp.example.com" in out and jwt not in out


class Body(BaseModel):
    x: str


def _limited():
    app = FastAPI()

    @app.post("/api/auth/login")
    @app.post("/api/other")
    async def _post(b: Body):
        return {"n": len(b.x)}

    app.add_middleware(body_limit.BodyLimitMiddleware)
    return TestClient(app)


def test_body_limit_declared_and_chunked():
    c = _limited()
    big = b'{"x":"' + b"a" * body_limit.MAX_AUTH_BODY + b'"}'
    assert c.post("/api/auth/login", content=big).status_code == 413
    assert c.post("/api/auth/login", content=iter([big[:50_000], big[50_000:]])).status_code == 413
    assert c.post("/api/other", content=big, headers={"content-type": "application/json"}).status_code == 200
    assert c.post("/api/auth/login", json={"x": "ok"}).status_code == 200
    assert any(m.cls is body_limit.BodyLimitMiddleware for m in main.app.user_middleware)


def test_feedback_is_bounded(tmp_path, monkeypatch):
    with pytest.raises(ValidationError):
        schemas.FeedbackRequest(question="q", index="i", correct=False, dsl={"a": "x" * 20_000})
    monkeypatch.setattr(main, "_FAILED_CASES_PATH", tmp_path / "cases.yml")
    monkeypatch.setattr(main, "_MAX_FAILED_CASES", 3)
    for i in range(5):
        main._append_failed_case({"id": str(i), "question": "中文"})
    assert [c["id"] for c in main._load_failed_cases()["cases"]] == ["2", "3", "4"]


async def test_parallel_guesses_hit_the_throttle(monkeypatch):
    from starlette.requests import Request
    session_auth._reset_throttle_for_tests()
    monkeypatch.setattr(session_auth, "login_enabled", lambda: True)
    monkeypatch.setattr(session_auth, "default_password_blocks", lambda *_: False)
    calls = []
    monkeypatch.setattr(session_auth, "verify_credentials", lambda *a: calls.append(a) or time.sleep(0.02))
    req = Request({"type": "http", "method": "POST", "path": "/", "headers": [], "client": ("10.9.9.9", 1)})
    body = auth_routes.LoginRequest(username="admin", password="x")
    res = await asyncio.gather(*(auth_routes.auth_login(body, req) for _ in range(60)), return_exceptions=True)
    assert len(calls) == session_auth._MAX_FAILURES
    assert sorted({e.status_code for e in res}) == [401, 429]
    session_auth._reset_throttle_for_tests()


def test_success_keeps_other_failures_of_the_address():
    session_auth._reset_throttle_for_tests()
    for user in ("a", "b", "me"):
        session_auth.record_failure("10.0.0.1", user)
    session_auth.clear_failures("10.0.0.1", "me")
    assert len(session_auth._failures["10.0.0.1"]) == 2
    session_auth._reset_throttle_for_tests()


async def test_ledger_resolve_stays_in_scope(fake, monkeypatch):  # noqa: F811
    from backend.enrich import ledger as lg

    async def rows():
        return [{"host": "h10.other", "hostid": "20"}, {"host": "h10", "hostid": "10"}, {"host": "h20", "hostid": "20"}, {"host": "csv1", "hostid": None}]

    monkeypatch.setattr(lg, "ledger", rows)
    assert (await lg.resolve("h10"))["hostid"] == "10"
    assert await lg.resolve("h20") is None and await lg.resolve("csv1") is None


async def test_checkup_names_only_allowed_hosts(fake):  # noqa: F811
    from backend.platform_ops import probe

    fake.handlers["item.get"] = lambda p: "0" if p.get("countOutput") else []
    _, err = await probe.item_counts()
    assert err is None
    listing = [p for p in fake.params_of("item.get") if not p.get("countOutput")]
    assert [p["groupids"] for p in listing] == [["1"]]


async def test_baseline_run_history_is_scoped(fake, monkeypatch):  # noqa: F811
    from backend import baseline_routes

    async def runs(size):
        return [{"run_id": "r", "eol": {"hosts": [{"hostid": "10"}, {"hostid": "20"}]}}, {"run_id": "q", "eol": None}]

    monkeypatch.setattr(baseline_routes.store, "list_runs", runs)
    out = await baseline_routes.baseline_list_runs()
    assert out["runs"][0]["eol"]["hosts"] == [{"hostid": "10"}]


def test_saved_secrets_stay_with_their_host(tmp_path, monkeypatch):
    from backend import llm_router, settings
    from backend.api_errors import ApiError

    monkeypatch.setenv("RST_LLM_CONFIG", str(tmp_path / "llm.yml"))
    llm_router.reset()
    p = {"id": "p", "base_url": "https://a.example/v1", "api_key": "k", "model": "m"}
    try:
        llm_router.save_providers([p])
        llm_router.save_providers([{**p, "api_key": "", "base_url": "https://a.example/v2"}])
        with pytest.raises(ApiError):
            llm_router.save_providers([{**p, "api_key": "", "base_url": "https://b.example/v1"}])
    finally:
        llm_router.reset()

    monkeypatch.setenv("RST_SETTINGS_FILE", str(tmp_path / "settings.yml"))
    monkeypatch.setenv("RST_AUDIT_WEBHOOK_URL", "https://a.example/x")
    monkeypatch.setenv("RST_AUDIT_WEBHOOK_HEADERS", "Authorization: x")
    settings.save({"audit.webhook_url": "https://a.example/y"})
    with pytest.raises(ApiError):
        settings.save({"audit.webhook_url": "https://b.example/", "audit.webhook_headers": "<set · 3 chars>"})


def test_switching_audit_off_is_recorded(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_SETTINGS_FILE", str(tmp_path / "settings.yml"))
    monkeypatch.setenv("RST_AUDIT_ENABLED", "true")
    seen = []

    async def insert(body):
        seen.append(body)

    monkeypatch.setattr(main.audit.audit_store, "insert", insert)
    with TestClient(main.app, client=("127.0.0.1", 1)) as c:
        assert c.post("/api/settings", json={"audit.enabled": False}).status_code == 200
        c.get("/healthz")
    assert [e["extra"]["audit_enabled"] for e in seen if e["action"] == "settings_save"] == [False]
