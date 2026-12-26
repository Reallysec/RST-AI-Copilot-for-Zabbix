# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Problem investigation: take a Zabbix problem/event document, gather related
context from Zabbix, ask the LLM for a structured root-cause analysis
(timeline, impact chain, affected assets, recommendations).
"""

import logging
import time
from typing import Any

from .zabbix_client import get_client, resolve_group_ids
from .enrich.prompt_context import with_asset_context
from .field_masking import mask_doc
from .llm import _parse_json
from .llm_router import get_router
from .output_lang import t
from . import content_store, correlation
from .prompts import INVESTIGATE_SYSTEM_PROMPT, build_dependency_context, build_investigate_prompt
from .rag import augment_prompt

logger = logging.getLogger("rst.investigate")

_DEP_MAX_EVENTS = 200


async def with_dependency_context(
    prompt: str, alert_src: dict[str, Any], index: str, window_minutes: int
) -> str:
    """Append the trigger-dependency incident this problem belongs to, found the
    same way triage finds storms. Best-effort: no eventid, no incident or any
    failure → prompt unchanged."""
    eventid = str(alert_src.get("eventid") or "")
    if not eventid or not index:
        return prompt
    try:
        from .triage import _fetch_alerts  # local: triage pulls in the LLM triage stack
        alerts = await _fetch_alerts(index, None, window_minutes, _DEP_MAX_EVENTS)
        incidents = await correlation.correlate_events(alerts)
    except Exception as e:  # noqa: BLE001
        logger.warning("investigate_dependency_context_failed: %s", e)
        return prompt
    inc = next((i for i in incidents if i.get("basis") == "dependency"
                and eventid in {str(x) for x in i.get("eventids") or []}), None)
    if not inc:
        return prompt
    member_ids = {str(x) for x in inc.get("eventids") or []}
    problems: dict[str, list[str]] = {}
    this_host = ""
    for a in alerts:
        ev = correlation.event_fields(a)
        if ev["eventid"] == eventid:
            this_host = ev["host"]
        if ev["eventid"] in member_ids and ev["name"] not in problems.setdefault(ev["host"], []):
            problems[ev["host"]].append(ev["name"])
    root_host = inc["root"]["host"]
    summary = mask_doc({
        "root_host": root_host,
        "root_problems": problems.get(root_host, [])[:5],
        "downstream": [{"host": h, "problems": problems.get(h, [])[:5]}
                       for h in inc.get("symptom_hosts") or []][:20],
        "basis": "trigger_dependency",
    })
    return prompt + build_dependency_context(summary, this_host)

_VALID_SEVERITY = {"info", "low", "medium", "high", "critical"}
_VALID_CONFIDENCE = {"low", "medium", "high"}

# Heuristic — find the host this problem belongs to, to pull related events.
_SUBJECT_FIELDS = [
    "_host", "host.name", "hostname", "host",
]


async def investigate_alert(
    alert: dict[str, Any], index: str, window_minutes: int = 30
) -> dict[str, Any]:
    """Investigate an alert: gather context, call LLM, normalize output."""
    alert_src = alert.get("_source") if isinstance(alert, dict) and "_source" in alert else alert
    if not isinstance(alert_src, dict):
        alert_src = {}

    context = await _gather_context(alert_src, index, window_minutes)

    # Apply field masking based on license tier (cloud / private / airgapped).
    # `_gather_context` runs against ES with full data; only the LLM payload is masked.
    masked_alert = mask_doc(alert_src)
    masked_context = [
        {"_id": h.get("_id"), "_source": mask_doc(h.get("_source", {}))}
        for h in context
    ]

    user_prompt = build_investigate_prompt(masked_alert, masked_context, index)
    user_prompt = await with_asset_context(user_prompt, alert_src)
    user_prompt = await with_dependency_context(user_prompt, alert_src, index, window_minutes)
    user_prompt = await augment_prompt(user_prompt, top_k=5)
    # Best-effort: a provider outage/timeout or an empty/unparseable LLM reply
    # must not 500 (temperature=0 → a retry just reproduces it). Degrade to a
    # structurally-valid result flagged `degraded=true` so the UI still renders.
    # Raw model output stays in the server log only, never in the response.
    raw = ""
    try:
        resp, _provider = await get_router().chat_completion(
            messages=[
                {"role": "system", "content": content_store.get("prompt.investigate.system", INVESTIGATE_SYSTEM_PROMPT)},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0,
        )
    except Exception as e:  # noqa: BLE001 — provider down / overloaded (529) / timed out
        logger.warning("investigate LLM call failed (%s)", e)
        return _degraded_result(len(context), "model_unavailable")
    try:
        if not resp.choices:
            raise ValueError("model returned no choices")
        raw = resp.choices[0].message.content or ""
        payload = _parse_json(raw)
        result = _normalize(payload, len(context))
        result["degraded"] = False
    except Exception as e:  # noqa: BLE001
        logger.warning(
            "investigate LLM call/output failed (%s); raw output (first 1500 chars): %s",
            e, raw[:1500],
        )
        result = _degraded_result(len(context))
    return result


_DEGRADED_SUMMARY = {
    "model_unavailable": ("模型服务暂时不可用（可能过载或超时），未能生成调查结论。请稍后重试。",
                          "The model service is unavailable right now (it may be overloaded or timing out), "
                          "so no conclusion was produced. Please retry in a moment."),
    "unparseable": ("模型本次输出无法解析，未能生成调查结论。请重试，或换一条告警再试。",
                    "The model output could not be parsed, so no conclusion was produced. "
                    "Please retry, or try another problem."),
    "timeout": ("调查超过时限，已中止。请重试。",
                "The investigation ran past its time limit and was stopped. Please retry."),
}


def _degraded_result(context_count: int, reason: str = "unparseable") -> dict[str, Any]:
    """Structurally-valid fallback when the model call fails or its output can't be parsed.

    Mirrors `_normalize`'s shape so the frontend renders normally. Carries no
    raw model output, only a user-facing explanation in the UI language;
    `degraded_reason` (model_unavailable / unparseable / timeout) lets the UI say which.
    """
    result = _normalize({}, context_count)
    result["degraded"] = True
    result["degraded_reason"] = reason
    result["summary"] = t(*_DEGRADED_SUMMARY[reason])
    return result


async def build_messages(
    alert: dict[str, Any], index: str, window_minutes: int = 30,
) -> tuple[str, str, int]:
    """(system, user, context_count) for streaming — mirrors investigate_alert."""
    alert_src = alert.get("_source") if isinstance(alert, dict) and "_source" in alert else alert
    if not isinstance(alert_src, dict):
        alert_src = {}
    context = await _gather_context(alert_src, index, window_minutes)
    masked_alert = mask_doc(alert_src)
    masked_context = [
        {"_id": h.get("_id"), "_source": mask_doc(h.get("_source", {}))}
        for h in context
    ]
    user_prompt = build_investigate_prompt(masked_alert, masked_context, index)
    user_prompt = await with_asset_context(user_prompt, alert_src)
    user_prompt = await with_dependency_context(user_prompt, alert_src, index, window_minutes)
    user_prompt = await augment_prompt(user_prompt, top_k=5)
    return content_store.get("prompt.investigate.system", INVESTIGATE_SYSTEM_PROMPT), user_prompt, len(context)


def normalize(payload: dict[str, Any], context_count: int) -> dict[str, Any]:
    """Public alias for the streaming path."""
    return _normalize(payload, context_count)


async def _gather_context(
    alert_src: dict[str, Any], index: str, window_minutes: int, top_n: int = 12
) -> list[dict[str, Any]]:
    """Pull related Zabbix events for the same host + time window. Best-effort."""
    # Resolve the host name: prefer the problem's own hosts[] array.
    host_name = None
    hosts = alert_src.get("hosts")
    if isinstance(hosts, list) and hosts and isinstance(hosts[0], dict):
        host_name = hosts[0].get("name")
    if not host_name:
        for field in _SUBJECT_FIELDS:
            v = _get_nested(alert_src, field)
            if v is not None and str(v).strip():
                host_name = str(v)
                break
    if not host_name:
        return []

    cli = get_client()
    try:
        # Only within the investigated group: a name from the (caller-supplied)
        # alert must not pull events for a host outside it / the whitelist.
        hrows = await cli.call("host.get", {"output": ["hostid"], "filter": {"name": [host_name]},
                                            "groupids": await resolve_group_ids(index)})
        if not hrows:
            return []
        host_ids = [h["hostid"] for h in hrows]
        events = await cli.call("event.get", {
            "output": ["eventid", "name", "severity", "clock", "value"],
            "source": 0,
            "object": 0,
            "hostids": host_ids,
            "selectTags": "extend",
            "sortfield": ["clock", "eventid"],
            "sortorder": "DESC",
            "limit": top_n,
            "time_from": int(time.time() - window_minutes * 60),
        })
        return [{"_id": e.get("eventid"), "_source": e} for e in (events or [])]
    except Exception as e:
        logger.debug(f"zabbix context query failed: {e}")
        return []


def _get_nested(obj: dict[str, Any], path: str) -> Any:
    cur: Any = obj
    for p in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(p)
    return cur


def _normalize(payload: dict[str, Any], context_count: int) -> dict[str, Any]:
    out: dict[str, Any] = {
        "summary": _clip(payload.get("summary"), 600),
        "alert_type": _clip(payload.get("alert_type") or "unknown", 80),
        "severity": "info",
        "is_likely_false_positive": bool(payload.get("is_likely_false_positive", False)),
        "false_positive_reason": _clip(payload.get("false_positive_reason") or "", 400),
        "timeline": [],
        "attack_chain": [],
        "affected_assets": [],
        "recommended_actions": [],
        "evidence": [],
        "confidence": "medium",
        "context_count": context_count,
    }

    sev = payload.get("severity")
    if isinstance(sev, str) and sev in _VALID_SEVERITY:
        out["severity"] = sev
    conf = payload.get("confidence")
    if isinstance(conf, str) and conf in _VALID_CONFIDENCE:
        out["confidence"] = conf

    tl = payload.get("timeline")
    if isinstance(tl, list):
        for item in tl[:8]:
            if isinstance(item, dict):
                out["timeline"].append({
                    "time": _clip(item.get("time", ""), 80),
                    "event": _clip(item.get("event", ""), 300),
                })

    ac = payload.get("attack_chain")
    if isinstance(ac, list):
        for item in ac[:8]:
            if isinstance(item, dict):
                out["attack_chain"].append({
                    "phase": _clip(item.get("phase", ""), 80),
                    "evidence": _clip(item.get("evidence", ""), 400),
                })

    aa = payload.get("affected_assets")
    if isinstance(aa, list):
        for item in aa[:10]:
            if isinstance(item, dict):
                out["affected_assets"].append({
                    "type": _clip(item.get("type", ""), 20),
                    "id": _clip(item.get("id", ""), 200),
                })

    ev = payload.get("evidence")
    if isinstance(ev, list):
        for item in ev[:10]:
            if isinstance(item, dict):
                out["evidence"].append({
                    "source": _clip(item.get("source", ""), 80),
                    "finding": _clip(item.get("finding", ""), 400),
                })

    ra = payload.get("recommended_actions")
    if isinstance(ra, list):
        out["recommended_actions"] = [
            _clip(str(x), 300) for x in ra[:6] if x is not None and str(x).strip()
        ]

    return out


def _clip(s: Any, max_len: int) -> str:
    s = "" if s is None else str(s)
    if len(s) <= max_len:
        return s
    return s[: max_len - 1] + "…"
