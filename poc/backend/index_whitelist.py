# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Index whitelist enforcement.

If `RST_INDEX_WHITELIST` is set (comma-separated patterns, glob-style), any
endpoint that takes an `index` parameter rejects requests for indices outside
the list with HTTP 403.

Examples:
  RST_INDEX_WHITELIST=logs-*,metrics-*,kibana_sample_*
  RST_INDEX_WHITELIST=     (unset/empty → no restriction; dev default)

Customer admin should always set this in production. Without it, any user could
ask the gateway to query e.g. `.security-*` and the gateway would dutifully forward.
"""

import logging
import os
from fnmatch import fnmatch

logger = logging.getLogger("rst.whitelist")


class IndexWhitelist:
    def __init__(self, patterns: list[str]):
        self._patterns = [p.strip() for p in patterns if p.strip()]

    def is_allowed(self, index: str) -> bool:
        if not self._patterns:
            return True
        for p in self._patterns:
            if fnmatch(index, p):
                return True
        return False

    def patterns(self) -> list[str]:
        return list(self._patterns)

    def is_active(self) -> bool:
        return bool(self._patterns)


def from_env() -> IndexWhitelist:
    raw = os.environ.get("RST_INDEX_WHITELIST", "").strip()
    if not raw:
        return IndexWhitelist([])
    return IndexWhitelist(raw.split(","))


_singleton: IndexWhitelist | None = None


def get() -> IndexWhitelist:
    global _singleton
    if _singleton is None:
        _singleton = from_env()
        if _singleton.is_active():
            logger.info(
                "index_whitelist_active",
                extra={"patterns": _singleton.patterns()},
            )
        else:
            logger.warning(
                "index_whitelist_unset — RST_INDEX_WHITELIST is empty. "
                "Gateway accepts queries against any index. OK for dev; set this in production."
            )
    return _singleton


# ── host-group scope helpers (Zabbix) ──
# zabbix_client is imported lazily: it imports this module for resolve_group_ids.

# ponytail: Zabbix has no groupid 0, so ["0"] scopes a call to nothing. Used
# where "no allowed group" must not fall through to the many `if groupids:`
# callers that treat an empty list as "unscoped".
NO_GROUP = ["0"]


async def allowed_groupids() -> list[str] | None:
    """Ids of every allowed host group; None when no whitelist is active."""
    wl = get()
    if not wl.is_active():
        return None
    from . import zabbix_client as zc
    rows = await zc.get_client().call("hostgroup.get", {"output": ["groupid", "name"]}) or []
    return [str(g["groupid"]) for g in rows if wl.is_allowed(g.get("name") or "")] or NO_GROUP


async def allowed_hostids(hostids: list[str]) -> list[str]:
    """``hostids`` minus hosts that sit in no allowed group (all, when inactive)."""
    wl = get()
    if not wl.is_active() or not hostids:
        return list(hostids)
    from . import zabbix_client as zc
    rows = await zc.get_client().call("host.get", {
        "output": ["hostid"], "hostids": list(hostids), "selectHostGroups": ["name"]}) or []
    return [str(h["hostid"]) for h in rows if any(wl.is_allowed(g) for g in zc.host_groups_of(h))]


async def host_allowed(hostid: str | None) -> bool:
    """One host visible under the whitelist. Hostless records are visible only
    without a whitelist (a scoped list can't place them in an allowed group)."""
    if not get().is_active():
        return True
    return bool(hostid) and bool(await allowed_hostids([str(hostid)]))
