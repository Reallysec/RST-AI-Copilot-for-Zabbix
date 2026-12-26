# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Build Zabbix frontend deep-links from a generated JSON-RPC call.

Far simpler than the old Kibana Discover link builder: we resolve the selected
host group to a groupid and point the user at the matching Zabbix UI page
(Problems / Latest data / Hosts) filtered by that group.
"""

from __future__ import annotations

import os
from urllib.parse import urlparse

from .zabbix_client import resolve_group_ids


class HostGroupNotFound(Exception):
    """Raised when the selected host group can't be resolved to an id."""


def _zabbix_base() -> str:
    """Internal Zabbix frontend base URL (no trailing slash, no api path)."""
    api = os.environ.get("ZABBIX_URL", "http://localhost:8080/api_jsonrpc.php")
    return api.rstrip("/").removesuffix("/api_jsonrpc.php").rstrip("/")


def public_zabbix_url(request_origin: str | None = None) -> str:
    """Browser-reachable Zabbix base URL.

    Priority: ZABBIX_PUBLIC_URL env → derive from caller Origin (host:8080) →
    internal ZABBIX_URL base.
    """
    pub = os.environ.get("ZABBIX_PUBLIC_URL", "").strip()
    if pub:
        return pub.rstrip("/")
    if request_origin:
        try:
            p = urlparse(request_origin)
            if p.hostname:
                return f"{p.scheme or 'http'}://{p.hostname}:8080"
        except Exception:
            pass
    return _zabbix_base()


# JSON-RPC method → Zabbix UI action.
_METHOD_ACTION = {
    "problem.get": "problem.view",
    "event.get": "problem.view",
    "trigger.get": "problem.view",
    "item.get": "latest.view",
    "history.get": "latest.view",
    "trend.get": "latest.view",
    "host.get": "host.view",
    "service.get": "service.list",
}


async def build_zabbix_link(
    index: str, dsl: dict, *, request_origin: str | None = None
) -> dict:
    """Resolve the host group + pick the matching UI page → return a deep link."""
    group_ids = await resolve_group_ids(index)
    if not group_ids:
        raise HostGroupNotFound(
            f"在 Zabbix 中找不到主机组 '{index}'。请确认主机组名称是否正确。"
        )
    method = (dsl or {}).get("method", "problem.get")
    action = _METHOD_ACTION.get(method, "problem.view")
    base = public_zabbix_url(request_origin)
    parts = [f"action={action}", "filter_set=1"]
    for i, gid in enumerate(group_ids):
        parts.append(f"filter_groupids%5B{i}%5D={gid}")
    url = f"{base}/zabbix.php?" + "&".join(parts)
    return {
        "url": url,
        "hostgroup_id": group_ids[0],
        "groupids": group_ids,
        "action": action,
    }
