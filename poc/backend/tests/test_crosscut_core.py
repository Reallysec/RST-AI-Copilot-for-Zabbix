# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Cross-cutting modules ported from the Elastic build: api_errors, output_lang,
llm_reasoning, llm_cost registry (rate-limit buckets), time_window."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import api_errors, llm_reasoning, output_lang, time_window
from backend.api_errors import ApiError


# ── api_errors ──────────────────────────────────────────────────────────────

def test_api_error_carries_code_and_params():
    app = FastAPI()
    api_errors.install(app)

    @app.get("/boom")
    async def boom():
        raise ApiError("connection_test_failed", 502, reason=RuntimeError("timeout"))

    r = TestClient(app).get("/boom")
    assert r.status_code == 502
    assert r.json() == {
        "detail": "测试连接失败：timeout",
        "code": "connection_test_failed",
        "params": {"reason": "timeout"},
    }


def test_unknown_code_is_loud():
    with pytest.raises(KeyError):
        ApiError("no_such_code")


def test_every_message_formats_with_its_own_placeholders():
    import string
    for code, tpl in api_errors.MESSAGES.items():
        names = {f for _, f, _, _ in string.Formatter().parse(tpl) if f}
        ApiError(code, **{n: "x" for n in names})  # must not raise


# ── output_lang ─────────────────────────────────────────────────────────────

def test_directive_only_for_english():
    msgs = [{"role": "system", "content": "中文输出"}, {"role": "user", "content": "q"}]
    output_lang.set_for_request("zh-CN")
    assert output_lang.with_directive(msgs) is msgs
    output_lang.set_for_request("en-US")
    try:
        out = output_lang.with_directive(msgs)
        assert out[0]["content"].endswith(output_lang.EN_DIRECTIVE)
        assert msgs[0]["content"] == "中文输出"  # input untouched
        assert output_lang.t("中", "en") == "en"
        assert output_lang.label("主机失联") == "Host unreachable"
    finally:
        output_lang.set_for_request(None)


# ── llm_reasoning ───────────────────────────────────────────────────────────

def test_reasoning_translation():
    assert llm_reasoning.resolve("auto", None) is None
    assert llm_reasoning.resolve("off", "high") == "none"
    assert llm_reasoning.resolve("auto", "low") == "low"
    fam = llm_reasoning.detect_family("https://ark.cn-beijing.volces.com/api/v3", "doubao-seed")
    assert llm_reasoning.params_for(fam, "doubao-seed", "none") == {"reasoning_effort": "minimal"}
    # Unknown family → send nothing (a wrong param 400s, which is worse than slow).
    assert llm_reasoning.params_for("unknown", "x", "high") == {}
    merged = llm_reasoning.merge_params({"extra_body": {"a": 1}}, {"extra_body": {"b": 2}})
    assert merged["extra_body"] == {"a": 1, "b": 2}


async def test_router_retries_without_reasoning_params_on_400(monkeypatch):
    from backend.llm_router import LLMRouter, Provider

    calls = []

    class _BadRequest(Exception):
        status_code = 400

    class _Completions:
        async def create(self, **kw):
            calls.append(kw)
            if "reasoning_effort" in kw:
                raise _BadRequest("unknown param")
            return "ok"

    class _Client:
        chat = type("C", (), {"completions": _Completions()})()

    p = Provider(id="p", base_url="https://ark.cn-beijing.volces.com/api/v3",
                 api_key="k", model="doubao-x")
    router = LLMRouter([p])
    monkeypatch.setattr(router, "_get_client", lambda _p: _Client())
    resp, used = await router.chat_completion(
        messages=[{"role": "user", "content": "q"}], reasoning="none",
    )
    assert resp == "ok" and used is p
    assert "reasoning_effort" in calls[0] and "reasoning_effort" not in calls[1]


# ── llm_cost registry → rate-limit buckets ──────────────────────────────────

_EXPECTED_LLM_ROUTES = {
    "/api/generate", "/api/generate/stream", "/api/execute",
    "/api/explain-log", "/api/investigate-alert",
    "/api/detection-rule/generate", "/api/triage/batch", "/api/report/incident",
    "/api/suggest-angles", "/api/explain-result",
}


def test_registry_matches_the_gate_and_real_routes():
    import backend.main as main
    from backend import llm_cost

    assert _EXPECTED_LLM_ROUTES <= set(llm_cost.registered())
    paths = set(main.app.openapi()["paths"])
    missing = set(llm_cost.registered()) - paths
    assert not missing, f"registered but no such route: {missing}"


def test_rate_limit_buckets_come_from_registry(monkeypatch):
    import backend.main  # noqa: F401 — registers the routes
    from backend import rate_limit

    monkeypatch.setenv("RST_RATELIMIT_TRIAGE_BATCH", "3")
    rate_limit.reload()
    try:
        assert rate_limit._resolve_bucket("/api/generate") == (30.0, 0.5)
        # stream twin shares the non-stream bucket
        assert rate_limit._resolve_bucket("/api/triage/batch/stream") == (3.0, 0.05)
        assert rate_limit._resolve_bucket("/healthz") is None
        assert rate_limit._resolve_bucket("/api/zabbix-link") is None
    finally:
        rate_limit.reload()


# ── time_window ─────────────────────────────────────────────────────────────

def test_window_replaces_model_time_and_skips_current_problem_lists():
    call = {"method": "history.get", "params": {"time_from": 1, "time_till": 2, "limit": 5}}
    out, mode = time_window.apply_window(call, 100, 200)
    assert mode == time_window.MODE_REPLACED
    assert out["params"] == {"time_from": 100, "time_till": 200, "limit": 5}
    assert call["params"]["time_from"] == 1  # original untouched

    out, mode = time_window.apply_window({"method": "event.get", "params": {}}, 100)
    assert mode == time_window.MODE_ADDED and out["params"] == {"time_from": 100}

    call = {"method": "problem.get", "params": {}}
    out, mode = time_window.apply_window(call, 100)
    assert mode == time_window.MODE_IGNORED and out is call

    assert time_window.apply_window(call, None, None) == (call, None)


def test_resolve_bounds():
    assert time_window.resolve_bounds("1h", now=10_000) == (6400, None)
    assert time_window.resolve_bounds("1h", since="2026-01-01T00:00:00Z") == (1767225600, None)
    assert time_window.resolve_bounds(None, since=5, until="9") == (5, 9)
    assert time_window.resolve_bounds("bogus") == (None, None)
    with pytest.raises(ApiError):
        time_window.resolve_bounds(None, since="yesterday-ish")


async def test_execute_search_applies_ui_window(monkeypatch):
    from backend import zabbix_client as zc

    sent = {}

    class _Cli:
        async def call(self, method, params):
            sent[method] = params
            return []

    monkeypatch.setattr(zc, "get_client", lambda: _Cli())

    async def _groups(_g):
        return ["7"]

    monkeypatch.setattr(zc, "resolve_group_ids", _groups)
    env = await zc.execute_search(
        "Routers", {"method": "event.get", "params": {"time_from": 1}}, since=500, until=900,
    )
    assert sent["event.get"]["time_from"] == 500 and sent["event.get"]["time_till"] == 900
    assert env["_time_window"]["mode"] == "replaced"

    env = await zc.execute_search("Routers", {"method": "problem.get", "params": {}}, time_range="24h")
    assert "time_from" not in sent["problem.get"]
    assert env["_time_range_ignored"] is True


# Provider error text (status lines, request ids) must never reach the UI.
def test_llm_error_hides_provider_text():
    import asyncio as _a
    from backend.api_errors import llm_error, llm_error_event
    from backend.llm_router import AllProvidersFailed

    raw = "Error code: 401 - {'error': 'bad key'} request_id=req-abc"
    cases = [(AllProvidersFailed(raw), 503, "llm_unavailable"),
             (_a.TimeoutError(raw), 504, "llm_timeout"),
             (ValueError(raw), 502, "llm_unparseable"),
             (RuntimeError(raw), 502, "llm_request_failed")]
    for exc, status, code in cases:
        err = llm_error(exc)
        assert (err.status_code, err.code) == (status, code)
        assert "req-abc" not in str(err.detail) and "bad key" not in str(err.detail)
    ev = llm_error_event(RuntimeError(raw))
    assert ev["type"] == "error" and ev["code"] == "llm_request_failed" and "req-abc" not in ev["message"]
