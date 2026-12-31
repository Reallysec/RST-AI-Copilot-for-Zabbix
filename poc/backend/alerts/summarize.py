# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""One-sentence AI summary of a Zabbix problem, generated at ingest.

Default ON (disable with RST_ALERT_SUMMARY=0). Only problems at or above
RST_ALERT_SUMMARY_MIN_SEVERITY (default "warning"; Zabbix names or 0-5) are
summarised. During a storm the caller summarises once per correlated
incident (``summarize_incident``) instead of once per alert.

Best-effort: any LLM failure returns "" and the alert is stored without a
summary — never blocks ingest. Alerts are field-masked before they reach the LLM.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from ..field_masking import mask_doc
from ..llm_router import get_router
from ..zabbix_client import severity_int

logger = logging.getLogger("rst.alerts.summarize")

# 句子长短由提示词管，这里只是兜底。给得太小时，关不掉推理的模型会把额度全花在
# 思考上，正文返回空或只有半句（1024 时 GLM-5.3、Kimi-K3.1-Pro 实测仍会用满）。
_MAX_TOKENS = 4096
# 不随额度放宽：告警要等摘要出来才入库，而 Zabbix 媒介类型 10 秒就超时。
_TIMEOUT_S = 15.0

_SYSTEM = (
    "你是网络运维值班助手。用一句简体中文（不超过 30 字）概括该 Zabbix 故障："
    "点明故障现象、涉及设备/接口与可能影响，直述结论，不要复述字段名、不加前缀。"
)
_SYSTEM_INCIDENT = (
    "你是网络运维值班助手。下面是同一次故障引发的一批 Zabbix 告警（告警风暴），已按拓扑收敛。"
    "用一句简体中文（不超过 40 字）概括：点明根因设备与故障现象、受影响主机数，直述结论，不加前缀。"
)
# The alert shape's severity names (store.normalize) → Zabbix 0-5.
_NAMES = {"info": 1, "low": 2, "medium": 3, "high": 4, "critical": 5}
_RAW_KEYS = ("event_tags", "tags", "opdata", "event_opdata", "host_ip", "trigger_description")


def enabled() -> bool:
    return (os.environ.get("RST_ALERT_SUMMARY", "1").strip().lower()
            not in ("0", "false", "no", "off"))


def _sev(v: Any) -> int:
    s = str(v if v is not None else "").strip().lower()
    return _NAMES[s] if s in _NAMES else severity_int(s)


def _alert_sev(alert: dict[str, Any]) -> int:
    z = alert.get("zabbix_severity")
    return int(z) if isinstance(z, int) else _sev(alert.get("severity"))


def min_severity_ok(sev: int) -> bool:
    floor = _sev(os.environ.get("RST_ALERT_SUMMARY_MIN_SEVERITY", "") or "warning")
    return sev >= floor


def _payload(alert: dict[str, Any]) -> dict[str, Any]:
    safe = mask_doc(alert)
    raw = safe.get("raw") or {}
    slim = {k: raw[k] for k in _RAW_KEYS if isinstance(raw, dict) and raw.get(k) not in (None, "", [])}
    return {
        "trigger": safe.get("rule_name"),
        "severity": safe.get("severity"),
        "host": safe.get("host"),
        "detail": slim,
    }


async def _one_sentence(system: str, payload: dict[str, Any], limit: int) -> str:
    try:
        resp, _ = await get_router().chat_completion(
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False, default=str)},
            ],
            temperature=0,
            reasoning="none",  # 一句话摘要
            max_tokens=_MAX_TOKENS,
            timeout=_TIMEOUT_S,
        )
        text = (resp.choices[0].message.content or "").strip()
        text = " ".join(text.split()).strip('"“”')
        finish_reason = getattr(resp.choices[0], "finish_reason", None)
        if not text:
            logger.warning("alert_summary_empty: finish_reason=%s", finish_reason)
        elif finish_reason == "length":
            logger.warning("alert_summary_truncated: finish_reason=%s", finish_reason)
        return text[:limit]
    except Exception as e:  # noqa: BLE001 — best-effort, never block ingest
        logger.warning("alert_summarize_failed: %s", e)
        return ""


async def summarize(alert: dict[str, Any]) -> str:
    """Return a one-sentence summary, or "" (disabled / below floor / LLM error)."""
    if not enabled() or not min_severity_ok(_alert_sev(alert)):
        return ""
    return await _one_sentence(_SYSTEM, _payload(alert), 80)


async def summarize_incident(incident: dict[str, Any], members: list[dict[str, Any]]) -> str:
    """One sentence for a whole correlated incident (one LLM call per storm)."""
    if not enabled() or not members or not min_severity_ok(max(_alert_sev(a) for a in members)):
        return ""
    root = incident.get("root") or {}
    root_alert = next((a for a in members if str(a.get("hostid") or "") == str(root.get("hostid") or "")),
                      members[0])
    safe = mask_doc({"symptoms": list(incident.get("symptom_hosts") or [])[:10],
                     "problems": list(root.get("problems") or [])[:5]})
    payload = {
        "root": _payload(root_alert),
        "root_problems": safe.get("problems"),
        "basis": incident.get("basis"),
        "hosts_affected": incident.get("hosts_affected") or len(members),
        "symptom_hosts": safe.get("symptoms"),
        "event_count": incident.get("event_count") or len(members),
    }
    return await _one_sentence(_SYSTEM_INCIDENT, payload, 100)
