# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Network posture summary for the on-call board (GET /api/posture/summary).

Live from Zabbix, no store: current problems by severity, unreachable hosts
(agent / SNMP / IPMI / JMX interface availability + ICMP ping items), links
over the busy threshold right now, top noisy
triggers and top flapping interfaces over the window, and a problem timeline.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections import Counter, defaultdict
from datetime import datetime
from typing import Any

from fastapi import APIRouter

from . import change_signals, index_whitelist
from .permissions import require
from .api_errors import ApiError, zabbix_error
from .output_lang import t
from .alerts.store import histogram_seconds, iso
from .report_agg import LINK_BUSY_PCT, interface_id
from .zabbix_client import get_client, resolve_group_ids, severity_int, severity_name

router = APIRouter(tags=["posture"])

_IFACE_TYPES = {"1": "agent", "2": "snmp", "3": "ipmi", "4": "jmx"}
_SEVERITIES = ["critical", "high", "medium", "low", "info"]
# ponytail: name/tag heuristic for "interface" triggers; covers the stock
# Zabbix network templates ("Interface X: Link down", "operational status").
_IFACE_RE = re.compile(r"link down|interface|operational status|ifoper|port .*down|接口|端口", re.I)
_IFACE_TAGS = {"interface", "ifname", "port"}


def is_interface_event(ev: dict[str, Any]) -> bool:
    tags = ev.get("tags") or []
    if any(str(t.get("tag", "")).lower() in _IFACE_TAGS for t in tags if isinstance(t, dict)):
        return True
    return bool(_IFACE_RE.search(str(ev.get("name") or "")))


def busy_links(items: list[dict], threshold: float = LINK_BUSY_PCT) -> dict[str, Any]:
    """Interfaces whose current (lastvalue) in/out rate is >= threshold % of
    net.if.speed. Instantaneous, unlike the report's P95-over-trends view."""
    ports: dict[tuple[str, str], dict[str, dict]] = {}
    for it in items:
        parsed = interface_id(str(it.get("key_") or ""))
        if parsed:
            ports.setdefault((str(it.get("hostid")), parsed[1]), {})[parsed[0]] = it
    rows: list[dict[str, Any]] = []
    for (hostid, ifid), p in ports.items():
        try:
            speed = float((p.get("speed") or {}).get("lastvalue") or 0)
            rate = max(float((p.get(k) or {}).get("lastvalue") or 0) for k in ("in", "out"))
        except ValueError:
            continue
        if speed <= 0 or ("in" not in p and "out" not in p):
            continue
        ref = p.get("in") or p.get("out") or {}
        rows.append({"hostid": hostid, "host": (ref.get("hosts") or [{}])[0].get("name", hostid),
                     "interface": ifid, "name": ref.get("name", ""),
                     "util_pct": round(rate / speed * 100, 1)})
    busy = sorted((r for r in rows if r["util_pct"] >= threshold), key=lambda r: -r["util_pct"])
    return {"total": len(rows), "busy": len(busy), "threshold_pct": threshold, "top": busy[:10]}


def summarize(problems: list[dict], events: list[dict], hosts: list[dict],
              icmp_items: list[dict], *, since: float, until: float,
              if_items: list[dict] | None = None) -> dict[str, Any]:
    """Pure aggregation over raw Zabbix rows (unit-tested)."""
    # current problems by severity
    sev = Counter(severity_name(p.get("severity")) for p in problems)
    by_severity = [{"key": s, "count": sev.get(s, 0)} for s in _SEVERITIES]
    unacked = sum(1 for p in problems if str(p.get("acknowledged")) == "0")

    # unreachable hosts
    down: dict[str, dict[str, Any]] = {}
    for h in hosts:
        for itf in h.get("interfaces") or []:
            if str(itf.get("available")) == "2":
                d = down.setdefault(str(h.get("hostid")), {"hostid": h.get("hostid"), "host": h.get("name"), "reasons": []})
                d["reasons"].append({"type": _IFACE_TYPES.get(str(itf.get("type")), "other"),
                                     "ip": itf.get("ip"), "error": itf.get("error") or ""})
    names = {str(h.get("hostid")): h.get("name") for h in hosts}
    for it in icmp_items:
        if str(it.get("lastvalue")) == "0" and str(it.get("lastclock") or "0") != "0":
            hid = str(it.get("hostid"))
            d = down.setdefault(hid, {"hostid": hid, "host": names.get(hid, hid), "reasons": []})
            d["reasons"].append({"type": "icmp", "ip": None, "error": t("ICMP ping 不通", "ICMP ping failed")})
    by_type = Counter(r["type"] for d in down.values() for r in d["reasons"])

    # noisy triggers / flapping interfaces over the window
    def host_of(ev):
        hs = ev.get("hosts") or [{}]
        return hs[0].get("name") or "", str(hs[0].get("hostid") or "")

    noisy: dict[str, dict[str, Any]] = {}
    flaps: dict[tuple[str, str], dict[str, Any]] = {}
    for ev in events:
        hn, hid = host_of(ev)
        n = noisy.setdefault(str(ev.get("objectid")), {
            "triggerid": str(ev.get("objectid")), "name": ev.get("name"), "host": hn,
            "severity": severity_name(ev.get("severity")), "count": 0})
        n["count"] += 1
        if is_interface_event(ev):
            f = flaps.setdefault((hid, str(ev.get("objectid"))), {
                "hostid": hid, "host": hn, "triggerid": str(ev.get("objectid")),
                "name": ev.get("name"), "count": 0, "last_clock": 0})
            f["count"] += 1
            f["last_clock"] = max(f["last_clock"], int(ev.get("clock") or 0))
    top_noisy = sorted(noisy.values(), key=lambda x: -x["count"])[:10]
    top_flap = sorted((f for f in flaps.values() if f["count"] >= 2), key=lambda x: -x["count"])[:10]

    # timeline
    step = histogram_seconds(since, until)
    buckets: dict[int, dict[str, int]] = defaultdict(lambda: {"count": 0, "max": 0})
    for ev in events:
        b = int(int(ev.get("clock") or 0) // step)
        buckets[b]["count"] += 1
        buckets[b]["max"] = max(buckets[b]["max"], severity_int(ev.get("severity")))
    timeline = [{"ts": iso(b * step), "count": buckets[b]["count"] if b in buckets else 0,
                 "max_severity": severity_name(buckets[b]["max"]) if b in buckets else None}
                for b in range(int(since // step), int(until // step) + 1)]
    recent = [{"eventid": ev.get("eventid"), "name": ev.get("name"), "host": host_of(ev)[0],
               "severity": severity_name(ev.get("severity")), "clock": int(ev.get("clock") or 0)}
              for ev in sorted(events, key=lambda e: -int(e.get("clock") or 0))[:20]]

    return {
        "problems": {"total": len(problems), "unacknowledged": unacked, "by_severity": by_severity},
        "hosts": {"monitored": len(hosts), "unreachable": len(down)},
        "unreachable_hosts": {"total": len(down), "by_type": dict(by_type),
                              "hosts": sorted(down.values(), key=lambda d: str(d["host"]))[:50]},
        "links": busy_links(if_items or []),
        "top_noisy_triggers": top_noisy,
        "top_flapping_interfaces": top_flap,
        "timeline": timeline,
        "recent_problems": recent,
        "window": {"since": iso(since), "until": iso(until), "bucket_seconds": step},
    }


def add_changes_to_timeline(timeline: list[dict], signals: list[dict], step: int) -> None:
    """Per-bucket change-signal count (`changes`) next to the problem count."""
    per = Counter(int(s["clock"]) // step for s in signals)
    for b in timeline:
        b["changes"] = per.get(int(datetime.fromisoformat(b["ts"]).timestamp()) // step, 0)


@router.get("/api/posture/summary", dependencies=[require("view")])
async def posture_summary(group: str | None = None, hours: int = 24) -> dict[str, Any]:
    wl = index_whitelist.get()
    groupids: list[str] | None = None
    if group:
        if not wl.is_allowed(group):
            raise ApiError("index_not_whitelisted", 403, index=group, patterns=wl.patterns())
        groupids = await resolve_group_ids(group)
        if not groupids:
            raise ApiError("host_group_not_found", 404, group=group)
    elif wl.is_active():
        raise ApiError("group_required_by_whitelist")

    hours = max(1, min(hours, 720))
    until = time.time()
    since = until - hours * 3600
    scope = {"groupids": groupids} if groupids else {}
    cli = get_client()
    try:
        problems, events, hosts, icmp, if_items = await asyncio.gather(
            cli.call("problem.get", {"output": ["eventid", "objectid", "name", "severity", "clock", "acknowledged"],
                                     "sortfield": ["eventid"], "sortorder": "DESC", "limit": 5000, **scope}),
            cli.call("event.get", {"output": ["eventid", "objectid", "name", "severity", "clock"],
                                   "source": 0, "object": 0, "value": 1, "time_from": int(since),
                                   "selectHosts": ["hostid", "name"], "selectTags": "extend",
                                   "sortfield": ["clock"], "sortorder": "DESC", "limit": 10000, **scope}),
            cli.call("host.get", {"output": ["hostid", "name"], "monitored_hosts": True,
                                  "selectInterfaces": ["type", "ip", "available", "error"], **scope}),
            cli.call("item.get", {"output": ["hostid", "lastvalue", "lastclock"], "filter": {"key_": "icmpping"},
                                  "monitored": True, **scope}),
            cli.call("item.get", {"output": ["itemid", "hostid", "key_", "name", "lastvalue"],
                                  "selectHosts": ["hostid", "name"], "search": {"key_": "net.if."},
                                  "startSearch": True, "monitored": True, **scope}),
        )
    except Exception as e:  # noqa: BLE001
        raise zabbix_error(e, context="posture") from e
    out = summarize(problems or [], events or [], hosts or [], icmp or [], since=since, until=until,
                    if_items=if_items or [])
    out["changes"] = await change_signals.safe_collect(scope, int(since), int(until), cli)
    add_changes_to_timeline(out["timeline"], out["changes"]["signals"], out["window"]["bucket_seconds"])
    out["group"] = group
    out["events_truncated"] = len(events or []) >= 10000
    return out
