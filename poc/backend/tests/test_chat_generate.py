# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Chat page contract: the 深度思考 toggle reaches the router, reasoning deltas
stream as `thinking` frames, and the time picker's 自动 (no window sent) leaves
the model's own time_from/time_till untouched."""

from types import SimpleNamespace

from backend import llm, zabbix_client as zc


def _chunk(content=None, reasoning=None):
    delta = SimpleNamespace(content=content, reasoning_content=reasoning)
    return SimpleNamespace(choices=[SimpleNamespace(delta=delta)])


async def test_stream_forwards_reasoning_and_emits_thinking(monkeypatch):
    seen = {}

    class _Router:
        async def chat_completion_stream(self, **kw):
            seen["reasoning"] = kw.get("reasoning")
            seen["timeout"] = kw.get("timeout")
            p = SimpleNamespace(id="p1")
            yield p, _chunk(reasoning="看一下 CPU 监控项")
            yield p, _chunk(content='{"dsl": {"method": "problem.get", "params": {}}, ')
            yield p, _chunk(content='"explanation": "x", "confidence": "high"}')

    monkeypatch.setattr(llm, "get_router", lambda: _Router())
    evs = [e async for e in llm.generate_dsl_stream("q", "Routers", {}, reasoning="on")]

    assert seen["reasoning"] == "high"
    # Thinking on → no 45 s generate cap; the router applies its thinking timeout.
    assert seen["timeout"] is None
    assert evs[0] == {"type": "thinking", "text": "看一下 CPU 监控项"}
    assert evs[-1]["type"] == "done" and evs[-1]["dsl"]["method"] == "problem.get"

    # Not sent → the router is left alone (provider default).
    _ = [e async for e in llm.generate_dsl_stream("q", "Routers", {})]
    assert seen["reasoning"] is None
    assert seen["timeout"] == llm._GENERATE_TIMEOUT_S


async def test_auto_time_range_keeps_model_window(monkeypatch):
    sent = {}

    class _Cli:
        async def call(self, method, params):
            sent[method] = params
            return []

    async def _groups(_g):
        return ["7"]

    monkeypatch.setattr(zc, "get_client", lambda: _Cli())
    monkeypatch.setattr(zc, "resolve_group_ids", _groups)
    env = await zc.execute_search(
        "Routers", {"method": "event.get", "params": {"time_from": 111, "time_till": 222}},
    )
    assert sent["event.get"]["time_from"] == 111 and sent["event.get"]["time_till"] == 222
    # The window the question asked for is reported, so the UI can say "按问题：…".
    assert env["_time_window"] == {"mode": "question", "time_from": 111, "time_till": 222}
    assert "_time_range_ignored" not in env
    env = await zc.execute_search("Routers", {"method": "event.get", "params": {}})
    assert "_time_window" not in env
