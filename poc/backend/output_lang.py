# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Language the model writes user-facing text in: follows the analyst's UI language.

The prompts are written in Chinese and several of them say "中文输出" outright.
Rather than fork every prompt, the router appends one directive to the system
message when the caller's language is English; the directive explicitly overrides
the Chinese-output lines above it. Every model call (including the paid engines)
goes through `LLMRouter.chat_completion[_stream]`, so that is the one choke point.

Where the language comes from:
  * a request — the `rst_lang` cookie the frontend writes whenever the UI language
    changes (cookies ride on every same-origin call, SSE included);
  * no request (scheduled inspections and reports, webhook ingest) —
    `RST_OUTPUT_LANG`, default zh.

Stored output (investigation reports, trigger designs, triage verdicts) stays in the
language it was generated in; nothing is re-translated on read.
"""

from __future__ import annotations

import contextvars
import os
import re
from typing import Any

COOKIE = "rst_lang"

_lang: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "rst_output_lang", default=None
)

EN_DIRECTIVE = (
    "Output language: English. Write every human-readable string you produce "
    "(explanations, summaries, reports, verdicts, trigger names and descriptions, "
    "recommendations) in English, even where the instructions above ask for Chinese. "
    "That includes short label fields such as the problem type or impact phase: the "
    "Chinese examples in the schema only show the kind of value wanted, so answer with "
    "the English equivalent (e.g. Host unreachable, Interface flapping, Resource "
    "saturation). "
    "Keep JSON keys, Zabbix API method names and params, item keys, SNMP OIDs, trigger "
    "expressions, host and host group names from the data, and other identifiers "
    "exactly as they are."
)


def _normalize(value: str | None) -> str | None:
    v = (value or "").strip().lower()
    if v.startswith("en"):
        return "en"
    if v.startswith("zh"):
        return "zh"
    return None


def default_lang() -> str:
    return _normalize(os.environ.get("RST_OUTPUT_LANG")) or "zh"


def set_for_request(value: str | None) -> None:
    """Record the current request's UI language (cookie value); unknown → default."""
    _lang.set(_normalize(value))


def current() -> str:
    return _lang.get() or default_lang()


class Text(str):
    """What t() returns: the picked string, still carrying both versions.

    Lets text that is stored and shown later (a delivery record's error) keep the
    other language too; everywhere else it is just a str."""
    zh: str
    en: str


def t(zh: str, en: str) -> str:
    """Pick the fixed UI/report/notification text for the current language.

    Used for strings the backend renders itself (checkup verdicts, report headings,
    notification templates); model output goes through `with_directive` instead."""
    s = Text(en if current() == "en" else zh)
    s.zh, s.en = zh, en
    return s


# The Chinese label examples in the prompts' schemas (alert_type /
# problem type). The directive asks for English, but the model still copies an
# example now and then; this backstops the ones it copies verbatim.
_LABELS_EN = {
    "资源饱和": "Resource saturation", "主机失联": "Host unreachable",
    "服务不可用": "Service unavailable", "网络异常": "Network anomaly",
    "配置漂移": "Configuration drift", "容量趋势": "Capacity trend",
    "接口抖动": "Interface flapping", "链路中断": "Link down",
    "丢包": "Packet loss", "设备重启": "Device reboot",
}


_CJK = re.compile(r"[　-〿一-鿿＀-￯]")


def label(value: Any) -> Any:
    """English form of a schema label the model wrote (partly) in Chinese.

    Seen in practice: the bare example ("可疑外联") and a mixed form
    ("可疑外联 (Suspicious outbound beacon / C2)"). Prefer the model's own English,
    then the known example, then whatever is left without the Chinese."""
    if current() != "en" or not isinstance(value, str) or not _CJK.search(value):
        return value
    m = re.search(r"[(（]([^()（）]*)[)）]", value)
    if m and m.group(1).strip() and not _CJK.search(m.group(1)):
        return m.group(1).strip()
    for zh, en in _LABELS_EN.items():
        if zh in value:
            return en
    return re.sub(r"\s+", " ", _CJK.sub(" ", value)).strip(" -/:·") or value


def with_directive(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return `messages` with the English directive appended to the system prompt.

    Chinese is what the prompts already ask for, so zh returns the list untouched."""
    if current() != "en":
        return messages
    out = list(messages)
    first = out[0] if out else None
    if first and first.get("role") == "system" and isinstance(first.get("content"), str):
        out[0] = {**first, "content": f"{first['content']}\n\n{EN_DIRECTIVE}"}
    else:
        out.insert(0, {"role": "system", "content": EN_DIRECTIVE})
    return out
