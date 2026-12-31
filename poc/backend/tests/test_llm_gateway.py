# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""RST AI Fabric / OpenAI-compatible gateway support in the LLM router:
error codes → coded UI errors + failover decisions, inline <think> splitting,
per-provider TLS options, and the "test connection" probe (GET /models).

HTTP is faked with httpx.MockTransport underneath the real OpenAI SDK, so the
SDK's own error parsing (body → .code, X-Request-Id → .request_id) is exercised.
"""

import asyncio
import json
import ssl
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from openai import AsyncOpenAI

from backend import llm_reasoning, llm_router
from backend.api_errors import llm_error
from backend.llm_router import (
    AllProvidersFailed, LLMGatewayError, LLMRouter, Provider, classify_gateway_error,
)


# ── fakes ────────────────────────────────────────────────────────────────────

def _err(status: int, code: str, message: str = "nope", rid: str = "req-123") -> httpx.Response:
    headers = {"x-request-id": rid}
    if status == 429:
        headers["retry-after"] = "1"
    return httpx.Response(status, headers=headers,
                          json={"error": {"message": message, "type": "error", "code": code}})


def _completion(content: str) -> httpx.Response:
    return httpx.Response(200, json={
        "id": "c1", "object": "chat.completion", "created": 0, "model": "m",
        "choices": [{"index": 0, "finish_reason": "stop",
                     "message": {"role": "assistant", "content": content}}],
    })


def _sse(pieces: list[str]) -> httpx.Response:
    frames = []
    for i, piece in enumerate(pieces):
        last = i == len(pieces) - 1
        frames.append("data: " + json.dumps({
            "id": "c1", "object": "chat.completion.chunk", "created": 0, "model": "m",
            "choices": [{"index": 0, "delta": {"content": piece},
                         "finish_reason": "stop" if last else None}],
        }) + "\n\n")
    frames.append("data: [DONE]\n\n")
    return httpx.Response(200, headers={"content-type": "text/event-stream"},
                          content="".join(frames).encode())


def _client(handler, api_key: str = "sk-rst-test") -> AsyncOpenAI:
    return AsyncOpenAI(api_key=api_key, base_url="http://fabric.test:8080/v1",
                       max_retries=0, http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def _router(monkeypatch, handlers: dict) -> tuple[LLMRouter, dict]:
    """One provider per handler, in order. Returns the router and a per-provider call count."""
    from backend import ee_loader, license_state

    monkeypatch.setattr(ee_loader.load_ee("licensing") or license_state, "premium_entitled", lambda _f: True)
    providers = [Provider(id=pid, base_url="http://fabric.test:8080/v1", api_key="sk-rst-x",
                          model="qwen3-32b") for pid in handlers]
    calls = {pid: 0 for pid in handlers}

    def make(pid):
        def handler(request):
            calls[pid] += 1
            return handlers[pid](request)
        return handler

    clients = {pid: _client(make(pid)) for pid in handlers}
    router = LLMRouter(providers)
    monkeypatch.setattr(router, "_get_client", lambda p: clients[p.id])
    return router, calls


_MSG = [{"role": "user", "content": "q"}]


# ── error classification ────────────────────────────────────────────────────

@pytest.mark.parametrize("status,code,api_code,failover", [
    (401, "invalid_api_key", "llm_gw_key_invalid", True),
    (401, "key_expired", "llm_gw_key_invalid", True),
    (403, "model_not_allowed", "llm_gw_model_not_allowed", True),
    (403, "ip_not_allowed", "llm_gw_ip_not_allowed", True),
    (403, "license_required", "llm_gw_license_required", True),
    (404, "model_not_found", "llm_gw_model_not_found", True),
    (429, "rate_limit_tpm", "llm_gw_rate_limited", True),
    (429, "model_busy", "llm_gw_rate_limited", True),
    (429, "insufficient_quota", "llm_gw_quota_exhausted", True),
    (429, "budget_exceeded", "llm_gw_quota_exhausted", True),
    (402, "insufficient_balance", "llm_gw_insufficient_balance", True),
    (413, "body_too_large", "llm_gw_body_too_large", True),
    (502, "upstream_unavailable", "llm_gw_upstream_unavailable", True),
    (400, "invalid_json", "llm_gw_invalid_request", False),
    (400, "content_blocked", "llm_gw_content_blocked", False),
    (400, "pii_blocked", "llm_gw_pii_blocked", False),
    # no / unknown code → status fallback
    (401, "", "llm_gw_key_invalid", True),
    (429, "something_new", "llm_gw_rate_limited", True),
    (403, "", "llm_gw_forbidden", True),
])
async def test_gateway_codes_map_to_api_codes(monkeypatch, status, code, api_code, failover):
    router, _ = _router(monkeypatch, {"p": lambda _r: _err(status, code)})
    with pytest.raises(LLMGatewayError) as ei:
        await router.chat_completion(messages=_MSG)
    err = ei.value
    assert err.code == api_code
    assert err.request_id == "req-123"
    # The UI never sees the gateway's 401/403 (the frontend reads 401 as "signed out").
    assert err.status_code in (400, 502, 503)
    failure = classify_gateway_error(err.__cause__)
    assert failure is not None and failure.failover is failover


async def test_unrecognised_errors_keep_generic_handling(monkeypatch):
    router, _ = _router(monkeypatch, {"p": lambda _r: httpx.Response(500, json={"error": {"message": "x"}})})
    with pytest.raises(AllProvidersFailed) as ei:
        await router.chat_completion(messages=_MSG)
    assert not isinstance(ei.value, LLMGatewayError)
    assert llm_error(ei.value).code == "llm_unavailable"


async def test_content_blocked_skips_reasoning_retry(monkeypatch):
    router, calls = _router(monkeypatch, {"fabric": lambda _r: _err(400, "pii_blocked")})
    with pytest.raises(LLMGatewayError):
        await router.chat_completion(messages=_MSG, reasoning="none")
    assert calls["fabric"] == 1


async def test_key_details_never_reach_the_ui(monkeypatch):
    router, _ = _router(monkeypatch, {"p": lambda _r: _err(401, "invalid_api_key", message="key sk-rst-SECRET bad")})
    with pytest.raises(LLMGatewayError) as ei:
        await router.chat_completion(messages=_MSG)
    assert "SECRET" not in ei.value.detail and "reason" not in ei.value.params


def test_tls_failure_is_recognised():
    inner = ssl.SSLCertVerificationError("certificate verify failed: self-signed certificate")
    outer = RuntimeError("Connection error.")
    outer.__cause__ = inner
    f = classify_gateway_error(outer)
    assert f is not None and f.api_code == "llm_gw_tls_failed" and f.failover


def _self_signed(tmp_path) -> ssl.SSLContext:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "127.0.0.1")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=1))
            .sign(key, hashes.SHA256()))
    pem = tmp_path / "server.pem"
    pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM) + key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(pem)
    return ctx


@pytest.mark.parametrize("server_tls,verify,code", [
    (True, False, "llm_timeout"),         # connected fine, the model is just slow
    (True, True, "llm_gw_tls_failed"),    # untrusted certificate
    (False, False, "llm_gw_tls_failed"),  # handshake fails: the port speaks plain HTTP
])
async def test_https_timeout_is_not_a_tls_failure(monkeypatch, tmp_path, server_tls, verify, code):
    """A read timeout over TLS has ssl.SSLWantReadError (an SSLError) in its chain."""
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    async def serve(reader, writer):
        if server_tls:
            await reader.read()  # never answers
        else:
            await reader.read(1)
            writer.write(b"HTTP/1.1 400 Bad Request\r\n\r\n")
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0, ssl=_self_signed(tmp_path) if server_tls else None)
    try:
        port = server.sockets[0].getsockname()[1]
        p = Provider(id="p", base_url=f"https://127.0.0.1:{port}/v1", api_key="k", model="m", tls_verify=verify)
        with pytest.raises((LLMGatewayError, AllProvidersFailed)) as ei:
            await LLMRouter([p]).chat_completion(messages=_MSG, timeout=1.0)
    finally:
        server.close()
    assert llm_error(ei.value).code == code


# ── <think> splitting ───────────────────────────────────────────────────────

def test_split_think():
    assert llm_reasoning.split_think("<think>\nplan\n</think>\n\n{\"a\":1}") == ("plan", '{"a":1}')
    assert llm_reasoning.split_think("<think>\n\n</think>\n\nanswer") == ("", "answer")
    # template put the opening tag in the prompt: only the closing one comes back
    assert llm_reasoning.split_think("plan</think>answer") == ("plan", "answer")
    assert llm_reasoning.split_think("no tags here") == ("", "no tags here")
    assert llm_reasoning.split_think("") == ("", "")


def _run_splitter(pieces):
    sp = llm_reasoning.ThinkTagSplitter()
    think, content = "", ""
    for piece in pieces:
        t, c = sp.feed(piece)
        think, content = think + t, content + c
    t, c = sp.flush()
    return think + t, content + c


@pytest.mark.parametrize("text,expected", [
    ("<think>let me see</think>\n\n{\"a\": 1}", ("let me see", '{"a": 1}')),
    ("  \n<think></think>answer", ("", "answer")),
    ("plain answer, no think", ("", "plain answer, no think")),
    ("<b>html first</b>", ("", "<b>html first</b>")),
    ("<think>never closed", ("never closed", "")),
    ("<thi", ("", "<thi")),
    ("<think>a < b </thin and more</think>ok", ("a < b </thin and more", "ok")),
])
def test_stream_splitter_any_chunking(text, expected):
    # every way of cutting the text into two pieces, plus one char at a time
    for cut in range(len(text) + 1):
        assert _run_splitter([text[:cut], text[cut:]]) == expected, cut
    assert _run_splitter(list(text)) == expected


async def test_non_stream_think_moved_to_reasoning_content(monkeypatch):
    router, _ = _router(monkeypatch, {"p": lambda _r: _completion("<think>\nhmm\n</think>\n\n{\"dsl\": null}")})
    resp, _p = await router.chat_completion(messages=_MSG)
    msg = resp.choices[0].message
    assert msg.content == '{"dsl": null}' and msg.reasoning_content == "hmm"


async def test_stream_think_split_across_chunks(monkeypatch):
    router, _ = _router(monkeypatch, {"p": lambda _r: _sse(["<th", "ink>plan", " more</th", "ink>\n\n{\"a\"", ": 1}"])})
    think, content = [], []
    async for _p, chunk in router.chat_completion_stream(messages=_MSG):
        d = chunk.choices[0].delta
        if getattr(d, "reasoning_content", None):
            think.append(d.reasoning_content)
        if d.content:
            content.append(d.content)
    assert "".join(think) == "plan more" and "".join(content) == '{"a": 1}'


async def test_stream_reasoning_parser_output_untouched(monkeypatch):
    """vLLM with --reasoning-parser already splits; content passes through unchanged."""
    def handler(_r):
        frames = [
            {"choices": [{"index": 0, "delta": {"reasoning_content": "think"}, "finish_reason": None}]},
            {"choices": [{"index": 0, "delta": {"content": "{\"a\": 1}"}, "finish_reason": "stop"}]},
        ]
        body = "".join("data: " + json.dumps({"id": "c", "object": "chat.completion.chunk", "created": 0,
                                               "model": "m", **f}) + "\n\n" for f in frames)
        return httpx.Response(200, headers={"content-type": "text/event-stream"},
                              content=(body + "data: [DONE]\n\n").encode())

    router, _ = _router(monkeypatch, {"p": handler})
    got = [(getattr(c.choices[0].delta, "reasoning_content", None), c.choices[0].delta.content)
           async for _p, c in router.chat_completion_stream(messages=_MSG)]
    assert got == [("think", None), (None, '{"a": 1}')]


# ── thinking switch for vLLM / Fabric ───────────────────────────────────────

def test_qwen_on_vllm_uses_chat_template_kwargs():
    fam = llm_reasoning.detect_family("http://fabric.internal:8080/v1", "qwen3-32b")
    assert fam == "vllm"
    assert llm_reasoning.params_for(fam, "qwen3-32b", "none") == {
        "extra_body": {"chat_template_kwargs": {"enable_thinking": False}}}
    assert llm_reasoning.params_for(fam, "qwen3-32b", "high") == {
        "extra_body": {"chat_template_kwargs": {"enable_thinking": True}}}
    # Bailian (DashScope) keeps its own top-level switch.
    assert llm_reasoning.detect_family(
        "https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen3-32b") == "dashscope"
    # Qwen hosted on Ark still goes by the Ark rules.
    assert llm_reasoning.detect_family("https://ark.cn-beijing.volces.com/api/v3", "qwen3-32b") == "ark"


# ── no SDK-level retries ────────────────────────────────────────────────────

@pytest.mark.parametrize("tls", [{}, {"tls_verify": False}])
async def test_timeout_sends_one_request(monkeypatch, tls):
    """The SDK retries twice by default, turning one timeout into three.

    A real local server that never answers: the SDK's HTTP library differs
    between major versions (httpx / httpx2), so there is no one place to patch."""
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    sent = []

    async def hang(reader, writer):
        sent.append((await reader.readline()).split()[1])
        await reader.read()  # until the client gives up
        writer.close()

    server = await asyncio.start_server(hang, "127.0.0.1", 0)
    try:
        port = server.sockets[0].getsockname()[1]
        p = Provider(id="p", base_url=f"http://127.0.0.1:{port}/v1", api_key="k", model="m", **tls)
        with pytest.raises(AllProvidersFailed, match="timed out"):
            await LLMRouter([p]).chat_completion(messages=[{"role": "user", "content": "x"}], timeout=0.5)
    finally:
        server.close()
    assert sent == [b"/v1/chat/completions"] and p.consec_failures == 1


# ── TLS options ─────────────────────────────────────────────────────────────

def test_build_client_tls_plumbing(monkeypatch, tmp_path):
    import certifi

    seen = []

    class _Recorder(httpx.AsyncClient):
        def __init__(self, **kw):
            seen.append(kw.get("verify"))
            super().__init__()

    monkeypatch.setattr(llm_router, "DefaultAsyncHttpxClient", _Recorder)
    base = dict(id="p", base_url="https://fabric.internal/v1", api_key="k", model="m")

    llm_router.build_client(Provider(**base))
    assert seen == []  # default settings: SDK's own client, untouched

    c = llm_router.build_client(Provider(**base, tls_verify=False))
    assert seen[-1] is False and isinstance(c._client, _Recorder)

    llm_router.build_client(Provider(**base, ca_bundle=certifi.where()))
    assert isinstance(seen[-1], ssl.SSLContext) and seen[-1].verify_mode == ssl.CERT_REQUIRED

    # skip-verify wins over a CA path
    llm_router.build_client(Provider(**base, ca_bundle=certifi.where(), tls_verify=False))
    assert seen[-1] is False


@pytest.fixture
def cfg(monkeypatch, tmp_path):
    path = tmp_path / "llm_providers.yml"
    monkeypatch.setenv("RST_LLM_CONFIG", str(path))
    monkeypatch.setattr(llm_router, "_router", None)
    yield path
    llm_router.reset()


def test_save_providers_persists_tls_options(cfg):
    import certifi
    import yaml

    base = {"base_url": "https://fabric.internal/v1", "api_key": "sk-rst-a", "model": "qwen3-32b"}
    status = llm_router.save_providers([
        {"id": "fabric", **base, "ca_bundle": certifi.where(), "tls_verify": True},
        {"id": "debug", **base, "tls_verify": False},
        {"id": "plain", **base},
    ])
    saved = {e["id"]: e for e in yaml.safe_load(cfg.read_text(encoding="utf-8"))["providers"]}
    assert saved["fabric"]["ca_bundle"] == certifi.where() and "tls_verify" not in saved["fabric"]
    assert saved["debug"]["tls_verify"] is False and "ca_bundle" not in saved["debug"]
    assert "ca_bundle" not in saved["plain"] and "tls_verify" not in saved["plain"]

    by_id = {p["id"]: p for p in status["providers"]}
    assert by_id["fabric"]["ca_bundle"] == certifi.where() and by_id["fabric"]["tls_verify"] is True
    assert by_id["debug"]["tls_verify"] is False
    loaded = {p.id: p for p in llm_router.get_router().providers}
    assert loaded["debug"].tls_verify is False and loaded["fabric"].ca_bundle == certifi.where()


def test_save_providers_rejects_missing_ca(cfg, tmp_path):
    with pytest.raises(ValueError, match="CA"):
        llm_router.save_providers([{"id": "f", "base_url": "https://x/v1", "api_key": "k",
                                    "model": "m", "ca_bundle": str(tmp_path / "nope.pem")}])


def test_yaml_string_false_is_false(cfg):
    cfg.write_text("providers:\n  - id: f\n    base_url: https://x/v1\n    api_key: k\n"
                   "    model: m\n    tls_verify: 'false'\n", encoding="utf-8")
    assert llm_router.get_router().providers[0].tls_verify is False


# ── test connection (GET /models) ───────────────────────────────────────────

def _probe_with(monkeypatch, handler):
    seen = {}

    def build(p):
        seen["provider"] = p
        return _client(handler, api_key=p.api_key)

    monkeypatch.setattr(llm_router, "build_client", build)
    return seen


async def test_probe_lists_models(monkeypatch):
    def handler(request):
        assert request.url.path.endswith("/models")
        assert request.headers["authorization"] == "Bearer sk-rst-typed"
        return httpx.Response(200, json={"object": "list", "data": [
            {"id": "qwen3-32b", "object": "model", "created": 0, "owned_by": "rst"},
            {"id": "qwen3-8b", "object": "model", "created": 0, "owned_by": "rst"}]})

    seen = _probe_with(monkeypatch, handler)
    out = await llm_router.probe_provider({
        "id": "fabric", "base_url": "https://fabric.internal/v1", "api_key": "sk-rst-typed",
        "model": "qwen3-14b", "tls_verify": False})
    assert out == {"ok": True, "models": ["qwen3-32b", "qwen3-8b"], "model_available": False}
    assert seen["provider"].tls_verify is False


async def test_probe_maps_gateway_errors(monkeypatch):
    _probe_with(monkeypatch, lambda _r: _err(401, "key_disabled", rid="req-probe"))
    out = await llm_router.probe_provider({"id": "f", "base_url": "http://g:8080/v1", "api_key": "sk-rst-x"})
    assert out["ok"] is False and out["code"] == "llm_gw_key_invalid"
    assert out["request_id"] == "req-probe" and out["params"]["provider"] == "f"


async def test_probe_connection_error(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    _probe_with(monkeypatch, handler)
    out = await llm_router.probe_provider({"base_url": "http://g:8080/v1", "api_key": "sk-rst-x"})
    assert out["ok"] is False and out["code"] == "connection_test_failed"


async def test_probe_stored_key_only_goes_to_stored_host(monkeypatch):
    stored = Provider(id="fabric", base_url="http://fabric.internal:8080/v1", api_key="sk-rst-stored", model="m")
    monkeypatch.setattr(llm_router, "_router", LLMRouter([stored]))
    sent = []

    def handler(request):
        sent.append(request.headers["authorization"])
        return httpx.Response(200, json={"object": "list", "data": []})

    _probe_with(monkeypatch, handler)
    out = await llm_router.probe_provider({"id": "fabric", "base_url": "http://evil.example:8080/v1"})
    assert out["code"] == "secret_reentry_required" and sent == []
    out = await llm_router.probe_provider({"id": "fabric", "base_url": "http://fabric.internal:8080/v1"})
    assert out["ok"] is True and sent == ["Bearer sk-rst-stored"]
    monkeypatch.setattr(llm_router, "_router", None)


async def test_probe_requires_a_key(monkeypatch):
    monkeypatch.setattr(llm_router, "_router", LLMRouter([]))
    out = await llm_router.probe_provider({"id": "new", "base_url": "http://g:8080/v1"})
    assert out["code"] == "llm_gw_key_missing"
    out = await llm_router.probe_provider({"base_url": "not a url", "api_key": "k"})
    assert out["code"] == "invalid_request"
