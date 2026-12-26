# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Change signals (decision "plan A"): what changed on a device, read only from
data Zabbix already collects. No device login, no stored device credentials.

  reboot           uptime counter fell back (system.uptime / sysUpTime / hrSystemUptime)
  firmware_change  sysDescr / OS / firmware text item changed value
  config_change    Cisco ccmHistoryRunning/StartupLastChanged moved, a Huawei
                   config-change trap item (hwCfgChgNotify / hwCfgManEventlog)
                   got a value, or a trigger event
                   carrying a "config changed" tag (RST_CHANGE_TAGS)
  interface_flap   ifOperStatus changed state (flapping=True from 3 changes)

GET /api/changes?hostid=&group=&since=&until= — also feeds the agentic
investigation tool (ee/net_tools.net_change_signals), the alert enrichment and
the posture timeline.
"""

from __future__ import annotations

import asyncio
import os
import re
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from . import index_whitelist, time_window, viewer_tz
from .permissions import require
from . import zabbix_client as zc
from .api_errors import ApiError, zabbix_error

router = APIRouter(tags=["changes"])

DEFAULT_WINDOW_S = 24 * 3600
MAX_WINDOW_S = 30 * 24 * 3600
# A text item with "discard unchanged, heartbeat 1d" (the stock sysDescr
# preprocessing) has its previous value within a day before the window.
TEXT_LOOKBACK_S = 24 * 3600
FLAP_MIN = 3
MAX_HOSTS = 50
_MAX_ITEMS = 500       # item.get rows per pattern
_MAX_HISTORY = 1000    # history.get rows per call (same bound as ee/net_tools)
_MAX_SIGNALS = 200
# A 32-bit sysUpTime (centiseconds) wraps after ~497 days; a "drop" from near
# the top is a wrap, not a reboot.
_UPTIME_WRAP_S = 42_900_000

# ponytail: one item.get per substring (array search values aren't portable
# across Zabbix versions); 9 small calls per request.
_KEY_PATTERNS = ("uptime", "system.descr", "system.sw.os", "firmware", "net.if.status",
                 "ccmHistory", "hwCfg", "2011.6.10.2.1", "2011.5.25.191.3.1")
# CISCO-CONFIG-MAN-MIB ccmHistory subtree (item.get search only). Only .1
# ccmHistoryRunningLastChanged and .3 ccmHistoryStartupLastChanged mean "config
# changed"; .4/.5/.6 (max entries, entries bumped, event table) do not.
_CISCO_CCM_OID = "1.3.6.1.4.1.9.9.43.1.1"
_CISCO_CCM_CHANGED_RE = re.compile(r"^\.?1\.3\.6\.1\.4\.1\.9\.9\.43\.1\.1\.[13](?:\.0)?$")
# Huawei config-change notifications (verified, docs/MIB-VERIFICATION.md):
#   1.3.6.1.4.1.2011.6.10.2.1     hwCfgManEventlog (HUAWEI-CONFIG-MAN-MIB)
#   1.3.6.1.4.1.2011.5.25.191.3.1 hwCfgChgNotify   (HUAWEI-DATASYNC-MIB)
# Exact match: 2011.6.10.2.10-15 are config-inconsistency traps, not changes.
# snmptrap[] keys are regexes, so "\." is unescaped before matching.
_HW_CFG_TRAP_RE = re.compile(r"(?<!\d)(?:1\.3\.6\.1\.4\.1\.)?2011\.(?:6\.10\.2\.1|5\.25\.191\.3\.1)(?!\.?\d)")
_TEXT_TYPES = {1, 2, 4}                     # character, log, text
_NUM_TYPES = {0, 3}


def _iso(clock: int) -> str:
    # Viewer's zone (UTC when unknown): investigations quote this into reports.
    return viewer_tz.iso(clock)


def _num(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def classify(item: dict[str, Any]) -> str | None:
    """Item → the signal it can carry, or None."""
    key = str(item.get("key_") or "").lower()
    oid = str(item.get("snmp_oid") or "")
    vt = int(item.get("value_type", 3))
    if ("hwcfgchg" in key or "hwcfgmaneventlog" in key
            or _HW_CFG_TRAP_RE.search(key.replace(r"\.", "."))):
        return "cfg_trap"
    if ("ccmhistoryrunninglastchanged" in key or "ccmhistorystartuplastchanged" in key
            or _CISCO_CCM_CHANGED_RE.match(oid)):
        return "cfg_counter" if vt in _NUM_TYPES else None
    if key.startswith("net.if.status"):
        return "iface" if vt in _NUM_TYPES else None
    if "uptime" in key:
        return "uptime" if vt in _NUM_TYPES else None
    if any(p in key for p in ("system.descr", "system.sw.os", "firmware")):
        return "text" if vt in _TEXT_TYPES else None
    return None


def _signal(kind: str, source: str, item: dict[str, Any], clock: int, **detail: Any) -> dict[str, Any]:
    hosts = item.get("hosts") or [{}]
    return {"kind": kind, "source": source, "clock": int(clock), "at": _iso(clock),
            "hostid": str(item.get("hostid") or hosts[0].get("hostid") or ""),
            "host": hosts[0].get("name") or "", "item": item.get("key_") or "",
            "item_name": item.get("name") or "", "detail": detail}


def detect(item: dict[str, Any], points: list[tuple[int, str]], since: int) -> list[dict[str, Any]]:
    """Signals from one item's (clock, value) series, ASC. Only changes at or
    after `since` count; earlier points are the baseline."""
    kind = classify(item)
    out: list[dict[str, Any]] = []
    pairs = [(a, b) for a, b in zip(points, points[1:]) if b[0] >= since]
    if kind == "uptime":
        for (_, va), (cb, vb) in pairs:
            a, b = _num(va), _num(vb)
            if a is not None and b is not None and b < a and a < _UPTIME_WRAP_S:
                out.append(_signal("reboot", "uptime", item, cb, booted_at=_iso(max(cb - int(b), 0)),
                                   uptime_before_s=a, uptime_after_s=b))
    elif kind == "text":
        for (_, va), (cb, vb) in pairs:
            if va.strip() != vb.strip():
                out.append(_signal("firmware_change", "sysdescr", item, cb, before=va[:300], after=vb[:300]))
    elif kind == "cfg_counter":
        for (_, va), (cb, vb) in pairs:
            a, b = _num(va), _num(vb)
            if a is not None and b is not None and b > a:  # a drop is the reboot resetting it
                out.append(_signal("config_change", "vendor_oid", item, cb, before=va, after=vb))
    elif kind == "cfg_trap":
        for c, v in points:
            if c >= since:
                out.append(_signal("config_change", "vendor_trap", item, c, message=v[:300]))
    elif kind == "iface":
        changes = [(cb, va, vb) for (_, va), (cb, vb) in pairs if va != vb]
        if changes:
            out.append(_signal("interface_flap", "ifoperstatus", item, changes[-1][0],
                               transitions=len(changes), flapping=len(changes) >= FLAP_MIN,
                               last_from=changes[-1][1], last_to=changes[-1][2]))
    return out


def change_tags() -> list[str]:
    raw = os.environ.get("RST_CHANGE_TAGS", "").strip()
    return [t.strip() for t in (raw or "config_change,change").split(",") if t.strip()]


def from_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for ev in events:
        hosts = ev.get("hosts") or [{}]
        clock = int(ev.get("clock") or 0)
        out.append({"kind": "config_change", "source": "trigger_tag", "clock": clock, "at": _iso(clock),
                    "hostid": str(hosts[0].get("hostid") or ""), "host": hosts[0].get("name") or "",
                    "item": "", "item_name": ev.get("name") or "",
                    "detail": {"eventid": ev.get("eventid"),
                               "tags": [f"{t.get('tag')}:{t.get('value')}" for t in ev.get("tags") or []][:10]}})
    return out


async def _items(cli: Any, scope: dict[str, Any]) -> list[dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    searches = [{"key_": p} for p in _KEY_PATTERNS] + [{"snmp_oid": _CISCO_CCM_OID}]
    for s in searches:
        for it in await cli.call("item.get", {
            "output": ["itemid", "hostid", "key_", "name", "value_type", "snmp_oid", "lastvalue", "lastclock"],
            "selectHosts": ["hostid", "name"], "search": s, "monitored": True,
            "limit": _MAX_ITEMS, **scope,
        }) or []:
            if classify(it):
                out.setdefault(str(it["itemid"]), it)
    return list(out.values())


async def _history(cli: Any, items: list[dict[str, Any]], t_from: int, t_till: int) -> tuple[dict[str, list], bool]:
    """itemid → [(clock, value)] ASC; one call per (signal family, value_type)
    so 1-minute uptime / ifOperStatus polls can't push the sparse text and
    config items out of the row cap. Newest rows win when the cap is hit
    (truncated=True)."""
    by_type: dict[tuple[str, int], list[str]] = {}
    for it in items:
        kind = classify(it)
        fam = kind if kind in ("uptime", "iface") else "sparse"
        by_type.setdefault((fam, int(it.get("value_type", 3))), []).append(str(it["itemid"]))
    series: dict[str, list[tuple[int, str]]] = {}
    truncated = False
    for (_, vt), ids in by_type.items():
        rows = await cli.call("history.get", {
            "output": ["itemid", "clock", "value"], "history": vt, "itemids": ids,
            "time_from": t_from, "time_till": t_till,
            "sortfield": "clock", "sortorder": "DESC", "limit": _MAX_HISTORY,
        }) or []
        truncated = truncated or len(rows) >= _MAX_HISTORY
        for r in reversed(rows):
            series.setdefault(str(r.get("itemid")), []).append((int(r.get("clock") or 0), str(r.get("value") or "")))
    return series, truncated


def last_boot(item: dict[str, Any], since: int, until: int) -> list[dict[str, Any]]:
    """Reboot from the item's current value (lastclock - uptime) when it falls in
    the window: catches the latest reboot even when history was truncated.
    ponytail: a wrapped 32-bit sysUpTime reads as a recent boot here; rare
    (every ~497 days), switch to hrSystemUptime/64-bit if it shows up."""
    up, at = _num(item.get("lastvalue")), int(_num(item.get("lastclock")) or 0)
    if up is None or not at:
        return []
    booted = at - int(up)
    if not (since <= booted <= until):
        return []
    return [_signal("reboot", "uptime_last", item, booted, booted_at=_iso(booted), uptime_after_s=up)]


async def collect(scope: dict[str, Any], since: int, until: int, cli: Any = None) -> dict[str, Any]:
    """All change signals for hosts in `scope` ({"hostids": [...]} or
    {"groupids": [...]}) between since and until, newest first."""
    cli = cli or zc.get_client()
    items = await _items(cli, scope)
    series, truncated = await _history(cli, items, since - TEXT_LOOKBACK_S, until)
    signals: list[dict[str, Any]] = []
    for it in items:
        found = detect(it, series.get(str(it["itemid"]), []), since)
        if not found and classify(it) == "uptime":
            found = last_boot(it, since, until)
        signals += found
    events = await cli.call("event.get", {
        "output": ["eventid", "name", "clock"], "source": 0, "object": 0, "value": 1,
        "time_from": since, "time_till": until, "evaltype": 2,  # 2 = Or
        "tags": [{"tag": t, "operator": 4} for t in change_tags()],  # 4 = Exists
        "selectHosts": ["hostid", "name"], "selectTags": "extend",
        "sortfield": ["clock"], "sortorder": "DESC", "limit": _MAX_SIGNALS, **scope,
    }) or []
    signals += from_events(events)
    signals.sort(key=lambda s: -s["clock"])
    counts: dict[str, int] = {}
    for s in signals:
        counts[s["kind"]] = counts.get(s["kind"], 0) + 1
    return {"since": _iso(since), "until": _iso(until), "counts": counts,
            "signals": signals[:_MAX_SIGNALS], "total": len(signals),
            "truncated": truncated or len(signals) > _MAX_SIGNALS,
            "items_checked": len(items)}


def window(since: Any = None, until: Any = None, now: float | None = None) -> tuple[int, int]:
    now = time.time() if now is None else now
    t_till = time_window.to_epoch(until, "until") or int(now)
    t_from = time_window.to_epoch(since, "since") or t_till - DEFAULT_WINDOW_S
    return max(t_from, t_till - MAX_WINDOW_S), t_till


async def safe_collect(scope: dict[str, Any], since: int, until: int, cli: Any = None,
                       timeout_s: float = 15.0) -> dict[str, Any]:
    """collect() for enrichment/posture: bounded time, never raises."""
    try:
        return await asyncio.wait_for(collect(scope, since, until, cli), timeout=timeout_s)
    except Exception as e:  # noqa: BLE001 — a side panel, not the main answer
        return {"signals": [], "counts": {}, "total": 0, "error": str(e)[:200] or type(e).__name__}


@router.get("/api/changes", dependencies=[require("view")])
async def get_changes(hostid: list[str] = Query(default=[]), group: str | None = None,
                      since: str | None = None, until: str | None = None) -> dict[str, Any]:
    ids = sorted({h.strip() for raw in hostid for h in raw.split(",") if h.strip()})
    if any(not (h.isascii() and h.isdigit()) for h in ids):
        raise ApiError("hostid_not_numeric")
    if len(ids) > MAX_HOSTS:
        raise ApiError("too_many_hosts", limit=MAX_HOSTS)
    t_from, t_till = window(since, until)
    try:
        if ids:
            allowed = await index_whitelist.allowed_hostids(ids)
            if len(allowed) != len(ids):
                raise ApiError("hosts_not_whitelisted", 403)
            scope: dict[str, Any] = {"hostids": ids}
        elif group:
            wl = index_whitelist.get()
            if not wl.is_allowed(group):
                raise ApiError("index_not_whitelisted", 403, index=group, patterns=wl.patterns())
            gids = await zc.resolve_group_ids(group)
            if not gids:
                raise ApiError("host_group_not_found", 404, group=group)
            scope = {"groupids": gids}
        else:
            raise ApiError("hostid_or_group_required")
        out = await collect(scope, t_from, t_till)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        raise zabbix_error(e, context="changes") from e
    return {"hostids": ids, "group": group, **out}
