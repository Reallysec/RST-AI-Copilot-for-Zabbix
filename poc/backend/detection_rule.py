# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Trigger Copilot: take a natural-language description of an alerting intent
and produce a Zabbix trigger definition (7.0), including the trigger
expression.

Supports expression forms: threshold, aggregate (count/sum over a window),
nodata. ML / forecasting needs that can't be expressed with trigger functions
are intentionally out of scope — refusal is expected.

Output is shaped so the operator can create the trigger in Zabbix after
review. We never enable it (status forced to disabled / "1") and strip any
ids the LLM might emit.
"""

import logging
from typing import Any

from .field_masking import mask_doc
from .llm import _parse_json
from .llm_router import get_router
from .prompts import DETECTION_RULE_SYSTEM_PROMPT, build_detection_rule_prompt
from .rag import augment_prompt

logger = logging.getLogger("rst.detection_rule")

# Zabbix trigger severities (priority 0..5).
_VALID_SEVERITY = {
    "not_classified", "information", "warning", "average", "high", "disaster",
}
_SEVERITY_PRIORITY = {
    "not_classified": 0, "information": 1, "warning": 2,
    "average": 3, "high": 4, "disaster": 5,
}
_VALID_CONFIDENCE = {"low", "medium", "high"}
_VALID_RULE_TYPES = {"threshold", "aggregate", "nodata"}

_FORBIDDEN_RULE_KEYS = {"triggerid", "templateid", "status", "id"}

_DEFAULT_TAGS = ["rst-copilot-generated"]


async def generate_detection_rule(
    question: str,
    index: str,
    mapping: dict[str, Any],
    rule_type_hint: str | None = None,
) -> dict[str, Any]:
    masked_mapping = mask_doc(mapping) if isinstance(mapping, dict) else mapping
    system_prompt = DETECTION_RULE_SYSTEM_PROMPT
    user_prompt = build_detection_rule_prompt(question, index, masked_mapping, rule_type_hint)
    user_prompt = await augment_prompt(user_prompt, top_k=3)
    resp, _provider = await get_router().chat_completion(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0,
    )
    raw = resp.choices[0].message.content or ""
    payload = _parse_json(raw)
    return _normalize(payload, index)


async def build_messages(
    question: str, index: str, mapping: dict[str, Any], rule_type_hint: str | None = None,
) -> tuple[str, str]:
    """(system, user) prompt for streaming — mirrors generate_detection_rule's setup."""
    masked_mapping = mask_doc(mapping) if isinstance(mapping, dict) else mapping
    system_prompt = DETECTION_RULE_SYSTEM_PROMPT
    user_prompt = build_detection_rule_prompt(question, index, masked_mapping, rule_type_hint)
    user_prompt = await augment_prompt(user_prompt, top_k=3)
    return system_prompt, user_prompt


def normalize(payload: dict[str, Any], index: str) -> dict[str, Any]:
    """Public alias for the streaming path."""
    return _normalize(payload, index)


def _normalize(payload: dict[str, Any], index: str) -> dict[str, Any]:
    rule_in = payload.get("rule")

    confidence = payload.get("confidence", "medium")
    if not isinstance(confidence, str) or confidence not in _VALID_CONFIDENCE:
        confidence = "medium"

    confidence_reason = payload.get("confidence_reason")
    if confidence_reason is not None and not isinstance(confidence_reason, str):
        confidence_reason = None

    explanation = payload.get("explanation", "")
    if not isinstance(explanation, str):
        explanation = ""
    explanation = _clip(explanation, 1000)

    rule_type = payload.get("rule_type")
    if rule_type not in _VALID_RULE_TYPES:
        rule_type = None

    if rule_in is None:
        return {
            "rule": None,
            "explanation": explanation,
            "confidence": confidence,
            "confidence_reason": confidence_reason,
            "rule_type": None,
        }

    if not isinstance(rule_in, dict):
        raise ValueError("LLM output 'rule' must be dict or null")

    rule = _sanitize_rule(rule_in, index)
    _validate_required(rule)

    return {
        "rule": rule,
        "explanation": explanation,
        "confidence": confidence,
        "confidence_reason": confidence_reason,
        "rule_type": rule_type or rule.get("rule_type"),
    }


def _sanitize_rule(rule: dict[str, Any], index: str) -> dict[str, Any]:
    out: dict[str, Any] = {k: v for k, v in rule.items() if k not in _FORBIDDEN_RULE_KEYS}

    name = out.get("name")
    if isinstance(name, str):
        out["name"] = _clip(name, 255)

    comments = out.get("comments")
    if isinstance(comments, str):
        out["comments"] = _clip(comments, 2048)

    severity = out.get("severity")
    if not isinstance(severity, str) or severity not in _VALID_SEVERITY:
        raise ValueError(f"invalid severity={severity!r}; expected one of {_VALID_SEVERITY}")

    # priority must agree with severity; derive if missing/invalid.
    priority = out.get("priority")
    if not isinstance(priority, int) or isinstance(priority, bool) or not (0 <= priority <= 5):
        out["priority"] = _SEVERITY_PRIORITY[severity]

    # recovery mode + expression
    rmode = out.get("recovery_mode")
    if rmode not in ("expression", "none"):
        out["recovery_mode"] = "expression" if out.get("recovery_expression") else "none"
    if out.get("recovery_mode") == "none":
        out.pop("recovery_expression", None)

    mc = out.get("manual_close")
    if mc not in ("0", "1", 0, 1):
        out["manual_close"] = "0"
    else:
        out["manual_close"] = str(mc)

    # Never enable a generated trigger — operator reviews first.
    out["status"] = "1"  # 1 = disabled in Zabbix

    tags = out.get("tags")
    if not isinstance(tags, list):
        tags = []
    tags = [str(t) for t in tags if isinstance(t, str) and t.strip()]
    for default_tag in _DEFAULT_TAGS:
        if default_tag not in tags:
            tags.append(default_tag)
    out["tags"] = tags

    return out


def _validate_required(rule: dict[str, Any]) -> None:
    for required in ("name", "expression", "severity"):
        v = rule.get(required)
        if v is None or (isinstance(v, str) and not v.strip()):
            raise ValueError(f"trigger missing required field: {required!r}")


def _clip(s: Any, max_len: int) -> str:
    s = "" if s is None else str(s)
    if len(s) <= max_len:
        return s
    return s[: max_len - 1] + "…"
