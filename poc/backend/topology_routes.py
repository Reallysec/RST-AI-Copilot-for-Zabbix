# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Topology data API: graph + downstream impact + one host's detail. Read-only."""

from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Request

from . import index_whitelist, topology
from .permissions import require
from .api_errors import ApiError, zabbix_error
from .zabbix_client import get_client, host_groups_of, severity_name
from .zabbix_link import public_zabbix_url

router = APIRouter()


async def _graph(group: str | None) -> dict:
    wl = index_whitelist.get()
    if group and not wl.is_allowed(group):
        raise ApiError("index_not_whitelisted", 403, index=group, patterns=wl.patterns())
    try:
        return await topology.fetch_graph(get_client(), group)
    except LookupError as e:
        raise ApiError("host_group_not_found", 404, group=str(e.args[0] if e.args else group)) from e
    except Exception as e:  # noqa: BLE001
        raise zabbix_error(e, context="topology") from e


@router.get("/api/topology", dependencies=[require("view")])
async def topology_graph(group: str | None = None):
    """Nodes (hosts) and edges (map / lldp / cdp links, trigger dependencies)."""
    return await _graph(group)


@router.get("/api/topology/impact", dependencies=[require("view")])
async def topology_impact(hostid: str, group: str | None = None):
    """Downstream blast radius of ``hostid`` within the (optionally group-scoped) graph."""
    graph = await _graph(group)
    try:
        return topology.impact(graph, hostid)
    except KeyError:
        raise ApiError("host_not_in_topology", 404, hostid=hostid)


@router.get("/api/topology/host", dependencies=[require("view")])
async def topology_host(hostid: str, request: Request):
    """Node detail for the topology page: host state, open problems, Zabbix deep links."""
    if not (hostid.isascii() and hostid.isdigit()):
        raise ApiError("hostid_not_numeric")
    cli = get_client()
    try:
        # Outside RST_INDEX_WHITELIST reads exactly like a missing host.
        if not await index_whitelist.host_allowed(hostid):
            raise ApiError("host_not_found", 404, hostid=hostid)
        hosts = await cli.call("host.get", {
            "output": ["hostid", "host", "name", "status", "maintenance_status"],
            "hostids": [hostid], "selectHostGroups": ["name"],
            "selectInterfaces": ["type", "ip", "dns", "port", "available", "main"],
        }) or []
        problems = await cli.call("problem.get", {
            "hostids": [hostid], "output": ["eventid", "name", "severity", "clock", "acknowledged"],
            "sortfield": ["eventid"], "sortorder": "DESC", "limit": 20,
        }) if hosts else []
    except Exception as e:  # noqa: BLE001 — zabbix_error passes ApiError through
        raise zabbix_error(e, context="topology") from e
    if not hosts:
        raise ApiError("host_not_found", 404, hostid=hostid)
    h = hosts[0]
    base = public_zabbix_url(request.headers.get("origin") or request.headers.get("referer"))
    hid = quote(hostid)
    return {
        "host": {"hostid": h.get("hostid"), "host": h.get("host"), "name": h.get("name"),
                 "enabled": str(h.get("status")) == "0",
                 "in_maintenance": str(h.get("maintenance_status")) == "1"},
        "groups": host_groups_of(h),
        "interfaces": h.get("interfaces") or [],
        "problems": [{**p, "severity_name": severity_name(p.get("severity"))} for p in problems or []],
        "links": {
            "problems_url": f"{base}/zabbix.php?action=problem.view&filter_set=1&hostids%5B0%5D={hid}",
            "latest_url": f"{base}/zabbix.php?action=latest.view&filter_set=1&hostids%5B0%5D={hid}",
        },
    }
