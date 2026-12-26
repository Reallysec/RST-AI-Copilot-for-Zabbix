# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Named, read-only probes against the Zabbix server's own health data.

Same constraint as the Elastic version: no generic `call(method, params)` here.
The function list IS the whitelist — every probe hits one hardcoded `*.get`
method, so nothing reached through the check-up page can write to Zabbix.

Every function returns `(data, error)` and never raises. The gateway's API
account often lacks Super admin (hanode.get needs it) or cannot see the
"Zabbix server" host; that is a reportable outcome for one check, not a 500.
"""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx

from .. import index_whitelist, zabbix_client
from ..output_lang import t

logger = logging.getLogger("rst.platform_ops")


def server_host() -> str:
    """Technical name of the host carrying the server's internal zabbix[...] items."""
    return os.environ.get("RST_ZABBIX_SERVER_HOST", "").strip() or "Zabbix server"


def _friendly_error(e: Exception) -> str:
    if isinstance(e, httpx.TimeoutException):
        return t("查询超时，Zabbix 前端/API 可能负载较高", "The query timed out; the Zabbix frontend / API may be under load")
    if isinstance(e, httpx.HTTPError):
        return t("无法连接 Zabbix API", "Cannot reach the Zabbix API")
    text = str(e).lower()
    if "permission" in text or "no permissions" in text or "not authori" in text:
        return t("权限不足：当前 Zabbix API 账号缺少所需权限", "Permission denied: the Zabbix API account lacks the required rights")
    return t(f"探测失败：{str(e)[:200]}", f"Probe failed: {str(e)[:200]}")


async def _call(name: str, method: str, params: Any) -> tuple[Any, str | None]:
    try:
        return await zabbix_client.get_client().call(method, params), None
    except Exception as e:  # noqa: BLE001
        logger.warning("probe_failed", extra={"probe": name, "error": str(e)})
        return None, _friendly_error(e)


async def server_version() -> tuple[str | None, str | None]:
    return await _call("server_version", "apiinfo.version", {})


async def internal_items() -> tuple[list | None, str | None]:
    """All zabbix[...] internal items on the server host (queue, process busy %, caches)."""
    data, err = await _call("internal_items", "item.get", {
        "output": ["itemid", "key_", "lastvalue", "lastclock", "state", "error"],
        "host": server_host(),
        "search": {"key_": "zabbix["},
        "startSearch": True,
        "filter": {"status": 0},
    })
    return (list(data or []) if err is None else None), err


async def ha_nodes() -> tuple[list | None, str | None]:
    data, err = await _call("ha_nodes", "hanode.get", {"output": "extend"})
    return (list(data or []) if err is None else None), err


async def proxies() -> tuple[list | None, str | None]:
    # "extend": 7.0 renamed host→name and added version/compatibility/state;
    # asking for named fields would fail on older servers.
    data, err = await _call("proxies", "proxy.get", {"output": "extend"})
    return (list(data or []) if err is None else None), err


async def item_counts() -> tuple[dict | None, str | None]:
    """{"enabled": n, "unsupported": n, "by_host": {host: n}} for monitored items."""
    total, err = await _call("item_count", "item.get", {
        "countOutput": True, "monitored": True, "filter": {"status": 0},
    })
    if err:
        return None, err
    bad_total, err = await _call("unsupported_count", "item.get", {
        "countOutput": True, "monitored": True, "filter": {"status": 0, "state": 1},
    })
    if err:
        return None, err
    # The listing is capped (it only feeds the top-hosts table); the count above is not.
    # Host names stay inside RST_INDEX_WHITELIST; the platform-wide counts name no host.
    try:
        groupids = await index_whitelist.allowed_groupids()
    except Exception as e:  # noqa: BLE001
        return None, _friendly_error(e)
    unsupported, err = await _call("unsupported_items", "item.get", {
        "output": ["itemid"], "monitored": True, "filter": {"status": 0, "state": 1},
        "selectHosts": ["name"], "limit": 5000, **({} if groupids is None else {"groupids": groupids}),
    })
    if err:
        return None, err
    by_host: dict[str, int] = {}
    for it in unsupported or []:
        for h in it.get("hosts") or []:
            by_host[h.get("name", "?")] = by_host.get(h.get("name", "?"), 0) + 1
    return {
        "enabled": int(total or 0),
        "unsupported": int(bad_total or 0),
        "by_host": by_host,
    }, None
