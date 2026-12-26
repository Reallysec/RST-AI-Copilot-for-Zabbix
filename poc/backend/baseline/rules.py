# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Monitoring-health rule pack: is each device monitored the way it should be?

This replaces the Elastic osquery compliance pack. A rule names one built-in
`check` plus its `params`; checks are pure functions over a host snapshot
(see engine.fetch_snapshot), so a run is deterministic and testable without
Zabbix. Custom rules can only pick a built-in check and tune its params —
there is no rule language to inject into.

Check return: (verdict, actual) or None when the rule doesn't apply.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any, Callable

from . import eol

PASS, FAIL, ERROR, MANUAL = eol.PASS, eol.FAIL, eol.ERROR, eol.MANUAL
SEVERITIES = ("info", "low", "medium", "high", "critical")
APPLIES_TO = ("all", "network", "server")

_RULE_ID_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")

Ctx = dict[str, Any]          # one host snapshot
Env = dict[str, Any]          # run-wide: {"now": epoch, "today": date}


def _keys(items: list[dict], prefix: str) -> list[dict]:
    return [i for i in items if str(i.get("key_", "")).startswith(prefix)]


def _item_present(h: Ctx, p: dict, env: Env):
    found = _keys(h["items"], p["key_prefix"])
    if found:
        return PASS, f"已配置 {len(found)} 个 {p['key_prefix']}* 监控项"
    return FAIL, f"没有 {p['key_prefix']}* 监控项"


def _lld_present(h: Ctx, p: dict, env: Env):
    found = _keys(h["lld"], p["key_prefix"])
    if not found:
        return FAIL, f"没有 {p['key_prefix']}* 自动发现规则"
    broken = [r for r in found if str(r.get("state")) == "1"]
    if broken:
        return FAIL, f"{p['key_prefix']}* 发现规则处于不支持状态：{broken[0].get('error') or ''}"[:300]
    return PASS, f"{len(found)} 条 {p['key_prefix']}* 发现规则正常"


def _template_linked(h: Ctx, p: dict, env: Env):
    names = [t.get("name", "") for t in h["templates"]]
    if not names:
        return FAIL, "未链接任何模板"
    pattern = (p.get("patterns") or {}).get(h["device_class"])
    if not pattern:
        return PASS, f"已链接 {len(names)} 个模板"
    if any(re.search(pattern, n) for n in names):
        return PASS, "已链接模板：" + "、".join(names[:5])
    return FAIL, f"已链接的模板（{'、'.join(names[:5])}）都不是 {h['device_class']} 类设备模板"


def _unsupported_items(h: Ctx, p: dict, env: Env):
    cutoff = env["now"] - float(p["days"]) * 86400
    bad = [i for i in h["items"] if str(i.get("state")) == "1" and float(i.get("lastclock") or 0) < cutoff]
    if not bad:
        return PASS, f"无超过 {p['days']} 天的不支持监控项"
    sample = "、".join(str(i.get("key_")) for i in bad[:5])
    return FAIL, f"{len(bad)} 个监控项不支持超过 {p['days']} 天：{sample}"


def _no_data(h: Ctx, p: dict, env: Env):
    if not h["items"]:
        return FAIL, "主机没有启用的监控项"
    newest = max(float(i.get("lastclock") or 0) for i in h["items"])
    if not newest:
        return FAIL, "从未收到任何数据"
    age_h = (env["now"] - newest) / 3600
    if age_h > float(p["hours"]):
        return FAIL, f"最近一次收到数据在 {age_h:.1f} 小时前"
    return PASS, f"最近一次收到数据在 {age_h * 60:.0f} 分钟前"


def _disabled_triggers(h: Ctx, p: dict, env: Env):
    off = [t for t in h["triggers"] if str(t.get("status")) == "1"]
    if len(off) > int(p.get("max", 0)):
        return FAIL, f"{len(off)} 个触发器被禁用：" + "、".join(str(t.get("description", "")) for t in off[:5])
    return PASS, f"禁用触发器 {len(off)} 个"


def _trigger_dependency(h: Ctx, p: dict, env: Env):
    if not h["triggers"]:
        return FAIL, "主机没有触发器"
    if any(t.get("dependencies") for t in h["triggers"]):
        return PASS, "已配置触发器依赖"
    return FAIL, "所有触发器都没有依赖：上游链路中断时，下游每台设备都会各自告警"


def _duplicate_host(h: Ctx, p: dict, env: Env):
    if h["duplicates"]:
        return FAIL, "与以下主机使用相同的接口地址：" + "、".join(h["duplicates"][:5])
    return PASS, "未发现重复主机"


def _inventory_fields(h: Ctx, p: dict, env: Env):
    if str(h.get("inventory_mode")) == "-1":
        return FAIL, "主机资产清单（inventory）已禁用"
    missing = [f for f in p["fields"] if not str(h["inventory"].get(f) or "").strip()]
    if missing:
        return FAIL, "缺少资产字段：" + "、".join(missing)
    return PASS, "资产字段齐全"


def _eol_check(h: Ctx, p: dict, env: Env):
    verdict, actual, _ = eol.judge(h["inventory"], h.get("sysdescr") or "", env["today"])
    return verdict, actual


_STR, _NUM, _DICT, _LIST = (str,), (int, float), (dict,), (list,)

# name → (function, {param: allowed types})
CHECKS: dict[str, tuple[Callable[[Ctx, dict, Env], Any], dict[str, tuple]]] = {
    "item_present": (_item_present, {"key_prefix": _STR}),
    "lld_present": (_lld_present, {"key_prefix": _STR}),
    "template_linked": (_template_linked, {"patterns": _DICT}),
    "unsupported_items": (_unsupported_items, {"days": _NUM}),
    "no_data": (_no_data, {"hours": _NUM}),
    "disabled_triggers": (_disabled_triggers, {"max": _NUM}),
    "trigger_dependency": (_trigger_dependency, {}),
    "duplicate_host": (_duplicate_host, {}),
    "inventory_fields": (_inventory_fields, {"fields": _LIST}),
    "eol": (_eol_check, {}),
}

_NETWORK_TEMPLATE_RE = r"(?i)snmp|network|switch|router|firewall|cisco|huawei|h3c|juniper|arista|ruijie|mikrotik|aruba|fortinet|palo"
_SERVER_TEMPLATE_RE = r"(?i)agent|linux|windows|os |icmp|vmware|server"

BUNDLED_RULES: list[dict[str, Any]] = [
    {"rule_id": "BL-MON-001", "title": "主机配置了 ICMP ping", "title_en": "ICMP ping is configured", "category": "coverage", "severity": "high",
     "check": "item_present", "params": {"key_prefix": "icmpping"}, "applies_to": "all",
     "remediation": "链接模板「ICMP Ping」，网络设备断连时才有最基本的可达性告警。"},
    {"rule_id": "BL-MON-002", "title": "网络接口已自动发现 (net.if LLD)", "title_en": "Network interfaces are discovered (net.if LLD)", "category": "coverage", "severity": "high",
     "check": "lld_present", "params": {"key_prefix": "net.if"}, "applies_to": "network",
     "remediation": "链接带接口发现的 SNMP 模板（如「Network Generic Device by SNMP」或厂商模板），"
                    "确认 SNMP 接口与 community/v3 凭据正确。"},
    {"rule_id": "BL-MON-003", "title": "按设备类型链接了模板", "title_en": "Templates linked for the device type", "category": "coverage", "severity": "medium",
     "check": "template_linked",
     "params": {"patterns": {"network": _NETWORK_TEMPLATE_RE, "server": _SERVER_TEMPLATE_RE}},
     "applies_to": "all",
     "remediation": "网络设备链接 SNMP / 厂商模板，服务器链接 agent 模板。"},
    {"rule_id": "BL-MON-004", "title": "无长期不支持的监控项", "title_en": "No long-unsupported items", "category": "hygiene", "severity": "medium",
     "check": "unsupported_items", "params": {"days": 3}, "applies_to": "all",
     "remediation": "在「数据采集 → 监控项」按状态筛选查看错误原因；OID 不存在或设备不支持的监控项应在模板中禁用。"},
    {"rule_id": "BL-MON-005", "title": "近期有数据上报", "title_en": "Data received recently", "category": "coverage", "severity": "high",
     "check": "no_data", "params": {"hours": 6}, "applies_to": "all",
     "remediation": "检查设备可达性、SNMP/agent 接口可用状态，以及负责该主机的 proxy 是否在线。"},
    {"rule_id": "BL-MON-006", "title": "无禁用的触发器", "title_en": "No disabled triggers", "category": "hygiene", "severity": "low",
     "check": "disabled_triggers", "params": {"max": 0}, "applies_to": "all",
     "remediation": "确认禁用是有意为之；临时屏蔽请改用维护期，而不是禁用触发器。"},
    {"rule_id": "BL-MON-007", "title": "配置了触发器依赖", "title_en": "Trigger dependencies configured", "category": "noise", "severity": "low",
     "check": "trigger_dependency", "params": {}, "applies_to": "network",
     "remediation": "为接入/汇聚设备的可达性触发器配置对上游设备的依赖，避免一次上联中断引发告警风暴。"
                    "核心设备没有上游，可禁用本规则或接受此项。"},
    {"rule_id": "BL-MON-008", "title": "无重复主机", "title_en": "No duplicate hosts", "category": "hygiene", "severity": "medium",
     "check": "duplicate_host", "params": {}, "applies_to": "all",
     "remediation": "同一设备被建了两次会重复采集、重复告警；合并为一个主机后删除另一个。"},
    {"rule_id": "BL-MON-009", "title": "资产字段完整", "title_en": "Inventory fields complete", "category": "inventory", "severity": "low",
     "check": "inventory_fields", "params": {"fields": ["vendor", "model", "serialno_a", "location"]},
     "applies_to": "network",
     "remediation": "把主机资产清单设为「自动」并在模板里把 sysDescr/序列号等映射到资产字段，或在主机上手工填写。"},
    {"rule_id": "BL-EOL-001", "title": "设备未超出厂商支持期 (EOL)", "title_en": "Device within vendor support (EOL)", "category": "lifecycle", "severity": "high",
     "check": "eol", "params": {}, "applies_to": "network",
     "remediation": "规划硬件替换或升级到厂商仍支持的软件版本；EOL 目录条目标记为待核实时，请先到厂商公告页确认日期。"},
]


# Bundled rules are seeded into the store once, so rows written before `title_en`
# existed (and every stored result row) only carry the Chinese title. Look the
# English one up by rule_id, and only while the title is still the shipped one:
# an admin who renamed a rule wrote that title themselves.
_BUNDLED_TITLES = {r["rule_id"]: (r["title"], r["title_en"]) for r in BUNDLED_RULES}


def with_title_en(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach `title_en` to bundled-rule rows whose title is unchanged (in place).
    Custom or renamed rules get none; the UI falls back to `title`."""
    for r in rows:
        shipped = _BUNDLED_TITLES.get(r.get("rule_id"))
        if shipped and r.get("title") == shipped[0]:
            r["title_en"] = shipped[1]
        else:
            r.pop("title_en", None)
    return rows


def evaluate(rule: dict[str, Any], host: Ctx, env: Env) -> tuple[str, str] | None:
    """Run one rule on one host. None = not applicable to this device class."""
    applies = rule.get("applies_to") or "all"
    if applies != "all" and applies != host["device_class"]:
        return None
    fn, _ = CHECKS[rule["check"]]
    return fn(host, rule.get("params") or {}, env)


def validate_rule(payload: Any) -> dict[str, Any]:
    """Strict shape check for POST /api/baseline/rules. Raises ValueError."""
    if not isinstance(payload, dict):
        raise ValueError("规则必须是 JSON 对象")
    rule_id = str(payload.get("rule_id") or "")
    if not _RULE_ID_RE.match(rule_id):
        raise ValueError("rule_id 只能包含字母、数字、. _ -，长度 1-64")
    title = str(payload.get("title") or "").strip()
    if not title or len(title) > 200:
        raise ValueError("title 必填且不超过 200 字")
    check = payload.get("check")
    if check not in CHECKS:
        raise ValueError(f"check 必须是以下之一：{', '.join(CHECKS)}")
    severity = payload.get("severity") or "medium"
    if severity not in SEVERITIES:
        raise ValueError(f"severity 必须是以下之一：{', '.join(SEVERITIES)}")
    applies = payload.get("applies_to") or "all"
    if applies not in APPLIES_TO:
        raise ValueError(f"applies_to 必须是以下之一：{', '.join(APPLIES_TO)}")
    params = payload.get("params") or {}
    if not isinstance(params, dict):
        raise ValueError("params 必须是对象")
    spec = CHECKS[check][1]
    for k, v in params.items():
        if k not in spec:
            raise ValueError(f"check {check} 不接受参数 {k}")
        if isinstance(v, bool) or not isinstance(v, spec[k]):
            raise ValueError(f"参数 {k} 类型不对")
        if spec[k] is _NUM and v < 0:
            raise ValueError(f"参数 {k} 不能为负数")
    missing = [k for k in spec if k not in params and k != "max"]
    if missing:
        raise ValueError(f"check {check} 缺少参数：{', '.join(missing)}")
    for pattern in (params.get("patterns") or {}).values():
        try:
            re.compile(str(pattern))
        except re.error as e:
            raise ValueError(f"patterns 中的正则无效：{e}") from e
    if "fields" in params and not all(isinstance(f, str) for f in params["fields"]):
        raise ValueError("fields 必须是字符串列表")
    return {
        "rule_id": rule_id, "title": title, "check": check, "params": params,
        "severity": severity, "applies_to": applies,
        "category": str(payload.get("category") or "custom")[:40],
        "remediation": str(payload.get("remediation") or "")[:1000],
        "enabled": bool(payload.get("enabled", True)),
    }


def today_from(now: float) -> date:
    return datetime.fromtimestamp(now, timezone.utc).date()
