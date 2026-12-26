# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Alert-storm correlation / root-cause for concurrent Zabbix problems.

A core switch going down makes every host behind it unreachable at once: one
fault, hundreds of problems. This module collapses such a storm into one
incident, names the likely root device and states the blast radius.

Hosts with problems are the graph nodes. Two hosts are joined into one incident
when their first problems fall inside the correlation window AND one of:

  * dependency — a trigger on host A depends on a trigger on host B
                 (Zabbix trigger dependencies; B is upstream of A);
  * lldp       — LLDP/CDP neighbour items on one host name the other;
  * group      — no topology links them, but a burst of >= storm_min_hosts
                 hosts in one host group started within the window.

Root pick, by the strongest basis present in the incident:
  dependency → the upstream-most host with the most (transitive) dependents;
  lldp       → the best-connected host (hub), earliest first problem on ties;
  group      → the host whose problem started first, higher severity on ties.

``correlate()`` is pure (unit-tested with synthetic storms); ``fetch_context()``
pulls the topology from Zabbix; ``correlate_events()`` = both, best-effort.
"""

from __future__ import annotations

import logging
import os
from collections import defaultdict, deque
from typing import Any

from . import index_whitelist
from .zabbix_client import get_client, host_groups_of, severity_int, severity_name

logger = logging.getLogger("rst.correlation")

_CONFIDENCE = {"dependency": 0.9, "lldp": 0.7, "group": 0.4}
_MAX_DEP_HOPS = 5  # trigger-dependency levels walked upward (Zabbix itself allows deeper chains)
# Item keys whose value is a neighbour's name (lldpRemSysName, cdpCacheDeviceId,
# lldp.rem.sysname[...] …). Only used for "at risk" neighbours; matching a known
# host name is the real filter.
_NEIGHBOUR_KEY_HINTS = ("sysname", "deviceid", "device.id", "neighbor", "neighbour", "rem.name")


def _env_int(name: str, default: int) -> int:
    try:
        v = int(os.environ.get(name, "").strip())
        return v if v > 0 else default
    except (TypeError, ValueError):
        return default


def window_seconds() -> int:
    return _env_int("RST_CORRELATION_WINDOW_S", 600)


def storm_min_hosts() -> int:
    return _env_int("RST_CORRELATION_STORM_MIN_HOSTS", 5)


def _short(name: Any) -> str:
    """Lower-cased, domain-stripped name — LLDP sysName is often an FQDN."""
    return str(name or "").strip().lower().split(".")[0]


def event_fields(e: dict[str, Any]) -> dict[str, Any]:
    """Flatten an event.get / problem row (optionally wrapped as {_id,_source})."""
    src = e.get("_source") if isinstance(e.get("_source"), dict) else e
    hosts = src.get("hosts") if isinstance(src.get("hosts"), list) else []
    h0 = hosts[0] if hosts and isinstance(hosts[0], dict) else {}
    try:
        clock = int(src.get("clock") or 0)
    except (TypeError, ValueError):
        clock = 0
    host = str(h0.get("name") or src.get("_host") or src.get("host") or "")
    return {
        "eventid": str(src.get("eventid") or e.get("_id") or ""),
        "triggerid": str(src.get("objectid") or src.get("triggerid") or ""),
        "name": str(src.get("name") or ""),
        "severity": severity_int(src.get("severity")),
        "clock": clock,
        "hostid": str(h0.get("hostid") or src.get("hostid") or ""),
        "host": host,
        # event.get with r_eventid: "0" = not recovered yet. Absent = unknown, treated as closed.
        "open": str(src.get("r_eventid", "")) == "0",
    }


class _DSU:
    def __init__(self, keys) -> None:
        self.p = {k: k for k in keys}

    def find(self, k):
        while self.p[k] != k:
            self.p[k] = self.p[self.p[k]]
            k = self.p[k]
        return k

    def union(self, a, b) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


def correlate(
    events: list[dict[str, Any]],
    *,
    trigger_deps: dict[str, list[str]] | None = None,
    trigger_hosts: dict[str, dict[str, str]] | None = None,
    neighbours: dict[str, list[str]] | None = None,
    host_info: dict[str, dict[str, Any]] | None = None,
    window_s: int | None = None,
    min_storm_hosts: int | None = None,
) -> list[dict[str, Any]]:
    """Group problems into multi-host incidents. Returns incidents, biggest first.

    trigger_deps:  triggerid → master triggerids (trigger.get selectDependencies)
    trigger_hosts: triggerid → {"hostid","name"} for triggers not in ``events``
    neighbours:    hostid → neighbour names seen in its LLDP/CDP items
    host_info:     hostid → {"host": technical name, "groups": [names]}
    """
    trigger_deps = trigger_deps or {}
    trigger_hosts = trigger_hosts or {}
    neighbours = neighbours or {}
    host_info = host_info or {}
    window = window_s or window_seconds()
    storm_min = min_storm_hosts or storm_min_hosts()

    # ── nodes = hosts with problems ──
    nodes: dict[str, dict[str, Any]] = {}
    trig_node: dict[str, str] = {}
    trig_clock: dict[str, int] = {}
    for raw in events:
        ev = event_fields(raw)
        key = ev["hostid"] or ev["host"]
        if not key:
            continue
        n = nodes.setdefault(key, {
            "hostid": ev["hostid"], "host": ev["host"], "first_clock": ev["clock"],
            "last_clock": ev["clock"], "severity": 0, "events": [], "problems": [], "clocks": [],
            "open_since": None,
        })
        if ev["open"]:
            n["open_since"] = min(n["open_since"] or ev["clock"], ev["clock"])
        n["clocks"].append(ev["clock"])
        n["first_clock"] = min(n["first_clock"], ev["clock"])
        n["last_clock"] = max(n["last_clock"], ev["clock"])
        n["severity"] = max(n["severity"], ev["severity"])
        n["events"].append(ev["eventid"])
        if ev["name"] and ev["name"] not in n["problems"]:
            n["problems"].append(ev["name"])
        if ev["triggerid"]:
            trig_node[ev["triggerid"]] = key
            trig_clock[ev["triggerid"]] = min(trig_clock.get(ev["triggerid"], ev["clock"]), ev["clock"])
    if len(nodes) < 2:
        return []

    def under_open(child: str, master: str) -> bool:
        # A degrading link keeps producing symptoms: anything that starts on a dependent
        # host while the master's problem is still open belongs to it, however late.
        since = nodes[master]["open_since"]
        return since is not None and any(c >= since for c in nodes[child]["clocks"])

    def near(a: str, b: str) -> bool:
        # Any pair of the two hosts' problems, not just their first ones: an older
        # unrelated problem on the core switch must not hide the storm.
        # ponytail: O(events_a * events_b) per edge; batches are capped (max_alerts).
        return any(abs(x - y) <= window for x in nodes[a]["clocks"] for y in nodes[b]["clocks"])

    # name lookup for LLDP matching: display name + technical name
    by_name: dict[str, str] = {}
    for key, n in nodes.items():
        for nm in (n["host"], (host_info.get(n["hostid"]) or {}).get("host")):
            if nm:
                by_name.setdefault(_short(nm), key)

    # ── edges ──
    dep_edges: set[tuple[str, str]] = set()  # (child, master)
    for tid, child in trig_node.items():
        # Up the chain to the nearest master that has a problem: a quiet access
        # switch between a server and the failing core must not break the link.
        todo, seen = deque(str(m) for m in trigger_deps.get(tid, [])), {tid}
        while todo:
            mtid = todo.popleft()
            if mtid in seen:
                continue
            seen.add(mtid)
            master = trig_node.get(mtid)
            if master is not None:
                close = abs(trig_clock[tid] - trig_clock[mtid]) <= window or under_open(child, master)
            else:
                th = trigger_hosts.get(mtid) or {}
                master = th.get("hostid") if th.get("hostid") in nodes else None
                close = master is not None and (near(child, master) or under_open(child, master))
            if master is None:
                todo.extend(str(m) for m in trigger_deps.get(mtid, []))
            elif master != child and close:
                dep_edges.add((child, master))
    lldp_edges: set[frozenset] = set()
    for key, n in nodes.items():
        for nb in neighbours.get(n["hostid"], []):
            other = by_name.get(_short(nb))
            if other and other != key and near(key, other):
                lldp_edges.add(frozenset((key, other)))

    dsu = _DSU(nodes)
    for a, b in dep_edges:
        dsu.union(a, b)
    for e in lldp_edges:
        a, b = tuple(e)
        dsu.union(a, b)

    # ── fallback: host-group burst among hosts topology didn't link ──
    comp_size: dict[str, int] = defaultdict(int)
    for k in nodes:
        comp_size[dsu.find(k)] += 1
    loose = [k for k in nodes if comp_size[dsu.find(k)] == 1]
    group_members: dict[str, list[str]] = defaultdict(list)
    for k in loose:
        for g in (host_info.get(nodes[k]["hostid"]) or {}).get("groups") or []:
            group_members[g].append(k)
    group_linked: set[str] = set()
    # ponytail: biggest group first, a host joins at most one burst; good enough
    # for "same site went dark", not a substitute for real topology.
    for g in sorted(group_members, key=lambda g: -len(group_members[g])):
        members = sorted((k for k in group_members[g] if k not in group_linked),
                         key=lambda k: nodes[k]["first_clock"])
        burst: list[str] = []
        for k in members + [None]:
            if k is not None and burst and nodes[k]["first_clock"] - nodes[burst[0]]["first_clock"] <= window:
                burst.append(k)
                continue
            if len(burst) >= storm_min:
                for b in burst[1:]:
                    dsu.union(burst[0], b)
                group_linked.update(burst)
            burst = [k] if k is not None else []

    # ── components → incidents ──
    comps: dict[str, list[str]] = defaultdict(list)
    for k in nodes:
        comps[dsu.find(k)].append(k)

    incidents: list[dict[str, Any]] = []
    for members in comps.values():
        if len(members) < 2:
            continue
        mset = set(members)
        deps = [(c, m) for c, m in dep_edges if c in mset]
        lldp = [tuple(e) for e in lldp_edges if e <= mset]
        basis = "dependency" if deps else ("lldp" if lldp else "group")
        root = _pick_root(basis, members, nodes, deps, lldp)
        incidents.append(_incident(root, members, nodes, basis, host_info, neighbours, by_name))
    incidents.sort(key=lambda i: (-i["hosts_affected"], i["first_seen"]))
    return incidents


def _pick_root(basis, members, nodes, deps, lldp) -> str:
    def early(k):  # earliest first problem, then worse severity, then name
        return (nodes[k]["first_clock"], -nodes[k]["severity"], nodes[k]["host"])

    if basis == "dependency":
        dependents: dict[str, set[str]] = defaultdict(set)  # master → direct children
        has_master = set()
        for c, m in deps:
            dependents[m].add(c)
            has_master.add(c)

        def reach(k: str) -> int:
            seen, q = {k}, deque([k])
            while q:
                for c in dependents.get(q.popleft(), ()):
                    if c not in seen:
                        seen.add(c)
                        q.append(c)
            return len(seen) - 1

        tops = [k for k in dependents if k not in has_master] or list(dependents)
        return min(tops, key=lambda k: (-reach(k), early(k)))
    if basis == "lldp":
        degree: dict[str, int] = defaultdict(int)
        for a, b in lldp:
            degree[a] += 1
            degree[b] += 1
        return min(degree, key=lambda k: (-degree[k], early(k)))
    return min(members, key=early)


def _incident(root, members, nodes, basis, host_info, neighbours, by_name) -> dict[str, Any]:
    r = nodes[root]
    symptoms = sorted((k for k in members if k != root), key=lambda k: nodes[k]["first_clock"])
    groups = sorted({g for k in members for g in (host_info.get(nodes[k]["hostid"]) or {}).get("groups") or []})
    at_risk = sorted({nb for nb in neighbours.get(r["hostid"], []) if _short(nb) not in by_name})
    max_sev = max(nodes[k]["severity"] for k in members)
    return {
        "incident_id": f"inc-{r['hostid'] or _short(r['host'])}-{r['first_clock']}",
        "basis": basis,
        "confidence": _CONFIDENCE[basis],
        "root": {
            "hostid": r["hostid"], "host": r["host"], "first_clock": r["first_clock"],
            "severity": severity_name(r["severity"]), "problems": r["problems"][:5],
            "eventids": r["events"][:50],
        },
        "hosts_affected": len(members),
        "symptom_hosts": [nodes[k]["host"] or k for k in symptoms][:500],
        "symptom_hostids": [nodes[k]["hostid"] for k in symptoms if nodes[k]["hostid"]][:500],
        "event_count": sum(len(nodes[k]["events"]) for k in members),
        "eventids": [e for k in members for e in nodes[k]["events"]][:2000],
        "first_seen": min(nodes[k]["first_clock"] for k in members),
        "last_seen": max(nodes[k]["last_clock"] for k in members),
        "max_severity": severity_name(max_sev),
        "blast_radius": {
            "hosts": len(members),
            "host_groups": groups,
            "at_risk_neighbours": at_risk[:50],
        },
    }


# ───────────────────────── Zabbix topology fetch ─────────────────────────


async def fetch_context(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Trigger dependencies, LLDP/CDP neighbours and host groups for the hosts
    in ``events``. Each part is best-effort: a failing call just drops that
    evidence (e.g. a read-only API user without template rights)."""
    evs = [event_fields(e) for e in events]
    hostids = sorted({e["hostid"] for e in evs if e["hostid"]})
    cli = get_client()
    ctx: dict[str, Any] = {"trigger_deps": {}, "trigger_hosts": {}, "neighbours": {}, "host_info": {}}
    wl = index_whitelist.get()

    # Host groups first: with a host-group whitelist active, caller-supplied
    # alerts must not pull topology (groups, LLDP values, deps) for hosts
    # outside it — fail closed if groups can't be read.
    if hostids:
        try:
            for h in await cli.call("host.get", {
                "hostids": hostids, "output": ["hostid", "host", "name"],
                "selectHostGroups": ["name"],
            }) or []:
                groups = host_groups_of(h)
                if wl.is_active():
                    groups = [g for g in groups if wl.is_allowed(g)]
                    if not groups:
                        continue
                ctx["host_info"][str(h.get("hostid"))] = {"host": h.get("host") or "", "groups": groups}
        except Exception as e:  # noqa: BLE001
            logger.warning("correlation_host_groups_failed: %s", e)
    if wl.is_active():
        hostids = sorted(ctx["host_info"])
    allowed = set(hostids)
    tids = sorted({e["triggerid"] for e in evs if e["triggerid"]
                   and (not wl.is_active() or e["hostid"] in allowed)})

    if tids:
        try:
            rows = await cli.call("trigger.get", {
                "triggerids": tids, "output": ["triggerid"],
                "selectDependencies": ["triggerid"], "selectHosts": ["hostid", "name"],
            })
            for r in rows or []:
                tid = str(r.get("triggerid"))
                ctx["trigger_deps"][tid] = [str(d.get("triggerid")) for d in r.get("dependencies") or []]
            # Walk the dependency chain upward: server -> access switch (quiet) -> core switch.
            seen = set(tids)
            masters = sorted({m for v in ctx["trigger_deps"].values() for m in v} - seen)
            for _ in range(_MAX_DEP_HOPS):
                if not masters:
                    break
                seen.update(masters)
                for r in await cli.call("trigger.get", {
                    "triggerids": masters, "output": ["triggerid"],
                    "selectDependencies": ["triggerid"], "selectHosts": ["hostid", "name"],
                }) or []:
                    hs = r.get("hosts") or [{}]
                    hid = str(hs[0].get("hostid") or "")
                    if wl.is_active() and hid not in allowed:
                        continue
                    tid = str(r.get("triggerid"))
                    ctx["trigger_hosts"][tid] = {"hostid": hid, "name": hs[0].get("name") or ""}
                    ctx["trigger_deps"][tid] = [str(d.get("triggerid")) for d in r.get("dependencies") or []]
                masters = sorted({m for t in masters for m in ctx["trigger_deps"].get(t, [])} - seen)
        except Exception as e:  # noqa: BLE001
            logger.warning("correlation_trigger_deps_failed: %s", e)

    if hostids:
        try:
            for word in ("lldp", "cdp"):
                for it in await cli.call("item.get", {
                    "hostids": hostids, "output": ["hostid", "key_", "lastvalue"],
                    "search": {"key_": word}, "monitored": True, "limit": 5000,
                }) or []:
                    val = str(it.get("lastvalue") or "").strip()
                    key = str(it.get("key_") or "").lower()
                    if not val or val.replace(".", "").isdigit():
                        continue
                    if not any(hint in key for hint in _NEIGHBOUR_KEY_HINTS):
                        continue
                    ctx["neighbours"].setdefault(str(it.get("hostid")), []).append(val)
        except Exception as e:  # noqa: BLE001
            logger.warning("correlation_neighbours_failed: %s", e)
    return ctx


async def correlate_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """fetch_context + correlate. Never raises: any failure → no incidents, and
    callers carry on with their uncorrelated behaviour."""
    if os.environ.get("RST_CORRELATION", "1").strip().lower() in ("0", "false", "off", "no"):
        return []
    try:
        ctx = await fetch_context(events)
        return correlate(events, **ctx)
    except Exception as e:  # noqa: BLE001
        logger.warning("correlation_failed: %s", e)
        return []
