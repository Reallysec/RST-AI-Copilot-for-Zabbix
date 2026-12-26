# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Network-ops report aggregations over the Zabbix API.

Ported from the Elastic edition's report_agg: one async function per data
source, each independently degrades to an empty structure so the report never
500s. Every struct carries ``degraded``: None when the numbers are real, a
reason string when the fetch failed and the zeros are placeholders — a report
that prints "本周期无故障" because Zabbix timed out reads a broken pipeline as a
quiet night.

``cli`` is anything with ``async call(method, params)`` (zabbix_client's
ZabbixClient in production, a fake in tests). The math (percentile, timeleft,
MTTA/MTTR) is in small pure helpers so it is testable without RPC.
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
import re
from typing import Any, Awaitable, Callable

logger = logging.getLogger("rst.report_agg")

# Per-source wall-clock budget. trend.get over 30 days for many interfaces is
# the slow one; a dead Zabbix must degrade fast instead of stalling the report.
ZBX_TIMEOUT_S = float(os.getenv("RST_REPORT_ZBX_TIMEOUT_S", "20"))
LINK_BUSY_PCT = float(os.getenv("RST_REPORT_LINK_BUSY_PCT", "80"))
FORECAST_HORIZON_DAYS = float(os.getenv("RST_REPORT_FORECAST_DAYS", "90"))
TOP_N = 10
_CHUNK = 200  # itemids / eventids per RPC call

SEVERITY_NAMES = ["未分类", "信息", "警告", "一般严重", "严重", "灾难"]

#: source key → label shown in the degraded banner; also fixes banner order.
SOURCE_LABELS = {
    "links": "链路容量", "problems": "故障统计", "availability": "可用性",
    "sla": "SLA", "audit": "AI 用量",
}


def collect_degraded(ctx: dict) -> list[dict]:
    """Sources whose zeros are placeholders. Shared by the API payload and the
    markdown so the two cannot disagree."""
    return [
        {"source": k, "label": label, "reason": (ctx.get(k) or {}).get("degraded")}
        for k, label in SOURCE_LABELS.items()
        if (ctx.get(k) or {}).get("degraded")
    ]


def _reason(e: Exception) -> str:
    return (str(e) or type(e).__name__)[:160]


async def _guard(name: str, coro: Awaitable[dict], empty: Callable[[str | None], dict]) -> dict:
    try:
        return await asyncio.wait_for(coro, ZBX_TIMEOUT_S)
    except Exception as e:  # noqa: BLE001 — a report never 500s on one source
        logger.warning(f"report source {name} failed: {e}")
        return empty(_reason(e))


def _chunks(seq: list, n: int = _CHUNK):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def _scope(groupids: list[str] | None) -> dict[str, Any]:
    return {"groupids": groupids} if groupids else {}


# ───────────────────────────── pure math ─────────────────────────────


def percentile(values: list[float], pct: float) -> float | None:
    """Nearest-rank percentile (what Zabbix/ops tooling report as P95)."""
    if not values:
        return None
    s = sorted(values)
    k = max(0, math.ceil(pct / 100 * len(s)) - 1)
    return s[k]


def timeleft(points: list[tuple[float, float]], threshold: float, now: float) -> float | None:
    """Seconds from ``now`` until a least-squares line through ``points``
    reaches ``threshold`` — Zabbix's timeleft() with the default linear fit.
    None when the trend is flat/falling (Zabbix returns 1.79e308 there);
    0 when the fitted value at ``now`` is already past the threshold."""
    if len(points) < 2:
        return None
    n = len(points)
    mt = sum(t for t, _ in points) / n
    mv = sum(v for _, v in points) / n
    den = sum((t - mt) ** 2 for t, _ in points)
    if den == 0:
        return None
    slope = sum((t - mt) * (v - mv) for t, v in points) / den
    if slope <= 0:
        return None
    t_hit = mt + (threshold - mv) / slope
    return max(0.0, t_hit - now)


_IF_KEY = re.compile(r"^net\.if\.(in|out|speed)\[(.*)\]$")


def interface_id(key: str) -> tuple[str, str] | None:
    """``net.if.in[ifHCInOctets.3]`` → ("in", "3"); ``net.if.in["eth0"]`` →
    ("in", "eth0"). Pairs SNMP in/out/speed items of one port by its ifIndex,
    and agent items by their interface name."""
    m = _IF_KEY.match(key or "")
    if not m:
        return None
    arg = m.group(2).split(",")[0].strip().strip('"')
    if arg.startswith("if") and "." in arg:  # SNMP: ifHCInOctets.{#SNMPINDEX}
        arg = arg.rsplit(".", 1)[1]
    return m.group(1), arg


# ───────────────────────────── link capacity ─────────────────────────────


def empty_links(degraded: str | None = None) -> dict:
    return {"total": 0, "busy_threshold_pct": LINK_BUSY_PCT, "top": [], "busy": [],
            "forecast": [], "degraded": degraded}


async def _trends(cli, itemids: list[str], start: int, end: int, fields: list[str]) -> list[dict]:
    rows: list[dict] = []
    for chunk in _chunks(itemids):
        rows += await cli.call("trend.get", {
            "output": ["itemid", "clock", *fields], "itemids": chunk,
            "time_from": start, "time_till": end,
        }) or []
    return rows


async def _link_capacity(cli, start: int, end: int, groupids: list[str] | None) -> dict:
    items = await cli.call("item.get", {
        "output": ["itemid", "key_", "name", "lastvalue", "hostid"],
        "selectHosts": ["hostid", "name"],
        "search": {"key_": "net.if."}, "startSearch": True,
        "monitored": True, **_scope(groupids),
    }) or []

    # (hostid, ifid) → {"in": item, "out": item, "speed": item}
    ports: dict[tuple[str, str], dict[str, dict]] = {}
    for it in items:
        parsed = interface_id(it.get("key_", ""))
        if not parsed:
            continue
        kind, ifid = parsed
        ports.setdefault((str(it.get("hostid")), ifid), {})[kind] = it

    traffic_ids = [p[k]["itemid"] for p in ports.values() for k in ("in", "out") if k in p]
    series: dict[str, list[tuple[int, float]]] = {}
    for r in await _trends(cli, traffic_ids, start, end, ["value_avg"]):
        series.setdefault(str(r["itemid"]), []).append((int(r["clock"]), float(r["value_avg"])))

    links: list[dict] = []
    for (hostid, ifid), p in ports.items():
        if "in" not in p and "out" not in p:
            continue
        ref = p.get("in") or p.get("out")
        host = (ref.get("hosts") or [{}])[0].get("name", hostid)
        try:
            speed = float((p.get("speed") or {}).get("lastvalue") or 0)
        except ValueError:
            speed = 0.0
        p95 = {k: percentile([v for _, v in series.get(p[k]["itemid"], [])], 95) if k in p else None
               for k in ("in", "out")}
        if p95["in"] is None and p95["out"] is None:
            continue  # no trend data in window
        peak = max(v for v in p95.values() if v is not None)
        util = round(peak / speed * 100, 1) if speed > 0 else None
        link = {"hostid": hostid, "host": host, "interface": ifid, "name": ref.get("name", ""),
                "speed_bps": speed or None, "in_p95_bps": p95["in"], "out_p95_bps": p95["out"],
                "p95_bps": peak, "util_pct": util, "days_left": None}
        if speed > 0:
            # Hourly utilisation of the busier direction → linear forecast to 100%.
            hourly: dict[int, float] = {}
            for k in ("in", "out"):
                for t, v in series.get((p.get(k) or {}).get("itemid", ""), []):
                    hourly[t] = max(hourly.get(t, 0.0), v / speed * 100)
            left = timeleft(sorted(hourly.items()), 100.0, end)
            if left is not None:
                link["days_left"] = round(left / 86400, 1)
        links.append(link)

    by_load = sorted(links, key=lambda x: (x["util_pct"] is None, -(x["util_pct"] or 0), -x["p95_bps"]))
    forecast = sorted((x for x in links if x["days_left"] is not None
                       and x["days_left"] <= FORECAST_HORIZON_DAYS), key=lambda x: x["days_left"])
    return {
        "total": len(links), "busy_threshold_pct": LINK_BUSY_PCT,
        "top": by_load[:TOP_N],
        "busy": [x for x in by_load if (x["util_pct"] or 0) >= LINK_BUSY_PCT],
        "forecast": forecast[:TOP_N], "degraded": None,
    }


async def link_capacity(cli, start: int, end: int, groupids: list[str] | None = None) -> dict:
    """Per-interface P95 utilisation (hourly trend averages — trend granularity
    is the ceiling; history.get would be finer but far heavier), Top-N busiest,
    links ≥ busy threshold, and time-until-full forecast."""
    return await _guard("links", _link_capacity(cli, start, end, groupids), empty_links)


# ───────────────────────────── problem stats ─────────────────────────────


def empty_problems(degraded: str | None = None) -> dict:
    return {"total": 0, "resolved": 0, "acknowledged": 0, "open": 0,
            "mtta_s": None, "mttr_s": None,
            "severity": [{"severity": n, "count": 0} for n in SEVERITY_NAMES],
            "top_triggers": [], "top_hosts": [], "degraded": degraded}


def problem_stats(events: list[dict], recovery_clock: dict[str, int]) -> dict:
    """Pure aggregation of problem events (value=1). ``recovery_clock`` maps
    r_eventid → clock of its OK event."""
    out = empty_problems()
    tta: list[int] = []
    ttr: list[int] = []
    triggers: dict[str, dict] = {}
    hosts: dict[str, dict] = {}
    for ev in events:
        clock = int(ev.get("clock", 0))
        sev = int(ev.get("severity", 0) or 0)
        out["severity"][min(max(sev, 0), 5)]["count"] += 1
        acks = [int(a["clock"]) for a in ev.get("acknowledges") or []
                if int(a.get("action", 0)) & 2]
        if acks:
            out["acknowledged"] += 1
            tta.append(min(acks) - clock)
        r_clock = recovery_clock.get(str(ev.get("r_eventid") or "0"))
        if r_clock:
            out["resolved"] += 1
            ttr.append(r_clock - clock)
        tid = str(ev.get("objectid"))
        t = triggers.setdefault(tid, {"triggerid": tid, "name": ev.get("name", ""),
                                      "severity": SEVERITY_NAMES[min(max(sev, 0), 5)], "count": 0})
        t["count"] += 1
        for h in ev.get("hosts") or []:
            hh = hosts.setdefault(str(h.get("hostid")), {"hostid": str(h.get("hostid")),
                                                          "host": h.get("name", ""), "count": 0})
            hh["count"] += 1
    out["total"] = len(events)
    out["open"] = out["total"] - out["resolved"]
    out["mtta_s"] = round(sum(tta) / len(tta)) if tta else None
    out["mttr_s"] = round(sum(ttr) / len(ttr)) if ttr else None
    out["top_triggers"] = sorted(triggers.values(), key=lambda x: -x["count"])[:TOP_N]
    out["top_hosts"] = sorted(hosts.values(), key=lambda x: -x["count"])[:TOP_N]
    return out


async def _problems(cli, start: int, end: int, groupids: list[str] | None) -> dict:
    events = await cli.call("event.get", {
        "output": ["eventid", "clock", "r_eventid", "objectid", "name", "severity"],
        "source": 0, "object": 0, "value": 1,
        "time_from": start, "time_till": end,
        "selectHosts": ["hostid", "name"],
        "select_acknowledges": ["clock", "action"],
        "sortfield": ["clock"], "sortorder": "ASC",
        "limit": 20000,  # ponytail: hard cap; paginate by clock if a month exceeds it
        **_scope(groupids),
    }) or []
    r_ids = [str(e["r_eventid"]) for e in events if str(e.get("r_eventid") or "0") != "0"]
    rec: dict[str, int] = {}
    for chunk in _chunks(r_ids):
        for r in await cli.call("event.get", {"output": ["eventid", "clock"], "eventids": chunk}) or []:
            rec[str(r["eventid"])] = int(r["clock"])
    return problem_stats(events, rec)


async def problems(cli, start: int, end: int, groupids: list[str] | None = None) -> dict:
    """Problem events opened in the window: count, MTTA (first ack), MTTR
    (recovery event), severity mix, top triggers, top hosts."""
    return await _guard("problems", _problems(cli, start, end, groupids), empty_problems)


# ───────────────────────────── availability ─────────────────────────────


def empty_availability(degraded: str | None = None) -> dict:
    return {"hosts": 0, "avg_pct": None, "worst": [], "degraded": degraded}


async def _availability(cli, start: int, end: int, groupids: list[str] | None) -> dict:
    items = await cli.call("item.get", {
        "output": ["itemid", "hostid"], "selectHosts": ["hostid", "name"],
        "filter": {"key_": "icmpping"}, "monitored": True, **_scope(groupids),
    }) or []
    names = {str(it["itemid"]): (it.get("hosts") or [{}])[0].get("name", it.get("hostid")) for it in items}
    acc: dict[str, list[float]] = {}  # itemid → [up_weighted, samples]
    for r in await _trends(cli, list(names), start, end, ["value_avg", "num"]):
        a = acc.setdefault(str(r["itemid"]), [0.0, 0.0])
        n = float(r.get("num") or 1)
        a[0] += float(r["value_avg"]) * n
        a[1] += n
    rows = [{"host": names[i], "availability_pct": round(a[0] / a[1] * 100, 3)}
            for i, a in acc.items() if a[1] > 0]
    rows.sort(key=lambda x: x["availability_pct"])
    avg = round(sum(r["availability_pct"] for r in rows) / len(rows), 3) if rows else None
    return {"hosts": len(rows), "avg_pct": avg,
            "worst": [r for r in rows if r["availability_pct"] < 100][:TOP_N], "degraded": None}


async def availability(cli, start: int, end: int, groupids: list[str] | None = None) -> dict:
    """ICMP reachability per host from the ``icmpping`` item's trends (the
    hourly average of a 0/1 item is the up fraction)."""
    return await _guard("availability", _availability(cli, start, end, groupids), empty_availability)


# ───────────────────────────── SLA (service + sla API) ─────────────────────────────


def empty_sla(degraded: str | None = None) -> dict:
    return {"slas": [], "degraded": degraded}


def sli_rollup(getsli: dict, service_names: dict[str, str], slo: float | None) -> list[dict]:
    """Collapse sla.getsli's [period][service] matrix into one row per service
    over the whole window."""
    sids = [str(s) for s in getsli.get("serviceids") or []]
    rows = []
    for col, sid in enumerate(sids):
        up = down = 0
        excluded: list[dict] = []
        for period in getsli.get("sli") or []:
            if col >= len(period):
                continue
            cell = period[col] or {}
            up += int(cell.get("uptime", 0))
            down += int(cell.get("downtime", 0))
            excluded += cell.get("excluded_downtimes") or []
        sli = round(up / (up + down) * 100, 4) if up + down else None
        rows.append({"serviceid": sid, "name": service_names.get(sid, sid),
                     "sli": sli, "uptime_s": up, "downtime_s": down,
                     "excluded_downtimes": excluded,
                     "slo_met": None if sli is None or slo is None else sli >= slo})
    return rows


# sla.period: 0 daily, 1 weekly, 2 monthly, 3 quarterly, 4 annually (upper bounds).
_SLA_PERIOD_S = {0: 86400, 1: 7 * 86400, 2: 31 * 86400, 3: 92 * 86400, 4: 366 * 86400}


def sla_periods(period: Any, start: int, end: int) -> int:
    """How many SLA periods cover [start, end]. sla.getsli defaults to 20 when
    `periods` is omitted, which silently cut e.g. a 30-day daily report to 20
    days; the API caps it at 100."""
    try:
        span = _SLA_PERIOD_S.get(int(period), 86400)
    except (TypeError, ValueError):
        span = 86400
    # +1: the window rarely starts on a period boundary.
    return max(1, min(100, -(-(end - start) // span) + 1))


async def _sla(cli, start: int, end: int, slaid: str | None) -> dict:
    params: dict[str, Any] = {"output": ["slaid", "name", "slo", "period", "status"]}
    if slaid:
        params["slaids"] = [slaid]
    out = []
    for s in await cli.call("sla.get", params) or []:
        res = await cli.call("sla.getsli", {
            "slaid": s["slaid"], "period_from": start, "period_to": end,
            "periods": sla_periods(s.get("period"), start, end),
        }) or {}
        sids = [str(x) for x in res.get("serviceids") or []]
        names = {}
        if sids:
            names = {str(r["serviceid"]): r.get("name", "") for r in
                     await cli.call("service.get", {"output": ["serviceid", "name"], "serviceids": sids}) or []}
        slo = float(s["slo"]) if s.get("slo") not in (None, "") else None
        out.append({"slaid": str(s["slaid"]), "name": s.get("name", ""), "slo": slo,
                    "periods": res.get("periods") or [],
                    "services": sli_rollup(res, names, slo)})
    return {"slas": out, "degraded": None}


async def sla(cli, start: int, end: int, slaid: str | None = None) -> dict:
    """Per-service SLI, downtime and excluded downtimes for one SLA (or all)."""
    return await _guard("sla", _sla(cli, start, end, slaid), empty_sla)
