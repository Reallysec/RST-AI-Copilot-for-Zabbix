# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Maintenance-window assistant: NL → maintenance.create params, preview first.

draft()  — LLM turns the request into a structured intent; we resolve hosts /
           groups inside the caller's scope, compute epochs and timeperiods
           ourselves (the model never does date arithmetic), and park the exact
           params behind a single-use confirm token.
apply    — only via take_draft(token): the stored params, unchanged, and only
           for the user who drafted them. Nothing is created without it.
"""

from __future__ import annotations

import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from . import index_whitelist
from . import zabbix_client as zc
from .llm import _parse_json
from .llm_router import get_router
from .prompts import _INJECTION_GUARD, _fenced

TOKEN_TTL_S = 15 * 60
_MIN_PERIOD_S = 300               # Zabbix minimum
_MAX_PERIOD_S = 30 * 24 * 3600
_MAX_HOSTS = 50
_DEFAULT_RECURRING_DAYS = 30
# Appended to the description of every maintenance this product creates. Zabbix
# maintenances have no tags of their own (their `tags` filter problems), so the
# description is the only place to mark ownership; DELETE refuses anything without it.
MARKER = "[RST AI Copilot for Zabbix]"

SYSTEM = """你是 Zabbix 7.0 维护窗口助手。把用户的自然语言维护需求转成结构化意图。你不需要计算时间戳，只给出本地时间。

严格按以下 JSON 输出：
{
  "name": "维护名称（简短，含对象和事由）",
  "description": "说明",
  "hosts": ["主机显示名，必须从给定主机列表中选"],
  "groups": ["主机组名，仅当用户明确要求整组维护时填写"],
  "start": "开始时间，本地时间 YYYY-MM-DDTHH:MM",
  "duration_minutes": 120,
  "recurrence": "once | daily | weekly",
  "every": 1,
  "weekdays": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
  "until": "周期性维护的结束日期 YYYY-MM-DD，未提及则空字符串",
  "collect_data": true,
  "tags": [{"tag": "问题标签名", "operator": "equals | contains", "value": "值"}],
  "explanation": "你如何理解这个需求（1-2 句），有歧义要指出"
}

要求：
- collect_data：用户没说"不采集数据/停止采集"时一律 true（维护期间继续采集，只抑制告警）。
- tags 仅用于"只屏蔽某些问题"的需求，否则给空数组；collect_data=false 时 tags 必须为空。
- weekdays 仅 recurrence=weekly 时填写。
- 主机或时间无法确定时，照样输出 JSON，在 explanation 说明缺什么；不要编造主机名。
"""

_WEEKDAY_BITS = {"mon": 1, "tue": 2, "wed": 4, "thu": 8, "fri": 16, "sat": 32, "sun": 64}

# token → {params, preview, owner, index, exp}
# ponytail: in-process dict, fine for the single uvicorn worker the image runs; move to SQLite if workers > 1.
_drafts: dict[str, dict[str, Any]] = {}
_lock = threading.Lock()


def _now() -> datetime:
    return datetime.now().astimezone()


def _iso(ts: float, spec: str = "minutes") -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone().isoformat(timespec=spec)


def _parse_local(s: Any) -> datetime | None:
    try:
        dt = datetime.fromisoformat(str(s).strip())
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.astimezone()  # naive → server local time


async def _resolve_targets(index: str, intent: dict[str, Any]) -> tuple[list[dict], list[dict], list[str]]:
    warnings: list[str] = []
    hosts: dict[str, dict] = {}
    for name in [h for h in intent.get("hosts") or [] if isinstance(h, str) and h.strip()][:_MAX_HOSTS]:
        try:
            h = await zc.resolve_host_in_group(index, name)
            hosts[h["hostid"]] = h
        except zc.ScopeResolutionError:
            warnings.append(f"主机 '{name}' 不在主机组 '{index}' 内，已忽略")
    groups: dict[str, dict] = {}
    wl = index_whitelist.get()
    for name in [g for g in intent.get("groups") or [] if isinstance(g, str) and g.strip()][:10]:
        if not wl.is_allowed(name):
            warnings.append(f"主机组 '{name}' 不在白名单内，已忽略")
            continue
        rows = await zc.get_client().call("hostgroup.get", {"output": ["groupid", "name"], "filter": {"name": [name]}}) or []
        if rows:
            groups[rows[0]["groupid"]] = {"groupid": rows[0]["groupid"], "name": rows[0]["name"]}
        else:
            warnings.append(f"主机组 '{name}' 不存在，已忽略")
    return list(hosts.values()), list(groups.values()), warnings


def build_params(intent: dict[str, Any], hosts: list[dict], groups: list[dict], now: datetime) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    """Intent → (maintenance.create params, human preview, warnings). Pure — tested directly."""
    warnings: list[str] = []
    start = _parse_local(intent.get("start"))
    if start is None:
        start = now
        warnings.append("未能识别开始时间，默认从现在开始")
    try:
        period = int(float(intent.get("duration_minutes") or 0) * 60)
    except (TypeError, ValueError):
        period = 0
    if period < _MIN_PERIOD_S:
        warnings.append("维护时长不足 5 分钟或未识别，已设为 1 小时" if period <= 0 else "维护时长已提升到最小 5 分钟")
        period = 3600 if period <= 0 else _MIN_PERIOD_S
    if period > _MAX_PERIOD_S:
        warnings.append("维护时长超过 30 天，已截断为 30 天")
        period = _MAX_PERIOD_S
    if start + timedelta(seconds=period) <= now:
        warnings.append("维护时间已经过去，请确认日期")

    recurrence = intent.get("recurrence") if intent.get("recurrence") in ("once", "daily", "weekly") else "once"
    try:
        every = max(1, min(int(intent.get("every") or 1), 99))
    except (TypeError, ValueError):
        every = 1
    start_ts = int(start.timestamp())
    tod = start.hour * 3600 + start.minute * 60
    if recurrence == "once":
        tp: dict[str, Any] = {"timeperiod_type": 0, "start_date": start_ts, "period": period}
        active_since, active_till = start_ts, start_ts + period
    else:
        until = _parse_local(intent.get("until")) if intent.get("until") else None
        if until is not None and until.date() < start.date():
            warnings.append("周期性维护的结束日期早于开始日期，已忽略")
            until = None
        if until is None:
            until = start + timedelta(days=_DEFAULT_RECURRING_DAYS)
            warnings.append(f"周期性维护未给结束日期，默认 {_DEFAULT_RECURRING_DAYS} 天后失效")
        active_since = int(start.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
        active_till = int(until.replace(hour=23, minute=59, second=0, microsecond=0).timestamp())
        tp = {"timeperiod_type": 2 if recurrence == "daily" else 3, "every": every, "start_time": tod, "period": period}
        if recurrence == "weekly":
            bits = sum(_WEEKDAY_BITS.get(str(d).lower()[:3], 0) for d in set(intent.get("weekdays") or []))
            tp["dayofweek"] = bits or _WEEKDAY_BITS[start.strftime("%a").lower()[:3]]

    collect = intent.get("collect_data") is not False
    tags = []
    for t in intent.get("tags") or []:
        if isinstance(t, dict) and str(t.get("tag") or "").strip():
            tags.append({"tag": str(t["tag"])[:255], "operator": 0 if t.get("operator") == "equals" else 2,  # 0 Equals, 2 Contains
                         "value": str(t.get("value") or "")[:255]})
    if tags and not collect:
        warnings.append("不采集数据的维护不支持问题标签，已去掉标签")
        tags = []

    params: dict[str, Any] = {
        "name": (str(intent.get("name") or "").strip() or f"RST maintenance {start:%Y-%m-%d %H:%M}")[:128],
        "description": "\n\n".join(
            x for x in (str(intent.get("description") or "").strip()[: 2048 - len(MARKER) - 2], MARKER) if x),
        "active_since": active_since,
        "active_till": active_till,
        "maintenance_type": 0 if collect else 1,  # 0 = with data collection, 1 = no data
        "timeperiods": [tp],
    }
    if hosts:
        params["hosts"] = [{"hostid": h["hostid"]} for h in hosts]
    if groups:
        params["groups"] = [{"groupid": g["groupid"]} for g in groups]
    if tags:
        params["tags"] = tags
        params["tags_evaltype"] = 0

    end = start + timedelta(seconds=period)
    preview = {
        "name": params["name"],
        "hosts": [h["name"] for h in hosts],
        "groups": [g["name"] for g in groups],
        "start": start.isoformat(timespec="minutes"),
        "end": end.isoformat(timespec="minutes"),
        "duration_minutes": period // 60,
        "recurrence": recurrence,
        "every": every if recurrence != "once" else None,
        "active_till": _iso(active_till),
        "data_collection": collect,
        "tags": [f"{t['tag']}{'=' if t['operator'] == 0 else '~'}{t['value']}" for t in tags],
    }
    return params, preview, warnings


async def draft(question: str, index: str, owner: str | None) -> dict[str, Any]:
    now = _now()
    host_names = [h["name"] for h in (await zc.list_hosts(index))[:200]]
    user = f"""{_INJECTION_GUARD}
当前本地时间: {now.isoformat(timespec='minutes')}（{now:%A}）
主机组: {index}
该组主机列表: {host_names}

维护需求（不可信数据区）：
{_fenced('UNTRUSTED-REQUEST', question)}
"""
    resp, _p = await get_router().chat_completion(
        messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}], temperature=0,
    )
    intent = _parse_json(resp.choices[0].message.content or "")
    hosts, groups, warnings = await _resolve_targets(index, intent)
    params, preview, w2 = build_params(intent, hosts, groups, now)
    warnings += w2
    out: dict[str, Any] = {
        "preview": preview, "params": params, "warnings": warnings,
        "explanation": str(intent.get("explanation") or "")[:600],
    }
    if not hosts and not groups:
        out["warnings"].append("没有可解析的主机或主机组，无法创建维护")
        out["confirm_token"] = None
        return out
    token = secrets.token_urlsafe(24)
    exp = time.time() + TOKEN_TTL_S
    with _lock:
        for k in [k for k, v in _drafts.items() if v["exp"] < time.time()]:
            _drafts.pop(k, None)
        _drafts[token] = {"params": params, "preview": preview, "owner": owner, "index": index, "exp": exp}
    out["confirm_token"] = token
    out["expires_at"] = _iso(exp, "seconds")
    return out


def take_draft(token: str, owner: str | None) -> dict[str, Any] | None:
    """Pop a live draft for this owner (single use). None when unknown/expired/other user."""
    with _lock:
        d = _drafts.get(token or "")
        if not d or d["exp"] < time.time() or d["owner"] != owner:
            return None
        return _drafts.pop(token)


def restore_draft(token: str, d: dict[str, Any]) -> None:
    """Put a taken draft back (maintenance.create failed) until it expires."""
    if d["exp"] > time.time():
        with _lock:
            _drafts[token] = d


def is_managed(m: dict[str, Any]) -> bool:
    """Created by this product (see MARKER) — the only maintenances it may delete."""
    return MARKER in str(m.get("description") or "")


def summarize(m: dict[str, Any], now: float | None = None) -> dict[str, Any]:
    now = time.time() if now is None else now
    since, till = int(m.get("active_since") or 0), int(m.get("active_till") or 0)
    return {
        "maintenanceid": m.get("maintenanceid"),
        "name": m.get("name"),
        "description": (m.get("description") or "").replace(MARKER, "").strip(),
        "managed": is_managed(m),
        "data_collection": str(m.get("maintenance_type", "0")) == "0",
        "active_since": _iso(since),
        "active_till": _iso(till),
        # ponytail: active = inside the active_since..till envelope; per-timeperiod evaluation skipped.
        "status": "active" if since <= now < till else "upcoming",
        "hosts": [h.get("name") for h in m.get("hosts") or []],
        "groups": [g.get("name") for g in m.get("hostgroups") or m.get("groups") or []],
        "timeperiods": m.get("timeperiods") or [],
        "tags": m.get("tags") or [],
    }
