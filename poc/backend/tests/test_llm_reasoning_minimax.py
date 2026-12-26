# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""MiniMax's own endpoint inlines <think>…</think> into content unless
reasoning_split is sent — on every call, not only when a thinking level is set."""

from backend import llm_reasoning
from backend.llm_router import LLMRouter, Provider


def _provider(base_url: str, model: str) -> Provider:
    return Provider(id="p", enabled=True, base_url=base_url, api_key="x", model=model)


def test_minimax_official_endpoint_is_its_own_family():
    assert llm_reasoning.detect_family("https://api.minimaxi.com/v1", "MiniMax-M3") == "minimax"
    assert llm_reasoning.detect_family("https://api.minimax.io/v1", "MiniMax-M2.5") == "minimax"
    # Hosted on Ark, MiniMax rejects foreign params — stays unknown.
    assert llm_reasoning.detect_family("https://ark.cn-beijing.volces.com/api/v3", "minimax-m2") == "unknown"


def test_reasoning_split_sent_without_thinking_level():
    p = _provider("https://api.minimaxi.com/v1", "MiniMax-M3")
    out, level = LLMRouter._with_reasoning(p, {"model": "MiniMax-M3", "extra_body": {"k": 1}}, None)
    assert level is None
    assert out["extra_body"] == {"k": 1, "reasoning_split": True}


def test_other_families_untouched():
    p = _provider("https://api.openai.com/v1", "gpt-4o-mini")
    out, _ = LLMRouter._with_reasoning(p, {"model": "gpt-4o-mini"}, None)
    assert "extra_body" not in out
