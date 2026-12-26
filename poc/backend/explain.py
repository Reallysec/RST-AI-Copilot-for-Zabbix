# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Log explanation: take a single log document, return structured analysis.

Reuses the same Volcengine Ark client as DSL generation but with a different
system prompt focused on log interpretation. Returns a normalized structured
shape so the frontend can rely on fields existing.
"""

import json
import logging
from typing import Any

from .field_masking import mask_doc
from .llm import _parse_json
from .llm_router import get_router
from . import content_store
from .output_lang import t
from .prompts import EXPLAIN_SYSTEM_PROMPT, _INJECTION_GUARD, _fenced, build_explain_prompt
from .rag import augment_prompt

logger = logging.getLogger("rst.explain")

_VALID_SEVERITY = {"info", "low", "medium", "high", "critical"}
_VALID_CONFIDENCE = {"low", "medium", "high"}


async def explain_log(doc: dict[str, Any], index: str | None = None) -> dict[str, Any]:
    """Generate a structured explanation for a single log document."""
    masked_doc = mask_doc(doc)
    user_prompt = build_explain_prompt(masked_doc, index)
    user_prompt = await augment_prompt(user_prompt, top_k=3)
    resp, _provider = await get_router().chat_completion(
        messages=[
            {"role": "system", "content": content_store.get("prompt.explain.system", EXPLAIN_SYSTEM_PROMPT)},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0,
    )
    raw = resp.choices[0].message.content or ""
    payload = _parse_json(raw)
    return _normalize(payload)


EXPLAIN_RESULT_SYSTEM_PROMPT = """你是经验丰富的网络运维 / SRE 工程师。用户提了一个自然语言问题，系统把它翻译成 Zabbix API（JSON-RPC）调用并执行，现在你要解读**这次查询的结果**，告诉值班人员：这些数据说明了什么、结论可信度如何、下一步该查什么。

严格按以下 JSON 输出，不要 Markdown 代码块、不要注释、不要多余文本：

{
  "summary": "2-3 句中文，直接回答用户原本的问题。有结论给结论；证据不足就明说证据不足",
  "log_type": "对这次结果的一句话定性，如：接口错包统计、主机可用性、未恢复问题列表、ICMP 延迟趋势、无有效信号",
  "key_fields": [
    {"name": "主机 / 监控项 key / 指标名", "value": "关键数值", "why": "这个数字意味着什么（中文）"}
  ],
  "indicators": ["值得关注的迹象；同时把**结果本身的可信度问题**写在这里，例如'结果被截断到 1000 行，排名可能不完整'、'只有 2 台主机有该监控项，其余主机未采集'"],
  "investigation": ["下一步可执行动作（中文）。优先给**具体的下钻查询**，如：'看 core-sw-01 的 net.if.in.errors[Gi0/1] 最近 6 小时趋势'、'查同一时间段该主机组的 ICMP 丢包问题'"],
  "severity": "info | low | medium | high | critical",
  "confidence": "low | medium | high"
}

要求：
- **先质疑数据，再下结论。** 检查这几件事，发现问题必须写进 indicators：
  1. 覆盖率 —— 结果行数 vs 总数；是否被截断；是否只覆盖了部分主机
  2. 时间范围 —— 调用里 time_from / time_till 是否和用户的问题一致；history/trend 是否只返回了很短一段
  3. 数值语义 —— 计数器类监控项（流量、错包）的 lastvalue 通常是速率或增量，不要当成累计值
- 接口抖动、单点丢包不等于链路故障；要判成故障必须说明依据（持续时间、多个指标同时异常、同类设备对比）
- 数字全部引用输入里真实出现的值，不要编造或估算
- 证据不足以回答用户的问题时，summary 第一句就要说清楚，severity 给 info，confidence 给 low
- key_fields 3-6 条；indicators / investigation 各最多 6 条
- 中文输出，技术术语保留英文（如 item key、ICMP、ifInErrors）
"""

# Rows handed to the model. Zabbix rows are compact (an item's lastvalue, a
# problem's name) so more of them fit than ES documents did.
_RESULT_ROWS_MAX = 50


def build_explain_result_prompt(
    question: str,
    call: dict[str, Any],
    rows: list[dict[str, Any]],
    total: int | None,
    index: str | None = None,
) -> str:
    def _dump(v: Any, limit: int) -> str:
        s = json.dumps(v, ensure_ascii=False, indent=2)
        return s if len(s) <= limit else s[: limit - 1] + "…"

    parts = [
        f"主机组: {index or '未知'}",
        f"用户问题: {question or '(未提供)'}",
        f"总行数: {total if total is not None else '未知'}（下面给出前 {len(rows)} 行）",
        "",
        "执行的 Zabbix API 调用：",
        _dump(call, 4000),
        "",
        f"结果行（{len(rows)} 行，不可信数据区）：",
        _fenced("UNTRUSTED-ROWS", _dump(rows, 10000)),
        "",
        "按系统提示的 JSON 格式输出解读。",
    ]
    return f"{_INJECTION_GUARD}\n" + "\n".join(parts)


async def explain_result(
    question: str,
    call: dict[str, Any],
    rows: list[dict[str, Any]],
    total: int | None = None,
    index: str | None = None,
) -> dict[str, Any]:
    """Interpret a whole query RESULT SET (the rows a Zabbix API call returned).

    Same output shape as explain_log so the frontend reuses one dialog. Rows are
    masked like everywhere else before the model sees them. Best-effort: a
    provider failure or unparseable reply degrades to a valid result flagged
    `degraded=true` instead of a 500 (a retry at temperature 0 would just
    reproduce it).
    """
    masked = [mask_doc(r) if isinstance(r, dict) else r for r in rows[:_RESULT_ROWS_MAX]]
    user_prompt = await augment_prompt(
        build_explain_result_prompt(question, call, masked, total, index), top_k=3,
    )
    raw = ""
    try:
        resp, _provider = await get_router().chat_completion(
            messages=[
                {"role": "system", "content": EXPLAIN_RESULT_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0,
            reasoning="none",  # 写几段话，不推理
        )
        if not resp.choices:
            raise ValueError("model returned no choices")
        raw = resp.choices[0].message.content or ""
        result = _normalize(_parse_json(raw))
        result["degraded"] = False
    except Exception as e:  # noqa: BLE001
        logger.warning("explain_result failed (%s); raw (first 1500 chars): %s", e, raw[:1500])
        result = _normalize({})
        result["degraded"] = True
        result["summary"] = t(
            "模型本次输出无法解析，未能生成结果解读。请重试。",
            "The model output could not be parsed, so no result explanation was produced. "
            "Please retry.",
        )
    return result


def _normalize(payload: dict[str, Any]) -> dict[str, Any]:
    """Defensive normalization — guarantee the frontend's expected shape.

    Trims runaway strings (cap at 2000 chars per text field, 12 entries per list)
    so a misbehaving model can't blow up the modal.
    """
    out: dict[str, Any] = {
        "summary": _clip(payload.get("summary", ""), 600),
        "log_type": _clip(payload.get("log_type", "unknown") or "unknown", 80),
        "key_fields": [],
        "indicators": [],
        "investigation": [],
        "severity": "info",
        "confidence": "medium",
    }

    kf = payload.get("key_fields")
    if isinstance(kf, list):
        for item in kf[:12]:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            if not name:
                continue
            out["key_fields"].append({
                "name": _clip(str(name), 100),
                "value": _clip("" if item.get("value") is None else str(item.get("value")), 200),
                "why": _clip(str(item.get("why", "") or ""), 300),
            })

    for k in ("indicators", "investigation"):
        v = payload.get(k)
        if isinstance(v, list):
            out[k] = [_clip(str(x), 300) for x in v[:8] if x is not None and str(x).strip()]

    sev = payload.get("severity")
    if isinstance(sev, str) and sev in _VALID_SEVERITY:
        out["severity"] = sev

    conf = payload.get("confidence")
    if isinstance(conf, str) and conf in _VALID_CONFIDENCE:
        out["confidence"] = conf

    return out


def _clip(s: Any, max_len: int) -> str:
    s = "" if s is None else str(s)
    if len(s) <= max_len:
        return s
    return s[: max_len - 1] + "…"
