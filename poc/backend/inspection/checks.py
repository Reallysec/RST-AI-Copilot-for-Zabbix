# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
from __future__ import annotations
import logging
from typing import Any
from backend import zabbix_client

logger = logging.getLogger("rst.inspection.checks")

_OPS = {"gt": lambda a, b: a > b, "ge": lambda a, b: a >= b,
        "lt": lambda a, b: a < b, "le": lambda a, b: a <= b,
        "eq": lambda a, b: a == b, "ne": lambda a, b: a != b}

# Zabbix problem severity（"0".."5"）→ 本系统词汇
_ZBX_SEV_MAP = {"0": "low", "1": "low", "2": "medium",
                "3": "medium", "4": "high", "5": "critical"}

def map_zbx_severity(raw: Any, fallback: str) -> str:
    """Zabbix 数值 severity 映射到本系统级别；缺失/非法回退 fallback。"""
    return _ZBX_SEV_MAP.get(str(raw), fallback) if raw not in (None, "") else fallback

def compare(value: float, comparator: str, threshold: float) -> bool:
    op = _OPS.get(comparator)
    if op is None:
        raise ValueError(f"bad comparator {comparator}")
    return op(value, threshold)

def _finding(host, metric, value, threshold, severity, detail) -> dict[str, Any]:
    return {"host": host, "metric": metric, "value": value,
            "threshold": threshold, "severity": severity, "detail": detail}

async def run_check(check: dict[str, Any], default_group: str) -> dict[str, Any]:
    try:
        ctype = check["type"]
        group = check.get("host_group") or default_group
        if ctype == "metric_threshold":
            findings = await _metric_threshold(check, group)
        elif ctype == "host_availability":
            findings = await _host_availability(check, group)
        elif ctype == "problem_summary":
            findings = await _problem_summary(check, group)
        else:
            raise ValueError(f"unknown check type {ctype}")
        return {"check_id": check["id"], "type": ctype, "findings": findings, "error": None}
    except Exception as e:  # noqa: BLE001
        ctype = check.get("type")
        check_id = check.get("id")
        logger.warning(f"check {check_id} failed: {e}")
        return {"check_id": check_id, "type": ctype, "findings": [], "error": str(e)}

async def _metric_threshold(check: dict[str, Any], group: str) -> list[dict[str, Any]]:
    group_ids = await zabbix_client.resolve_group_ids(group)
    params: dict[str, Any] = {
        "output": ["itemid", "name", "key_", "lastvalue"],
        "selectHosts": ["host"],
        "search": {"key_": check["item_key"]}, "searchWildcardsEnabled": True}
    if group_ids:
        params["groupids"] = group_ids
    items = await zabbix_client.get_client().call("item.get", params)
    out: list[dict[str, Any]] = []
    for it in items or []:
        raw = it.get("lastvalue")
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        if compare(value, check["comparator"], check["threshold"]):
            host = (it.get("hosts") or [{}])[0].get("host", "?")
            out.append(_finding(host, it.get("key_") or check["item_key"], value,
                                check["threshold"], check["severity"],
                                f"{it.get('name') or check['item_key']} = {value}"))
    return out

async def _host_availability(check: dict[str, Any], group: str) -> list[dict[str, Any]]:
    group_ids = await zabbix_client.resolve_group_ids(group)
    params: dict[str, Any] = {"output": ["host"], "selectInterfaces": ["available"]}
    if group_ids:
        params["groupids"] = group_ids
    hosts = await zabbix_client.get_client().call("host.get", params)
    out: list[dict[str, Any]] = []
    for h in hosts or []:
        ifaces = h.get("interfaces") or []
        # Zabbix available: "1"=available "2"=unavailable "0"=unknown
        if ifaces and all(str(i.get("available")) == "2" for i in ifaces):
            out.append(_finding(h.get("host", "?"), "host.available", None, 0,
                                check["severity"], "主机所有接口不可达"))
    return out

async def _problem_summary(check: dict[str, Any], group: str) -> list[dict[str, Any]]:
    group_ids = await zabbix_client.resolve_group_ids(group)
    # Zabbix 7.0 problem.get 不支持 selectHosts；problem.get 返回 objectid(triggerid)，
    # 再用 trigger.get + selectHosts 解析主机名。
    params: dict[str, Any] = {"output": ["eventid", "name", "severity", "objectid"],
                              "recent": False}
    if group_ids:
        params["groupids"] = group_ids
    client = zabbix_client.get_client()
    problems = await client.call("problem.get", params)
    if not problems:
        return []
    trigger_ids = list({p.get("objectid") for p in problems if p.get("objectid")})
    host_by_trigger: dict[str, str] = {}
    if trigger_ids:
        triggers = await client.call("trigger.get", {
            "output": ["triggerid"], "triggerids": trigger_ids, "selectHosts": ["host"]})
        for t in triggers or []:
            host_by_trigger[t["triggerid"]] = (t.get("hosts") or [{}])[0].get("host", "?")
    out: list[dict[str, Any]] = []
    for p in problems:
        host = host_by_trigger.get(p.get("objectid"), "?")
        severity = map_zbx_severity(p.get("severity"), check["severity"])
        out.append(_finding(host, "problem", None, 0, severity,
                            p.get("name") or "未命名问题"))
    return out
