# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import json
import os
from typing import Any

from openai import AsyncOpenAI

from .llm_router import get_router
from . import content_store, llm_reasoning
from .api_errors import llm_error_event
from .prompts import SYSTEM_PROMPT, build_user_prompt
from .solutions import examples_block

_VALID_CONFIDENCE = {"low", "medium", "high"}

# Interactive calls get a short per-request timeout so a hung primary provider
# fails over fast instead of blocking for the long structured-call default
# (180s). Tunable via env. Long calls (triage / investigate / report) keep the
# provider default by not passing a timeout.
_GENERATE_TIMEOUT_S = float(os.environ.get("RST_LLM_GENERATE_TIMEOUT_S", "45") or "45")
_REPAIR_TIMEOUT_S = float(os.environ.get("RST_LLM_REPAIR_TIMEOUT_S", "30") or "30")


def _get_client() -> AsyncOpenAI:
    """Backward-compat shim — returns the FIRST enabled provider's client.

    Kept so legacy code that imported `_get_client` keeps working. New code
    should use `get_router().chat_completion(...)` for failover support.
    """
    router = get_router()
    enabled = next((p for p in router.providers if p.enabled), None)
    if not enabled:
        raise RuntimeError(
            "No enabled LLM provider. Configure llm_providers.yml or set "
            "LLM_API_KEY / LLM_MODEL / LLM_BASE_URL."
        )
    return router._get_client(enabled)


async def generate_dsl(
    question: str,
    index: str,
    mapping: dict[str, Any],
    prior_turns: list[dict[str, Any]] | None = None,
    time_range: str | None = None,
    examples: list[dict[str, Any]] | None = None,
) -> tuple[dict | None, str, str, str | None]:
    """Returns (dsl_or_none, explanation, confidence, confidence_reason).

    Calls the LLM router which tries each enabled provider in order
    (failover) until one succeeds. `examples` are validated calls from
    solutions.py, appended as few-shot references.
    """
    router = get_router()
    user_prompt = build_user_prompt(question, index, mapping, prior_turns=prior_turns, time_range=time_range)
    user_prompt += examples_block(examples)
    resp, provider = await router.chat_completion(
        messages=[
            {"role": "system", "content": content_store.get("prompt.nl2zbx.system", SYSTEM_PROMPT)},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0,
        timeout=_GENERATE_TIMEOUT_S,
    )
    raw = resp.choices[0].message.content or ""
    payload = _parse_json(raw)

    if "dsl" not in payload:
        raise ValueError(f"LLM output missing 'dsl' key. Raw: {raw[:500]}")
    dsl = payload["dsl"]
    if dsl is not None and not isinstance(dsl, dict):
        raise ValueError(f"LLM output 'dsl' must be dict or null. Raw: {raw[:500]}")

    confidence = payload.get("confidence", "medium")
    if not isinstance(confidence, str) or confidence not in _VALID_CONFIDENCE:
        confidence = "medium"

    confidence_reason = payload.get("confidence_reason")
    if confidence_reason is not None and not isinstance(confidence_reason, str):
        confidence_reason = None

    return dsl, payload.get("explanation", ""), confidence, confidence_reason


async def generate_dsl_stream(
    question: str,
    index: str,
    mapping: dict[str, Any],
    prior_turns: list[dict[str, Any]] | None = None,
    time_range: str | None = None,
    examples: list[dict[str, Any]] | None = None,
    reasoning: str | None = None,
):
    """Streaming version of generate_dsl. Yields a series of dicts:

      {type: "thinking", text: <reasoning delta>}   (providers that expose it)
      {type: "chunk", text: <delta>, provider: <id>}
      {type: "done", dsl, explanation, confidence, confidence_reason, raw}
      {type: "error", message: <str>}

    The caller is responsible for serializing these to SSE frames.
    """
    router = get_router()
    user_prompt = build_user_prompt(question, index, mapping, prior_turns=prior_turns, time_range=time_range)
    user_prompt += examples_block(examples)
    messages = [
        {"role": "system", "content": content_store.get("prompt.nl2zbx.system", SYSTEM_PROMPT)},
        {"role": "user", "content": user_prompt},
    ]

    accumulated: list[str] = []
    provider_id: str | None = None

    try:
        async for provider, chunk in router.chat_completion_stream(
            messages=messages, temperature=0,
            # 深度思考开着时不设 45s 上限：路由器给思考档单独的超时（RST_LLM_THINKING_TIMEOUT_S）。
            timeout=None if reasoning == "on" else _GENERATE_TIMEOUT_S,
            reasoning=llm_reasoning.from_request(reasoning, None),
        ):
            provider_id = provider.id
            try:
                d = chunk.choices[0].delta
                delta = d.content
                # 豆包 / DeepSeek / Qwen 把推理增量放在 reasoning_content。
                think = getattr(d, "reasoning_content", None)
            except (AttributeError, IndexError):
                delta, think = None, None
            if isinstance(think, str) and think:
                yield {"type": "thinking", "text": think}
            if not delta:
                continue
            accumulated.append(delta)
            yield {"type": "chunk", "text": delta, "provider": provider_id}
    except Exception as e:  # noqa: BLE001
        yield llm_error_event(e, context="stream")
        return

    raw = "".join(accumulated)
    try:
        payload = _parse_json(raw)
    except ValueError as e:
        yield llm_error_event(e, context="stream-parse")
        return

    if "dsl" not in payload:
        yield llm_error_event(ValueError(f"LLM output missing 'dsl' key. Raw: {raw[:500]}"))
        return
    dsl = payload["dsl"]
    if dsl is not None and not isinstance(dsl, dict):
        yield llm_error_event(ValueError(f"LLM output 'dsl' must be dict or null. Raw: {raw[:500]}"))
        return

    confidence = payload.get("confidence", "medium")
    if not isinstance(confidence, str) or confidence not in _VALID_CONFIDENCE:
        confidence = "medium"
    confidence_reason = payload.get("confidence_reason")
    if confidence_reason is not None and not isinstance(confidence_reason, str):
        confidence_reason = None

    yield {
        "type": "done",
        "dsl": dsl,
        "explanation": payload.get("explanation", ""),
        "confidence": confidence,
        "confidence_reason": confidence_reason,
        "provider": provider_id,
        "raw_chars": len(raw),
    }


_REPAIR_SYSTEM_PROMPT = (
    "你是 Zabbix API（JSON-RPC）专家。给你一个只读的 Zabbix API 调用和它执行时返回的报错，"
    "请修正这个调用使其能成功执行。常见问题：某方法不支持某个参数（如 problem.get 不支持 selectHosts，"
    "应改用 event.get）、参数名拼写错误、output/select 字段非法等。"
    "只输出修正后的 JSON 调用对象 {\"method\":...,\"params\":{...}}，不要解释、不要 Markdown 代码块。"
    "方法必须仍是只读的 *.get。若无法修正就原样返回输入。"
)


async def repair_zabbix_call(dsl: dict[str, Any], error: str) -> dict | None:
    """Ask the LLM to fix a Zabbix call that the API rejected. Returns the
    corrected `{method, params}` dict, or None if it couldn't produce one."""
    router = get_router()
    user_prompt = (
        f"调用:\n{json.dumps(dsl, ensure_ascii=False)}\n\n"
        f"Zabbix 报错:\n{error}\n\n请只返回修正后的 JSON 调用对象。"
    )
    resp, _provider = await router.chat_completion(
        messages=[
            {"role": "system", "content": _REPAIR_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0,
        timeout=_REPAIR_TIMEOUT_S,
    )
    raw = resp.choices[0].message.content or ""
    try:
        fixed = _parse_json(raw)
    except ValueError:
        return None
    if isinstance(fixed, dict) and isinstance(fixed.get("method"), str):
        return fixed
    return None


async def stream_structured(system_prompt: str, user_prompt: str):
    """Generic streaming JSON helper for the long structured calls (trigger /
    triage / investigate). Yields:

      {type: "chunk", text: <delta>}
      {type: "done", payload: <parsed dict>}
      {type: "error", message: <str>}

    The caller normalizes `payload` into its endpoint-specific shape.
    """
    router = get_router()
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    acc: list[str] = []
    try:
        async for provider, chunk in router.chat_completion_stream(messages=messages, temperature=0):
            try:
                delta = chunk.choices[0].delta.content
            except (AttributeError, IndexError):
                delta = None
            if not delta:
                continue
            acc.append(delta)
            yield {"type": "chunk", "text": delta, "provider": provider.id}
    except Exception as e:  # noqa: BLE001
        yield llm_error_event(e, context="stream")
        return
    raw = "".join(acc)
    try:
        payload = _parse_json(raw)
    except ValueError as e:
        yield llm_error_event(e, context="stream-parse")
        return
    yield {"type": "done", "payload": payload}


def _parse_json(text: str) -> dict:
    raw = text
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()

    # 1) strict
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # 2) slice to first {...}
    start = text.find("{")
    end = text.rfind("}")
    candidate = text[start : end + 1] if start >= 0 and end > start else text
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        pass

    # 3) normalize common full-width punctuation that LLMs slip in
    normalized = (
        candidate
        .replace("，", ",")
        .replace("：", ":")
        .replace("；", ";")
        .replace("“", '"').replace("”", '"')
        .replace("‘", "'").replace("’", "'")
    )
    try:
        return json.loads(normalized)
    except json.JSONDecodeError as e:
        raise ValueError(
            f"Cannot parse LLM output as JSON ({e}). "
            f"Raw output (first 1500 chars):\n{raw[:1500]}"
        )
