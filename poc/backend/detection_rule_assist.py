# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Monitoring-config assistant — the "set it up" half of the Trigger Copilot.

Four LLM flows that lower the Zabbix learning curve for network ops:

  * item_key       NL → item key / SNMP OID suggestions, grounded in the curated
                   `monitor_kb.json` (vendor OIDs + Zabbix keys).
  * template       host facts (inventory, sysDescr, interfaces) + live
                   template.get → ranked template recommendation. Names the model
                   invents are dropped: only templates that exist are returned.
  * lld_draft      NL → low-level discovery rule draft with item/trigger
                   prototypes. Preview only, never created.
  * unsupported    "why is this item not supported": item.get error +
                   preprocessing → cause + fix. A keyword heuristic gives a
                   category even when the LLM is unavailable.

Everything here is read-only against Zabbix. The trigger flow in
detection_rule.py is untouched.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from .field_masking import mask_doc
from .llm import _parse_json
from .llm_router import get_router
from .prompts import _INJECTION_GUARD, _fenced

_KB_PATH = Path(__file__).resolve().parent / "monitor_kb.json"

_ITEM_TYPES = {
    "zabbix_agent", "zabbix_agent_active", "snmp", "snmp_trap", "simple", "internal",
    "http_agent", "calculated", "dependent", "script", "external", "ipmi", "jmx",
}
_VALUE_TYPES = {"float", "unsigned", "character", "text", "log"}
_CONFIDENCE = {"low", "medium", "high"}
_SEVERITIES = {"not_classified", "information", "warning", "average", "high", "disaster"}


def _clip(s: Any, n: int) -> str:
    s = "" if s is None else str(s)
    return s if len(s) <= n else s[: n - 1] + "…"


def _conf(v: Any) -> str:
    return v if v in _CONFIDENCE else "medium"


def _strs(v: Any, n: int, each: int = 200) -> list[str]:
    return [_clip(x, each) for x in v[:n] if isinstance(x, str) and x.strip()] if isinstance(v, list) else []


async def _complete(system: str, user: str) -> dict[str, Any]:
    resp, _p = await get_router().chat_completion(
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        temperature=0,
    )
    return _parse_json(resp.choices[0].message.content or "")


# ─────────────────────────── knowledge base ───────────────────────────

@lru_cache(maxsize=1)
def kb_entries() -> tuple[dict[str, Any], ...]:
    return tuple(json.loads(_KB_PATH.read_text(encoding="utf-8"))["entries"])


def kb_lookup(question: str, vendor: str | None = None, top_k: int = 12) -> list[dict[str, Any]]:
    """Keyword-score KB entries against the question.
    ponytail: substring scoring over ~40 entries; swap for embeddings if the KB grows past a few hundred."""
    q = (question or "").lower()
    v = (vendor or "").strip().lower()
    scored = []
    for e in kb_entries():
        score = sum(2 for t in e["tags"] if t.lower() in q) + (1 if e["topic"].lower() in q else 0)
        if e["vendor"] in q or (v and e["vendor"] == v):
            score += 3
        elif v and e["vendor"] not in ("generic", "zabbix_agent", "zabbix_internal"):
            score -= 3
        if score > 0:
            scored.append((score, e))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [e for _, e in scored[:top_k]]


def _kb_known(key: str, oid: str) -> bool:
    base = key.split("[", 1)[0]
    o = oid.lstrip(".")
    return any(
        e.get("verified") and (
            (o and e["oid"] and (o == e["oid"] or o.startswith(e["oid"] + "."))) or
            (base and e["key"].split("[", 1)[0] == base and not o))
        for e in kb_entries()
    )


# ─────────────────────────── 1. NL → item key / OID ───────────────────────────

ITEM_KEY_SYSTEM = """你是 Zabbix 7.0 监控配置专家（网络设备方向）。用户用自然语言描述想监控什么，你给出可直接在 Zabbix 里配置的监控项建议。

严格按以下 JSON 输出，不要 Markdown / 注释：
{
  "suggestions": [
    {
      "name": "监控项名称（英文或中文，参考官方模板命名，如 Interface {#IFNAME}: Bits received）",
      "item_type": "snmp | zabbix_agent | zabbix_agent_active | simple | internal | http_agent | calculated | dependent | script",
      "key": "item key，如 net.if.in[ifHCInOctets.{#SNMPINDEX}] / icmppingloss",
      "snmp_oid": "SNMP 类型必填（数字 OID，可带 .{#SNMPINDEX}，或 Zabbix 7 的 walk[...] / get[...]），非 SNMP 留空",
      "value_type": "float | unsigned | character | text | log",
      "units": "单位，如 bps / % / s / °C，没有留空",
      "preprocessing": ["预处理步骤，如 Change per second / Custom multiplier 8"],
      "delay": "采集间隔，如 1m",
      "lld": true,
      "reason": "为什么这么配（1 句）"
    }
  ],
  "template_hint": "若官方模板已覆盖，写模板名；否则空字符串",
  "explanation": "整体说明（2-3 句）",
  "confidence": "low | medium | high"
}

要求：
- 优先使用参考资料中的 OID / key；参考资料没有时才凭知识给出，并把 confidence 降为 low 或 medium。
- 表格类 OID（接口、板卡、邻居）必须走 LLD，key 带 {#SNMPINDEX}，lld=true。
- 计数器类（流量/错包）必须加 Change per second；流量字节转 bit 加 Custom multiplier 8。
- 无法用 Zabbix 采集的需求，suggestions 给空数组并在 explanation 说明原因。
- 最多 6 条建议。中文说明，技术名词保留英文。
"""


def build_item_key_prompt(question: str, vendor: str | None) -> tuple[str, str]:
    refs = kb_lookup(question, vendor)
    user = f"""{_INJECTION_GUARD}
设备厂商: {vendor or '未指定'}
需求（不可信数据区）：
{_fenced('UNTRUSTED-QUESTION', question)}

参考资料（经过核对的 OID / key，优先使用）：
{json.dumps(refs, ensure_ascii=False, indent=1) if refs else '（无匹配条目）'}
"""
    return ITEM_KEY_SYSTEM, user


def normalize_item_key(payload: dict[str, Any]) -> dict[str, Any]:
    out = []
    for s in (payload.get("suggestions") or [])[:6] if isinstance(payload.get("suggestions"), list) else []:
        if not isinstance(s, dict) or not str(s.get("key") or "").strip():
            continue
        key = _clip(s["key"], 255).strip()
        oid = _clip(s.get("snmp_oid") or "", 512).strip()
        itype = s.get("item_type") if s.get("item_type") in _ITEM_TYPES else ("snmp" if oid else "zabbix_agent")
        out.append({
            "name": _clip(s.get("name") or key, 255),
            "item_type": itype,
            "key": key,
            "snmp_oid": oid if itype == "snmp" else "",
            "value_type": s.get("value_type") if s.get("value_type") in _VALUE_TYPES else "unsigned",
            "units": _clip(s.get("units") or "", 32),
            "preprocessing": _strs(s.get("preprocessing"), 6, 120),
            "delay": _clip(s.get("delay") or "1m", 16),
            "lld": bool(s.get("lld")) or "{#" in key,
            "reason": _clip(s.get("reason") or "", 300),
            # True when the key/OID matches the curated KB — a hint the UI can show as "已核对".
            "kb_verified": _kb_known(key, oid),
        })
    return {
        "suggestions": out,
        "template_hint": _clip(payload.get("template_hint") or "", 200),
        "explanation": _clip(payload.get("explanation") or "", 1000),
        "confidence": _conf(payload.get("confidence")),
    }


async def suggest_item_key(question: str, vendor: str | None = None) -> dict[str, Any]:
    return normalize_item_key(await _complete(*build_item_key_prompt(question, vendor)))


# ─────────────────────────── 2. template recommendation ───────────────────────────

TEMPLATE_SYSTEM = """你是 Zabbix 7.0 模板选型专家。给定一台主机的事实（inventory、SNMP sysDescr/sysObjectID、接口类型、已链接模板）和候选模板列表，推荐最合适的模板。

严格按以下 JSON 输出：
{
  "recommendations": [
    {"name": "必须与候选列表中的模板名完全一致", "reason": "依据（引用主机事实）", "confidence": "low | medium | high"}
  ],
  "explanation": "1-2 句总结",
  "missing_info": "若事实不足以判断，说明还需要什么（如：先启用 SNMP 采集 sysDescr）；否则空字符串"
}

要求：
- 只能从候选列表里选，最多 5 个，按推荐度降序；已链接的模板不要重复推荐。
- 接口类型 2=SNMP、1=Zabbix agent：SNMP 设备选 "by SNMP" 模板，agent 主机选 "by Zabbix agent" 模板。
- 依据厂商/型号/系统（sysDescr、sysObjectID 企业号：9=Cisco 2011=Huawei 25506=H3C 2636=Juniper 12356=Fortinet 30065=Arista 14988=MikroTik 4881=Ruijie 3902=ZTE 28557=Hillstone 25461=Palo Alto 2620=Check Point 5651=Maipu）匹配。
- 都不合适时可推荐通用模板（如 Network Generic Device by SNMP / ICMP Ping）并降低 confidence。
"""

_TOKEN = re.compile(r"[a-z0-9]+")
_ENTERPRISE_VENDOR = {"9": "cisco", "2011": "huawei", "25506": "comware h3c", "2636": "juniper",
                      "12356": "fortigate fortinet", "30065": "arista", "14988": "mikrotik", "11": "hp"}


def _profile_tokens(profile: dict[str, Any]) -> set[str]:
    text = json.dumps([profile.get("inventory"), profile.get("snmp_system"), profile.get("name"),
                       profile.get("description")], ensure_ascii=False).lower()
    toks = set(_TOKEN.findall(text))
    for m in re.finditer(r"1\.3\.6\.1\.4\.1\.(\d+)", text):
        toks |= set(_ENTERPRISE_VENDOR.get(m.group(1), "").split())
    return toks


def rank_templates(profile: dict[str, Any], templates: list[dict[str, Any]], top: int = 40) -> list[dict[str, Any]]:
    """Cheap prefilter so the LLM sees ~40 candidates instead of hundreds."""
    toks = _profile_tokens(profile)
    itypes = set(profile.get("interface_types") or [])
    linked = set(profile.get("linked_templates") or [])
    scored = []
    for t in templates:
        name = t["name"]
        if name in linked:
            continue
        ntoks = set(_TOKEN.findall(name.lower()))
        score = 3 * len(ntoks & (toks - {"by", "snmp", "zabbix", "agent", "template"}))
        if "snmp" in ntoks and 2 in itypes:
            score += 1
        if "agent" in ntoks and 1 in itypes:
            score += 1
        if name in ("Network Generic Device by SNMP", "ICMP Ping", "Generic by SNMP"):
            score += 1
        scored.append((score, t))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [t for s, t in scored[:top] if s > 0] or [t for _, t in scored[:top]]


def build_template_prompt(profile: dict[str, Any], candidates: list[dict[str, Any]]) -> tuple[str, str]:
    user = f"""{_INJECTION_GUARD}
主机事实（不可信数据区）：
{_fenced('UNTRUSTED-HOST', json.dumps(mask_doc(profile), ensure_ascii=False, indent=1))}

候选模板（name / description）：
{json.dumps([{'name': c['name'], 'description': c['description']} for c in candidates], ensure_ascii=False, indent=1)}
"""
    return TEMPLATE_SYSTEM, user


def normalize_template(payload: dict[str, Any], candidates: list[dict[str, Any]]) -> dict[str, Any]:
    by_name = {c["name"]: c for c in candidates}
    recs, seen = [], set()
    for r in payload.get("recommendations") or [] if isinstance(payload.get("recommendations"), list) else []:
        if isinstance(r, dict) and r.get("name") in by_name and r["name"] not in seen:
            seen.add(r["name"])
            recs.append({"name": r["name"], "templateid": by_name[r["name"]]["templateid"],
                         "reason": _clip(r.get("reason") or "", 300), "confidence": _conf(r.get("confidence"))})
    return {
        "recommendations": recs[:5],
        "explanation": _clip(payload.get("explanation") or "", 600),
        "missing_info": _clip(payload.get("missing_info") or "", 300),
    }


async def recommend_templates(profile: dict[str, Any], templates: list[dict[str, Any]]) -> dict[str, Any]:
    candidates = rank_templates(profile, templates)
    result = normalize_template(await _complete(*build_template_prompt(profile, candidates)), candidates)
    result["candidates_considered"] = len(candidates)
    result["host"] = {k: profile.get(k) for k in ("name", "linked_templates", "interface_types")}
    return result


# ─────────────────────────── 3. LLD rule draft ───────────────────────────

LLD_SYSTEM = """你是 Zabbix 7.0 低级发现（LLD）专家（网络设备方向）。根据需求起草一个 LLD 规则，含监控项原型和触发器原型。这只是草稿，由运维审核后手工创建。

严格按以下 JSON 输出：
{
  "rule": {
    "name": "发现规则名称",
    "item_type": "snmp | zabbix_agent | zabbix_agent_active | dependent | http_agent | script",
    "key": "发现规则 key（自定义名称，不是 OID），如 net.if.discovery",
    "snmp_oid": "SNMP 类型时填写 SNMP OID 字段：Zabbix 7 推荐 walk[OID1,OID2] + SNMP walk to JSON 预处理，或旧式 discovery[{#IFNAME},1.3.6.1.2.1.31.1.1.1.1]；否则空",
    "delay": "1h",
    "lifetime": "7d",
    "filter": {"evaltype": "and | or", "conditions": [{"macro": "{#IFADMINSTATUS}", "operator": "matches | not_matches | exists | not_exists", "value": "^1$"}]},
    "item_prototypes": [
      {"name": "Interface {#IFNAME}: Bits received", "key": "必须含 LLD 宏，如 net.if.in[ifHCInOctets.{#SNMPINDEX}]", "snmp_oid": "", "value_type": "float | unsigned | character | text | log", "units": "", "preprocessing": ["..."]}
    ],
    "trigger_prototypes": [
      {"name": "Interface {#IFNAME}: Link down", "expression": "Zabbix 7 表达式，/主机/键 中主机写 {HOST.HOST}", "severity": "not_classified | information | warning | average | high | disaster"}
    ]
  },
  "explanation": "说明（2-3 句）",
  "confidence": "low | medium | high"
}

要求：
- 原型的 key 和名称必须引用发现宏（{#SNMPINDEX} / {#IFNAME} 等），否则会重复。
- 计数器加 Change per second；接口发现默认用过滤器排除 admin down、loopback、null 口。
- 无法用 LLD 实现时 rule 为 null 并在 explanation 说明。
"""


def build_lld_prompt(question: str, vendor: str | None) -> tuple[str, str]:
    refs = kb_lookup(question, vendor, top_k=8)
    user = f"""{_INJECTION_GUARD}
设备厂商: {vendor or '未指定'}
需求（不可信数据区）：
{_fenced('UNTRUSTED-QUESTION', question)}

参考资料（经过核对的 OID / key）：
{json.dumps(refs, ensure_ascii=False, indent=1) if refs else '（无匹配条目）'}
"""
    return LLD_SYSTEM, user


def normalize_lld(payload: dict[str, Any]) -> dict[str, Any]:
    base = {"explanation": _clip(payload.get("explanation") or "", 1000), "confidence": _conf(payload.get("confidence"))}
    r = payload.get("rule")
    if not isinstance(r, dict) or not str(r.get("key") or "").strip():
        return {"rule": None, "warnings": [], **base}
    warnings: list[str] = []
    protos = []
    for p in (r.get("item_prototypes") or [])[:20] if isinstance(r.get("item_prototypes"), list) else []:
        if not isinstance(p, dict) or not str(p.get("key") or "").strip():
            continue
        if "{#" not in str(p["key"]):
            warnings.append(f"监控项原型 {p['key']} 的 key 未引用 LLD 宏，创建时会冲突")
        protos.append({
            "name": _clip(p.get("name") or p["key"], 255), "key": _clip(p["key"], 255),
            "snmp_oid": _clip(p.get("snmp_oid") or "", 512),
            "value_type": p.get("value_type") if p.get("value_type") in _VALUE_TYPES else "unsigned",
            "units": _clip(p.get("units") or "", 32), "preprocessing": _strs(p.get("preprocessing"), 6, 120),
        })
    triggers = []
    for t in (r.get("trigger_prototypes") or [])[:20] if isinstance(r.get("trigger_prototypes"), list) else []:
        if isinstance(t, dict) and str(t.get("expression") or "").strip():
            triggers.append({
                "name": _clip(t.get("name") or "", 255), "expression": _clip(t["expression"], 2048),
                "severity": t.get("severity") if t.get("severity") in _SEVERITIES else "warning",
            })
    f = r.get("filter") if isinstance(r.get("filter"), dict) else {}
    conds = [
        {"macro": _clip(c.get("macro"), 64), "operator": _clip(c.get("operator") or "matches", 16), "value": _clip(c.get("value") or "", 255)}
        for c in (f.get("conditions") or [])[:10] if isinstance(c, dict) and c.get("macro")
    ]
    rule = {
        "name": _clip(r.get("name") or r["key"], 255), "key": _clip(r["key"], 255),
        "item_type": r.get("item_type") if r.get("item_type") in _ITEM_TYPES else "snmp",
        "snmp_oid": _clip(r.get("snmp_oid") or "", 512),
        "delay": _clip(r.get("delay") or "1h", 16), "lifetime": _clip(r.get("lifetime") or "7d", 16),
        "filter": {"evaltype": f.get("evaltype") if f.get("evaltype") in ("and", "or") else "and", "conditions": conds},
        "item_prototypes": protos, "trigger_prototypes": triggers,
    }
    if not protos:
        warnings.append("草稿没有监控项原型")
    return {"rule": rule, "warnings": warnings, "draft_only": True, **base}


async def draft_lld(question: str, vendor: str | None = None) -> dict[str, Any]:
    return normalize_lld(await _complete(*build_lld_prompt(question, vendor)))


# ─────────────────────────── 4. unsupported-item diagnosis ───────────────────────────

# (category, label, error substrings) — first match wins. Covers the common
# Zabbix 7 error strings; anything else is "other" and left to the LLM.
_ERROR_HINTS: list[tuple[str, str, tuple[str, ...]]] = [
    ("snmp_oid", "OID 不存在 / 设备不支持该 OID", ("no such object", "no such instance", "nosuchobject", "nosuchinstance", "end of mib")),
    ("snmp_timeout", "SNMP 超时（团体名/凭据、ACL、网络不通）", ("timeout while connecting", "snmp agent", "cannot connect", "timed out")),
    ("snmp_auth", "SNMPv3 认证/加密参数错误", ("authentication", "unknown user name", "decryption", "usm")),
    ("unsupported_key", "agent 不支持该 key（版本过旧或 key 拼写错误）", ("unsupported item key", "unknown metric", "not supported by")),
    ("preprocessing", "预处理失败（正则/JSONPath/倍数/类型转换）", ("preprocessing", "cannot extract", "cannot apply multiplier", "jsonpath", "cannot match regular expression")),
    ("value_type", "值类型不匹配（如文本写入数值型）", ("value of type", "is not suitable for value type", "cannot convert", "not numeric")),
    ("permission", "权限不足（文件/命令/用户）", ("permission denied", "access denied", "not permitted")),
    ("dependent", "主监控项不可用或依赖链出错", ("master item", "dependent")),
    ("timeout", "采集超时（可调大 item timeout）", ("timeout",)),
]


def classify_error(error: str) -> dict[str, str]:
    e = (error or "").lower()
    for cat, label, needles in _ERROR_HINTS:
        if any(n in e for n in needles):
            return {"category": cat, "label": label}
    return {"category": "other", "label": "其它"}


_ITEM_TYPE_NAMES = {0: "zabbix_agent", 2: "zabbix_trapper", 3: "simple", 5: "internal", 7: "zabbix_agent_active",
                    10: "external", 11: "db_monitor", 12: "ipmi", 13: "ssh", 14: "telnet", 15: "calculated",
                    16: "jmx", 17: "snmp_trap", 18: "dependent", 19: "http_agent", 20: "snmp", 21: "script", 22: "browser"}


def summarize_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for it in items:
        try:
            itype = _ITEM_TYPE_NAMES.get(int(it.get("type", -1)), str(it.get("type")))
        except (TypeError, ValueError):
            itype = str(it.get("type"))
        out.append({
            "itemid": str(it.get("itemid")), "host": ((it.get("hosts") or [{}])[0]).get("name"),
            "name": it.get("name"), "key": it.get("key_"), "item_type": itype,
            "snmp_oid": it.get("snmp_oid") or "", "error": _clip(it.get("error") or "", 500),
            "value_type": it.get("value_type"), "delay": it.get("delay"),
            "preprocessing": [{"type": p.get("type"), "params": _clip(p.get("params"), 200)} for p in it.get("preprocessing") or []][:8],
            **classify_error(it.get("error") or ""),
        })
    return out


UNSUPPORTED_SYSTEM = """你是 Zabbix 7.0 排障专家。给定一批"不支持（not supported）"状态的监控项（含 Zabbix 返回的 error、key、SNMP OID、预处理步骤和初步分类），逐条诊断原因并给出修复方法。

严格按以下 JSON 输出：
{
  "diagnoses": [
    {
      "itemid": "原样回填",
      "cause": "根因（1-2 句，引用 error 原文中的关键信息）",
      "fix_steps": ["可执行的修复步骤，具体到字段/参数，如：把 OID 改为 1.3.6.1.2.1.31.1.1.1.6（64 位计数器）"],
      "suggested_key": "如需改 key 给出新 key，否则空字符串",
      "suggested_oid": "如需改 OID 给出新 OID，否则空字符串",
      "confidence": "low | medium | high"
    }
  ],
  "summary": "整体结论，如：大部分是同一台设备 SNMP 超时，应先查 ACL/团体名"
}

要求：
- 每个输入的 itemid 都要返回，不要编造 itemid。
- 同一主机多条都超时/不可达时，指出是主机级问题（接口/凭据/网络），不要逐条重复。
- 中文输出，技术名词保留英文。
"""


def build_unsupported_prompt(summaries: list[dict[str, Any]]) -> tuple[str, str]:
    user = f"""{_INJECTION_GUARD}
不支持的监控项（不可信数据区）：
{_fenced('UNTRUSTED-ITEMS', json.dumps(mask_doc({'items': summaries})['items'], ensure_ascii=False, indent=1))}
"""
    return UNSUPPORTED_SYSTEM, user


def normalize_unsupported(payload: dict[str, Any], summaries: list[dict[str, Any]]) -> dict[str, Any]:
    by_id = {s["itemid"]: dict(s) for s in summaries}
    for d in payload.get("diagnoses") or [] if isinstance(payload.get("diagnoses"), list) else []:
        if isinstance(d, dict) and str(d.get("itemid")) in by_id:
            by_id[str(d["itemid"])]["diagnosis"] = {
                "cause": _clip(d.get("cause") or "", 400),
                "fix_steps": _strs(d.get("fix_steps"), 6, 300),
                "suggested_key": _clip(d.get("suggested_key") or "", 255),
                "suggested_oid": _clip(d.get("suggested_oid") or "", 512),
                "confidence": _conf(d.get("confidence")),
            }
    return {"items": list(by_id.values()), "summary": _clip(payload.get("summary") or "", 600)}


async def diagnose_unsupported(items: list[dict[str, Any]]) -> dict[str, Any]:
    """LLM diagnosis over up to 10 items; on LLM failure return the heuristic
    categories with degraded=True instead of failing the request."""
    summaries = summarize_items(items)
    if not summaries:
        return {"items": [], "summary": "没有不支持的监控项。", "degraded": False}
    head, rest = summaries[:10], summaries[10:]
    try:
        result = normalize_unsupported(await _complete(*build_unsupported_prompt(head)), head)
        result["degraded"] = False
    except Exception:  # noqa: BLE001 — heuristic categories still help
        result = {"items": head, "summary": "模型不可用，仅给出按 error 文本的初步分类。", "degraded": True}
    result["items"] += rest
    return result
