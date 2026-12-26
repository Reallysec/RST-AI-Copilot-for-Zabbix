# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Baseline run orchestration: snapshot Zabbix once → evaluate every rule on
every host (pure, see rules.py) → store results + run summary with scores.

Score = pass / (pass + fail) × 100; error and manual_review stay out of the
denominator, and no evaluable rule gives None ("not assessed"), never 100 —
same reasoning as the Elastic version: 100 for a host nothing was checked on
is the most misleading number the page could show.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from .. import index_whitelist, zabbix_client
from . import rules as rules_mod, store
from . import eol as eol_mod
from .eol import detect_vendor

logger = logging.getLogger("rst.baseline.engine")

_CHUNK = 200  # hostids per item/trigger call
RUN_LOCK = asyncio.Lock()
_SNMP_IFACE = "2"
_NETWORK_TYPE_RE = re.compile(r"(?i)switch|router|firewall|gateway|wlc|access point|交换|路由|防火墙|网关")


def new_run_id() -> str:
    return f"run-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}"


def device_class(host: dict[str, Any], sysdescr: str) -> str:
    """network | server. ponytail: heuristic (SNMP interface / inventory type /
    recognised network vendor); a printer or UPS on SNMP lands in "network".
    Add an explicit host-group or tag mapping when that misfiles real devices."""
    inv = zabbix_client.host_inventory(host)
    if any(str(i.get("type")) == _SNMP_IFACE for i in host.get("interfaces") or []):
        return "network"
    if _NETWORK_TYPE_RE.search(f"{inv.get('type') or ''} {inv.get('type_full') or ''}"):
        return "network"
    if sysdescr and detect_vendor(sysdescr):
        return "network"
    return "server"


async def fetch_snapshot(hostids: list[str] | None = None) -> list[dict[str, Any]]:
    """One pass over Zabbix: hosts + their items, LLD rules, triggers, sysDescr."""
    cli = zabbix_client.get_client()
    hosts = await zabbix_client.get_hosts_with_inventory(hostids)
    if index_whitelist.get().is_active():  # runs only ever score allowed hosts
        ok = set(await index_whitelist.allowed_hostids([str(h["hostid"]) for h in hosts]))
        hosts = [h for h in hosts if str(h["hostid"]) in ok]
    ids = [h["hostid"] for h in hosts]
    per: dict[str, dict[str, list]] = {i: {"items": [], "lld": [], "triggers": []} for i in ids}
    sysdescr: dict[str, str] = {}
    for n in range(0, len(ids), _CHUNK):
        chunk = ids[n:n + _CHUNK]
        items = await cli.call("item.get", {
            "output": ["hostid", "key_", "state", "lastclock"], "hostids": chunk,
            "filter": {"status": 0},
        })
        lld = await cli.call("discoveryrule.get", {
            "output": ["hostid", "key_", "state", "error"], "hostids": chunk, "filter": {"status": 0},
        })
        triggers = await cli.call("trigger.get", {
            "output": ["triggerid", "description", "status"], "hostids": chunk,
            "selectHosts": ["hostid"], "selectDependencies": ["triggerid"],
        })
        sysdescr.update(await zabbix_client.get_sysdescr(chunk))
        for it in items or []:
            per.get(it.get("hostid"), {}).get("items", []).append(it)
        for r in lld or []:
            per.get(r.get("hostid"), {}).get("lld", []).append(r)
        for t in triggers or []:
            for h in t.get("hosts") or []:
                per.get(h.get("hostid"), {}).get("triggers", []).append(t)

    # Duplicate = another monitored host with the same main interface address.
    by_addr: dict[str, list[str]] = {}
    for h in hosts:
        for i in h.get("interfaces") or []:
            addr = (i.get("ip") or i.get("dns") or "").strip()
            if str(i.get("main")) == "1" and addr and not addr.startswith("127."):
                by_addr.setdefault(addr, []).append(h["hostid"])
    names = {h["hostid"]: h.get("name") or h.get("host") for h in hosts}
    dups_of: dict[str, set[str]] = {}
    for hids in by_addr.values():
        for hid in hids:
            dups_of.setdefault(hid, set()).update(o for o in hids if o != hid)

    snap = []
    for h in hosts:
        hid = h["hostid"]
        dups = dups_of.get(hid, set())
        sd = sysdescr.get(hid, "")
        snap.append({
            "hostid": hid, "host": names[hid],
            "inventory": zabbix_client.host_inventory(h),
            "inventory_mode": h.get("inventory_mode"),
            "templates": h.get("parentTemplates") or [],
            "interfaces": h.get("interfaces") or [],
            "groups": [g.get("name") for g in h.get("hostgroups") or []],
            "sysdescr": sd,
            "device_class": device_class(h, sd),
            "duplicates": sorted(names[o] for o in dups),
            **per[hid],
        })
    return snap


def _score(p: int, f: int) -> float | None:
    return round(p / (p + f) * 100, 1) if p + f else None


async def run_baseline(run_id: str | None = None, hostids: list[str] | None = None,
                       trigger: str = "manual", now: float | None = None,
                       snapshot: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Run one baseline pass. `now`/`snapshot` are injectable for tests."""
    async with RUN_LOCK:  # a manual run and the scheduled one must not overlap
        return await _run(run_id, hostids, trigger, now, snapshot)


async def _run(run_id, hostids, trigger, now, snapshot) -> dict[str, Any]:
    run_id = run_id or new_run_id()
    now = time.time() if now is None else now
    started = datetime.fromtimestamp(now, timezone.utc).isoformat()
    env = {"now": now, "today": rules_mod.today_from(now)}
    rules = await store.enabled_rules()
    hosts = snapshot if snapshot is not None else await fetch_snapshot(hostids)

    counts = {rules_mod.PASS: 0, rules_mod.FAIL: 0, rules_mod.ERROR: 0, rules_mod.MANUAL: 0}
    eol_rows: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    for host in hosts:
        for rule in rules:
            try:
                out = rules_mod.evaluate(rule, host, env)
            except Exception as e:  # noqa: BLE001 — one bad rule/host must not abort the run
                logger.warning("baseline_rule_eval_failed",
                               extra={"rule_id": rule.get("rule_id"), "host": host.get("host"), "error": str(e)})
                out = (rules_mod.ERROR, f"error: {str(e)[:120]}")
            if out is None:
                continue
            verdict, actual = out
            counts[verdict] = counts.get(verdict, 0) + 1
            results.append({
                "run_id": run_id, "rule_id": rule["rule_id"], "hostid": host["hostid"],
                "host": host["host"], "device_class": host["device_class"],
                "title": rule.get("title", ""), "category": rule.get("category", ""),
                "severity": rule.get("severity", "medium"), "verdict": verdict, "actual": actual,
                "remediation": rule.get("remediation", "") if verdict in (rules_mod.FAIL, rules_mod.MANUAL) else "",
                "checked_at": started,
            })
            if rule.get("check") == "eol":
                # The page shows the parsed device and flags catalog entries nobody has
                # checked against the vendor notice yet (verified=false in the catalog).
                _, _, detail = eol_mod.judge(host["inventory"], host.get("sysdescr") or "", env["today"])
                eol_rows.append({"hostid": host["hostid"], "host": host["host"], "verdict": verdict, "actual": actual,
                                 "device": detail["device"],
                                 "unverified": any(not m["verified"] for m in detail["matches"])})

    eol_counts = {v: sum(1 for r in eol_rows if r["verdict"] == v)
                  for v in (rules_mod.PASS, rules_mod.FAIL, rules_mod.MANUAL, rules_mod.ERROR)}
    summary = {
        "run_id": run_id,
        "trigger": trigger,
        "rule_count": len(rules),
        "host_count": len(hosts),
        "pass": counts[rules_mod.PASS],
        "fail": counts[rules_mod.FAIL],
        "error": counts[rules_mod.ERROR],
        "manual_review": counts[rules_mod.MANUAL],
        "score": _score(counts[rules_mod.PASS], counts[rules_mod.FAIL]),
        "eol": {"counts": eol_counts,
                "hosts": [r for r in eol_rows if r["verdict"] != rules_mod.PASS][:200]},
        "started_at": started,
        "finished_at": datetime.now(timezone.utc).isoformat(),
    }
    await store.write_run(summary, results)
    logger.info("baseline_run_done", extra={k: summary[k] for k in
                                             ("run_id", "host_count", "rule_count", "pass", "fail", "score")})
    return summary
