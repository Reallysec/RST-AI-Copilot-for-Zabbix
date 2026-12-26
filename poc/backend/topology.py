# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Network topology graph + downstream impact (blast radius).

Edges come from three Zabbix sources:
  * ``map``        — host↔host links drawn on Zabbix maps (map.get)
  * ``lldp``/``cdp`` — neighbour items whose last value names another known host
  * ``dependency`` — trigger dependencies: host A's trigger depends on host B's
                     → B is upstream of A (directed B → A)

Map and LLDP/CDP links are physical and undirected; dependencies are directed.
``fetch_graph`` does the RPC; ``build_graph`` and ``impact`` are pure so the
algorithm is testable without Zabbix.
"""

from __future__ import annotations

import os
from collections import deque
from typing import Any

from . import index_whitelist
from .zabbix_client import resolve_group_ids


def _norm(name: str) -> str:
    """Neighbour names arrive as FQDN / mixed case; match on the short name."""
    return (name or "").strip().lower().split(".")[0]


async def fetch_graph(cli, group: str | None = None) -> dict:
    scope: dict[str, Any] = {}
    if group:
        gids = await resolve_group_ids(group)
        if not gids:
            raise LookupError(group)
        scope["groupids"] = gids
    else:
        # RST_INDEX_WHITELIST: the whole-estate graph is only the allowed
        # groups' hosts. Edges, deps and impact only ever join known nodes.
        gids = await index_whitelist.allowed_groupids()
        if gids is not None:
            scope["groupids"] = gids
    hosts = await cli.call("host.get", {
        "output": ["hostid", "host", "name", "status"],
        "selectInterfaces": ["ip", "main"], **scope,
    }) or []
    hostids = [h["hostid"] for h in hosts]
    if not hostids:
        return build_graph([], [], [], [])
    maps = await cli.call("map.get", {
        "output": ["sysmapid", "name"],
        "selectSelements": ["selementid", "elementtype", "elements"],
        "selectLinks": ["selementid1", "selementid2"],
    }) or []
    # ponytail: name-match heuristic; any character item under lldp/cdp whose
    # value equals a known host name is a neighbour. Unmatched neighbours (not
    # in Zabbix) are dropped — add them as external nodes if the UI wants them.
    # One call per word: array values in `search` are not accepted by every
    # supported Zabbix version (6.0 takes a single string per field).
    nbr_items = []
    for word in ("lldp", "cdp"):
        nbr_items += await cli.call("item.get", {
            "output": ["itemid", "hostid", "key_", "lastvalue", "value_type"],
            "hostids": hostids, "search": {"key_": word}, "monitored": True,
        }) or []
    triggers = await cli.call("trigger.get", {
        "output": ["triggerid"], "hostids": hostids,
        "selectHosts": ["hostid"], "selectDependencies": ["triggerid"],
    }) or []
    dep_ids = sorted({d["triggerid"] for t in triggers for d in t.get("dependencies") or []})
    dep_hosts: dict[str, list[str]] = {}
    if dep_ids:
        for t in await cli.call("trigger.get", {
            "output": ["triggerid"], "triggerids": dep_ids, "selectHosts": ["hostid"],
        }) or []:
            dep_hosts[t["triggerid"]] = [h["hostid"] for h in t.get("hosts") or []]
    deps = [(up, h["hostid"])
            for t in triggers for d in t.get("dependencies") or []
            for up in dep_hosts.get(d["triggerid"], []) for h in t.get("hosts") or []]
    return build_graph(hosts, maps, nbr_items, deps)


def build_graph(hosts: list[dict], maps: list[dict], nbr_items: list[dict],
                deps: list[tuple[str, str]]) -> dict:
    """Pure: assemble nodes + de-duplicated edges between known hosts."""
    nodes = {}
    by_name: dict[str, str] = {}
    for h in hosts:
        ip = next((i.get("ip") for i in h.get("interfaces") or [] if str(i.get("main")) == "1"), None)
        nodes[str(h["hostid"])] = {"id": str(h["hostid"]), "name": h.get("name") or h.get("host"),
                                   "ip": ip, "enabled": str(h.get("status", "0")) == "0"}
        for n in (h.get("host"), h.get("name")):
            if n:
                by_name[_norm(n)] = str(h["hostid"])

    edges: dict[tuple, dict] = {}

    def add(a: str, b: str, kind: str, directed: bool, via: str = "") -> None:
        if a == b or a not in nodes or b not in nodes:
            return
        key = (a, b, kind) if directed else (*sorted((a, b)), kind)
        e = edges.setdefault(key, {"source": key[0], "target": key[1], "kind": kind,
                                   "directed": directed, "via": []})
        if via and via not in e["via"]:
            e["via"].append(via)

    for m in maps:
        sel_host = {}
        for s in m.get("selements") or []:
            if str(s.get("elementtype")) == "0" and s.get("elements"):
                sel_host[str(s["selementid"])] = str(s["elements"][0].get("hostid"))
        for ln in m.get("links") or []:
            a, b = sel_host.get(str(ln.get("selementid1"))), sel_host.get(str(ln.get("selementid2")))
            if a and b:
                add(a, b, "map", False, m.get("name", ""))

    for it in nbr_items:
        if str(it.get("value_type")) not in ("1", "4"):  # character / text
            continue
        peer = by_name.get(_norm(it.get("lastvalue", "")))
        if peer:
            kind = "cdp" if "cdp" in (it.get("key_") or "").lower() else "lldp"
            add(str(it["hostid"]), peer, kind, False, it.get("key_", ""))

    for up, down in deps:
        add(str(up), str(down), "dependency", True)

    return {"nodes": list(nodes.values()), "edges": list(edges.values())}


def _roots(nodes: dict[str, dict]) -> set[str]:
    raw = {r.strip() for r in os.environ.get("RST_TOPOLOGY_ROOTS", "").split(",") if r.strip()}
    return {nid for nid, n in nodes.items() if nid in raw or (n.get("name") or "") in raw}


def impact(graph: dict, hostid: str, roots: set[str] | None = None) -> dict:
    """Hosts that lose service when ``hostid`` goes down.

    1. Physical cut: in ``hostid``'s connected component (map/LLDP/CDP links),
       remove it; every piece that no longer reaches a root is cut off. Roots
       come from ``roots`` / RST_TOPOLOGY_ROOTS (core devices); without any in
       the component, the largest remaining piece is taken as "the network".
    2. Dependencies: everything downstream (trigger dependencies) of the host
       and of the cut-off hosts. A host reachable both ways is labelled
       "dependency" (the stated relation), never by which piece survived.
    """
    nodes = {n["id"]: n for n in graph["nodes"]}
    if hostid not in nodes:
        raise KeyError(hostid)
    roots = _roots(nodes) if roots is None else roots
    phys: dict[str, set[str]] = {n: set() for n in nodes}
    down: dict[str, set[str]] = {n: set() for n in nodes}
    for e in graph["edges"]:
        if e["directed"]:
            down[e["source"]].add(e["target"])
        else:
            phys[e["source"]].add(e["target"])
            phys[e["target"]].add(e["source"])

    def component(start: str, removed: str | None) -> set[str]:
        seen, q = {start}, deque([start])
        while q:
            for nb in phys[q.popleft()]:
                if nb != removed and nb not in seen:
                    seen.add(nb)
                    q.append(nb)
        return seen

    def downstream(starts) -> None:
        q = deque(starts)
        while q:
            for nb in down[q.popleft()]:
                if nb != hostid and nb not in via:
                    via[nb] = "dependency"
                    q.append(nb)

    # A declared trigger dependency on the failed host is the stronger, stated
    # basis: label it first so a host both cut off and dependent always reads
    # "dependency" (on a star without roots the link-cut guess picks an
    # arbitrary leaf as "the network", which used to split the basis).
    via: dict[str, str] = {}
    downstream([hostid])
    rest = component(hostid, None) - {hostid}
    pieces: list[set[str]] = []
    while rest:
        p = component(next(iter(rest)), hostid)
        pieces.append(p)
        rest -= p
    if pieces:
        if hostid in roots or any(p & roots for p in pieces):
            # Roots known: only pieces still holding one survive (none, if the
            # failed host was the sole root — the core going down cuts all).
            main = [p for p in pieces if p & roots]
        else:
            # Tie on size → lowest min(id) string, just so the answer is deterministic.
            main = [min(pieces, key=lambda p: (-len(p), min(p)))]
        for p in pieces:
            if not any(p is m for m in main):
                for n in p:
                    via.setdefault(n, "link")

    downstream([n for n, v in via.items() if v == "link"])

    impacted = [{"hostid": n, "name": nodes[n]["name"], "via": v} for n, v in sorted(via.items())]
    return {"hostid": hostid, "name": nodes[hostid]["name"], "count": len(impacted),
            "impacted": impacted, "roots": sorted(roots & set(nodes))}
