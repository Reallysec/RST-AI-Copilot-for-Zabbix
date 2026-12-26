# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Zabbix JSON-RPC client — the data backend for the Copilot.

Replaces the original Elasticsearch client. Speaks the Zabbix API
(https://www.zabbix.com/documentation/current/en/manual/api) over HTTP
JSON-RPC. Authentication uses a long-lived API token (ZABBIX_TOKEN) when
provided, otherwise falls back to user.login with ZABBIX_USER/ZABBIX_PASSWORD
and caches the resulting auth token for the process lifetime.

The two functions the generate/execute flow depends on keep the same names as
the old es_client so the rest of the gateway is untouched:

  * get_mapping(host_group)      → an item "schema" for a host group, fed to
                                    the LLM prompt (instead of an ES mapping).
  * execute_search(host_group, call)
                                 → run a read-only JSON-RPC call and wrap the
                                    result in an ES-shaped envelope so the
                                    existing frontend ResultTable works as-is.
"""

from __future__ import annotations

import os
import re
import time
from typing import Any

import httpx

from . import index_whitelist, time_window
from .validator import strip_secrets
from .time_window import parse_time_range  # noqa: F401 — re-exported

# Zabbix item.value_type → a human/word label the prompt + field-dict UI use.
VALUE_TYPE_LABELS: dict[int, str] = {
    0: "float",      # numeric (float)
    1: "character",
    2: "log",
    3: "unsigned",   # numeric (unsigned)
    4: "text",
}

# Zabbix trigger/event severity (0-5) → the product's 5-level scale, shared by
# alerts / posture / correlation so the UI's severity badges stay consistent.
SEVERITY_NAMES: dict[int, str] = {
    0: "info",      # Not classified
    1: "info",      # Information
    2: "low",       # Warning
    3: "medium",    # Average
    4: "high",      # High
    5: "critical",  # Disaster
}
_SEVERITY_WORDS = {
    "not classified": 0, "information": 1, "info": 1, "warning": 2,
    "average": 3, "high": 4, "disaster": 5,
}


def severity_int(raw: Any) -> int:
    """Zabbix severity as int 0-5 from a number or a Zabbix severity name."""
    try:
        n = int(str(raw).strip())
        return n if 0 <= n <= 5 else 0
    except (TypeError, ValueError):
        return _SEVERITY_WORDS.get(str(raw or "").strip().lower(), 0)


def severity_name(raw: Any) -> str:
    return SEVERITY_NAMES[severity_int(raw)]


def host_groups_of(host: dict[str, Any]) -> list[str]:
    """Group names of a host.get row — `hostgroups` (6.2+/7.0) or `groups` (older)."""
    rows = host.get("hostgroups") or host.get("groups") or []
    return [g.get("name", "") for g in rows if isinstance(g, dict) and g.get("name")]


# Read-only JSON-RPC methods the gateway is willing to execute. Anything not
# ending in `.get` (create/update/delete/...) is rejected by validate_dsl.
GROUP_SCOPED_METHODS = {
    "problem.get",
    "event.get",
    "item.get",
    "trigger.get",
    "host.get",
    "service.get",
    "httptest.get",
}

_ITEM_SCOPED_METHODS = {"history.get", "trend.get"}


def _api_url() -> str:
    return os.environ.get(
        "ZABBIX_URL", "http://localhost:8080/api_jsonrpc.php"
    ).rstrip()


def configured() -> bool:
    """False when ZABBIX_URL is set but empty: a fresh install whose Zabbix
    connection has not been entered in the UI yet (unset = the dev default)."""
    return bool(_api_url().strip())


# ───────────────────────── version layer ─────────────────────────
# Majors the product is tested against. 6.2 (non-LTS) and anything newer than
# the last listed major still run — they report supported=False so the UI can
# warn — but < 6.0 is refused: 5.x uses the old trigger expression syntax.
SUPPORTED_MAJORS = ("6.0", "6.4", "7.0", "7.2", "7.4")
MIN_VERSION = (6, 0)


def parse_version(raw: Any) -> tuple[int, int, int]:
    """'7.0.5' / '6.0.0rc1' → (7, 0, 5) / (6, 0, 0). Unparseable → (0, 0, 0)."""
    nums = [int(n) for n in re.findall(r"\d+", str(raw or ""))[:3]]
    return tuple((nums + [0, 0, 0])[:3])  # type: ignore[return-value]


def capabilities(v: tuple[int, int, int]) -> dict[str, Any]:
    """What this Zabbix API speaks. Keys are stable; the UI and call sites read them."""
    return {
        # 6.4 added `Authorization: Bearer`; 7.2 removed the body `auth` field.
        "auth_header": v >= (6, 4),
        "auth_body": v < (6, 4),
        # 6.2 renamed selectGroups → selectHostGroups (and `groups` → `hostgroups`).
        "select_host_groups": v >= (6, 2),
        "proxy_groups": v >= (7, 0),            # proxygroup.* / host.monitored_by
        "proxy_name_field": "name" if v >= (7, 0) else "host",
        "proxy_mode_field": "operating_mode" if v >= (7, 0) else "status",
        "host_proxy_field": "proxyid" if v >= (7, 0) else "proxy_hostid",
        "proxy_version_info": v >= (6, 4),      # proxy.version / compatibility
        "script_manual_input": v >= (7, 0),     # script.execute manualinput
        "ha_nodes": v >= (6, 0),                # hanode.get
        "sla": v >= (6, 0),                     # sla.get / sla.getsli
    }


def _swap_output(params: dict[str, Any], old: str, new: str) -> dict[str, Any]:
    out = params.get("output")
    if isinstance(out, list) and old in out:
        return {**params, "output": [new if f == old else f for f in out]}
    return params


def compat_params(method: str, params: Any, v: tuple[int, int, int]) -> Any:
    """Rewrite a 7.0-style request for an older server. Call sites are written
    against 7.0 field names; this is the one place that knows the differences."""
    if not isinstance(params, dict):
        return params
    p = params
    if v < (6, 2) and "selectHostGroups" in p:
        p = {k: val for k, val in p.items() if k != "selectHostGroups"}
        p["selectGroups"] = params["selectHostGroups"]
    if v < (7, 0) and method == "host.get":
        p = _swap_output(p, "proxyid", "proxy_hostid")
    if v < (7, 0) and method == "proxy.get":
        p = _swap_output(_swap_output(p, "name", "host"), "operating_mode", "status")
        flt = p.get("filter")
        if isinstance(flt, dict) and "name" in flt:
            p = {**p, "filter": {("host" if k == "name" else k): val for k, val in flt.items()}}
    return p


# proxy.status (≤6.4) → proxy.operating_mode (7.0): 5 active → 0, 6 passive → 1.
_PROXY_MODE = {"5": "0", "6": "1"}


def normalize_proxy(row: dict[str, Any]) -> dict[str, Any]:
    """One proxy shape for every version (7.0 names): name, operating_mode,
    lastaccess, version/compatibility ("" when the server predates 6.4)."""
    if "name" not in row and "host" in row:
        row["name"] = row["host"]
    if "operating_mode" not in row and "status" in row:
        row["operating_mode"] = _PROXY_MODE.get(str(row["status"]), str(row["status"]))
    row.setdefault("version", "")
    row.setdefault("compatibility", "")
    return row


def compat_result(method: str, result: Any, v: tuple[int, int, int]) -> Any:
    """Give old-server rows the 7.0 field names the call sites read."""
    if not isinstance(result, list):
        return result
    for row in result:
        if not isinstance(row, dict):
            continue
        if v < (6, 2) and "groups" in row and "hostgroups" not in row:
            row["hostgroups"] = row["groups"]
        if method == "host.get" and "proxy_hostid" in row and "proxyid" not in row:
            row["proxyid"] = row["proxy_hostid"]
        if method == "proxy.get":
            normalize_proxy(row)
    return result


class ZabbixClient:
    """Thin async JSON-RPC wrapper with token caching + auto re-login.

    Detects the server version once (apiinfo.version) and adapts auth and the
    few renamed fields to it. Constructor args override the env (used by the
    connection test in zabbix_settings — nothing is persisted from them).
    """

    def __init__(self, url: str | None = None, *, token: str | None = None,
                 user: str | None = None, password: str | None = None,
                 timeout: float = 30.0) -> None:
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(timeout))
        self._auth: str | None = None
        self._rid = 0
        self._url = url
        self._override = url is not None
        self._token, self._user, self._password = token, user, password
        # ponytail: cached for the process lifetime; reset() on connection
        # change. A live Zabbix upgrade keeps working (header auth from 6.4 on).
        self.version: tuple[int, int, int] | None = None
        self.version_str: str = ""

    def reset(self) -> None:
        """Forget auth + detected version (after the connection settings change)."""
        self._auth = None
        self.version = None
        self.version_str = ""

    def _url_now(self) -> str:
        return self._url if self._url is not None else _api_url()

    # ── auth ──────────────────────────────────────────────────────────
    def _static_token(self) -> str | None:
        tok = (self._token if self._override else os.environ.get("ZABBIX_TOKEN", "")) or ""
        return tok.strip() or None

    async def _login(self) -> str:
        static = self._static_token()
        if static:
            self._auth = static
            return static
        if self._override:
            user, password = self._user or "", self._password or ""
        else:
            user = os.environ.get("ZABBIX_USER", "Admin")
            password = os.environ.get("ZABBIX_PASSWORD", "zabbix")
        # `username` since 5.4 (we refuse < 6.0, so always).
        token = await self._raw_call("user.login", {"username": user, "password": password}, auth=None)
        self._auth = token
        return token

    async def _ensure_auth(self) -> str:
        if self._auth:
            return self._auth
        return await self._login()

    async def ensure_version(self) -> tuple[int, int, int]:
        """Detected server version; raises ApiError(zabbix_version_unsupported) below 6.0."""
        if self.version is None:
            raw = await self._raw_call("apiinfo.version", {}, auth=None)
            self.version, self.version_str = parse_version(raw), str(raw or "")
        if self.version < MIN_VERSION:
            from .api_errors import ApiError
            raise ApiError("zabbix_version_unsupported", status_code=502,
                           version=self.version_str or "?", minimum="6.0")
        return self.version

    def info(self) -> dict[str, Any] | None:
        """Cached version + capabilities, or None before the first call."""
        if self.version is None:
            return None
        major = f"{self.version[0]}.{self.version[1]}"
        return {"version": self.version_str, "major": major,
                "supported": major in SUPPORTED_MAJORS,
                "capabilities": capabilities(self.version)}

    # ── low-level call ────────────────────────────────────────────────
    async def _raw_call(self, method: str, params: Any, *, auth: str | None) -> Any:
        self._rid += 1
        payload: dict[str, Any] = {
            "jsonrpc": "2.0",
            "method": method,
            "params": params if params is not None else {},
            "id": self._rid,
        }
        # < 6.4 only reads `auth` in the body; 7.2+ rejects it there and only
        # takes the Authorization header. user.login / apiinfo.version carry none.
        headers = {"Content-Type": "application/json-rpc"}
        if auth and method not in ("user.login", "apiinfo.version"):
            if self.version is not None and self.version < (6, 4):
                payload["auth"] = auth
            else:
                headers["Authorization"] = f"Bearer {auth}"
        r = await self._client.post(self._url_now(), json=payload, headers=headers)
        r.raise_for_status()
        body = r.json()
        if "error" in body:
            err = body["error"] or {}
            raise ZabbixApiError(
                f"{err.get('message', 'Zabbix API error')}: {err.get('data', '')}",
                code=err.get("code"),
            )
        return body.get("result")

    async def call(self, method: str, params: Any = None) -> Any:
        """Authenticated JSON-RPC call with one transparent re-login retry."""
        if method == "apiinfo.version":
            return await self._raw_call(method, params, auth=None)
        v = await self.ensure_version()
        params = compat_params(method, params, v)
        auth = await self._ensure_auth()
        try:
            res = await self._raw_call(method, params, auth=auth)
        except ZabbixApiError as e:
            # -32602 / re-login / not authorised → token expired, retry once.
            msg = str(e).lower()
            if not ("re-login" in msg or "not authori" in msg or "session terminated" in msg):
                raise
            self._auth = None
            auth = await self._login()
            res = await self._raw_call(method, params, auth=auth)
        return compat_result(method, res, v)

    async def close(self) -> None:
        try:
            await self._client.aclose()
        finally:
            self._auth = None


class ZabbixApiError(Exception):
    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


class ScopeResolutionError(ZabbixApiError):
    """A host-group / host the request scoped to could not be resolved. This is
    a user-input problem (typo, wrong display name), NOT a Zabbix rejection of
    the generated call — so the execute path should surface it directly instead
    of wasting an LLM auto-repair round-trip on it."""


# ─────────────────────────── singleton ───────────────────────────
_client: ZabbixClient | None = None


def get_client() -> ZabbixClient:
    global _client
    if _client is None:
        _client = ZabbixClient()
    return _client


# Back-compat alias for modules that still do `from .es_client import _get_es`.
def _get_es() -> ZabbixClient:  # noqa: N802 (kept for drop-in compatibility)
    return get_client()


async def close() -> None:
    global _client
    if _client is not None:
        await _client.close()
        _client = None


# es_client used to expose close_es(); keep the name working.
async def close_es() -> None:
    await close()


async def ping() -> bool:
    """Liveness check — used by /readyz. apiinfo.version needs no auth."""
    try:
        v = await get_client().call("apiinfo.version")
        return bool(v)
    except Exception:
        return False


async def server_info() -> dict[str, Any]:
    """Version + capabilities of the configured Zabbix (detected on first use).
    Raises ApiError(zabbix_version_unsupported) below 6.0, httpx errors when down."""
    cli = get_client()
    await cli.ensure_version()
    return cli.info()  # type: ignore[return-value]


def cached_info() -> dict[str, Any] | None:
    """Version info without a network call (None until something talked to Zabbix)."""
    return _client.info() if _client is not None else None


def reset_connection() -> None:
    """Connection settings changed: drop auth, detected version and the caches."""
    if _client is not None:
        _client.reset()
    invalidate_mapping_cache()


# ─────────────────────── host group helpers ───────────────────────
# name → (cached_at, groupids). Group ids rarely change, but resolve_group_ids
# is on the hot path (every execute, often twice). Cache for the mapping TTL so
# each query doesn't pay 1-2 extra serial Zabbix round-trips just to re-resolve
# the same name.
_GROUP_IDS_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_GROUP_IDS_CACHE_MAX = 128


async def resolve_group_ids(host_group: str) -> list[str]:
    """Resolve a host-group name (supports trailing/embedded * wildcard) to ids.

    With RST_INDEX_WHITELIST active only allowed groups come back: the wildcard
    and fuzzy-contains lookups below can match groups the name itself doesn't
    (an allowed "Net*" also hits "Internet"), and an allowed name that matches
    nothing returns index_whitelist.NO_GROUP instead of [] so callers that read
    [] as "unscoped" can't widen to every host."""
    groups = await _resolve_groups(host_group)
    wl = index_whitelist.get()
    if not wl.is_active():
        return [g["groupid"] for g in groups]
    return [g["groupid"] for g in groups if wl.is_allowed(g.get("name") or "")] or index_whitelist.NO_GROUP


async def _resolve_groups(host_group: str) -> list[dict[str, Any]]:
    name = host_group.strip()
    ttl = _mapping_ttl()
    if ttl > 0:
        ent = _GROUP_IDS_CACHE.get(name)
        if ent and (time.time() - ent[0]) < ttl:
            return ent[1]
    cli = get_client()
    if "*" in name:
        groups = await cli.call("hostgroup.get", {"output": ["groupid", "name"], "search": {"name": name.replace("*", "")}, "searchWildcardsEnabled": True})
    else:
        groups = await cli.call("hostgroup.get", {"output": ["groupid", "name"], "filter": {"name": [name]}})
        if not groups:
            # fall back to fuzzy contains
            groups = await cli.call("hostgroup.get", {"output": ["groupid", "name"], "search": {"name": name}})
    groups = [{"groupid": g["groupid"], "name": g.get("name") or ""} for g in (groups or [])]
    if ttl > 0 and groups:
        if len(_GROUP_IDS_CACHE) >= _GROUP_IDS_CACHE_MAX:
            _GROUP_IDS_CACHE.pop(next(iter(_GROUP_IDS_CACHE)), None)
        _GROUP_IDS_CACHE[name] = (time.time(), groups)
    return groups


# ───────────────────── item "schema" for the prompt ─────────────────────
# Per-host-group cache of the item dictionary. get_mapping() runs on every
# generate; on a large host group the item.get can return hundreds of rows, so
# we cache for a short TTL. RST_MAPPING_TTL=0 disables caching.
_MAPPING_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_MAPPING_CACHE_MAX = 64


def _mapping_ttl() -> float:
    raw = os.environ.get("RST_MAPPING_TTL", "").strip()
    if not raw:
        return 60.0
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 60.0


def _mapping_items_max() -> int:
    raw = os.environ.get("RST_MAPPING_ITEMS_MAX", "").strip()
    try:
        return max(100, int(raw)) if raw else 10000
    except ValueError:
        return 10000


def invalidate_mapping_cache(host_group: str | None = None) -> None:
    """Drop one host group's cached item dictionary, or all of them."""
    if host_group is None:
        _MAPPING_CACHE.clear()
        _GROUP_IDS_CACHE.clear()
    else:
        _MAPPING_CACHE.pop(host_group, None)
        _GROUP_IDS_CACHE.pop(host_group.strip(), None)


async def get_mapping(host_group: str) -> dict[str, Any]:
    """Return an item dictionary for a host group, shaped for the LLM prompt.

    Mirrors the role the old get_mapping(index) played for Elasticsearch: it
    gives the model the set of queryable "fields" — here, Zabbix item keys with
    their value type, display name and units. Cached per host group with a
    short TTL since it runs on every generate.
    """
    ttl = _mapping_ttl()
    if ttl > 0:
        hit = _MAPPING_CACHE.get(host_group)
        if hit and (time.time() - hit[0]) < ttl:
            return hit[1]

    cli = get_client()
    group_ids = await resolve_group_ids(host_group)
    if not group_ids:
        raise ZabbixApiError(f"Host group '{host_group}' not found")

    items = await cli.call("item.get", {
        "output": ["itemid", "key_", "name", "value_type", "units", "lastvalue"],
        "groupids": group_ids,
        "selectHosts": ["name"],
        "monitored": True,
        "sortfield": "key_",
        # Was 500: a 1131-item group lost every key after "n…" and the hosts that
        # only had those. The prompt picks rows by relevance (prompts._format_items).
        "limit": _mapping_items_max(),
    })

    hosts: dict[str, str] = {}
    item_rows: list[dict[str, Any]] = []
    for it in items or []:
        for h in it.get("hosts", []) or []:
            hosts[h.get("name", "")] = h.get("name", "")
        item_rows.append({
            "host": ((it.get("hosts") or [{}])[0] or {}).get("name", ""),
            "key_": it.get("key_", ""),
            "name": it.get("name", ""),
            "value_type": VALUE_TYPE_LABELS.get(int(it.get("value_type", 4)), "text"),
            "units": it.get("units", ""),
            "lastvalue": it.get("lastvalue", ""),
        })

    mapping = {
        "host_group": host_group,
        "groupids": group_ids,
        "hosts": sorted(h for h in hosts if h),
        "items": item_rows,
    }
    if ttl > 0:
        if len(_MAPPING_CACHE) >= _MAPPING_CACHE_MAX:
            _MAPPING_CACHE.pop(next(iter(_MAPPING_CACHE)), None)
        _MAPPING_CACHE[host_group] = (time.time(), mapping)
    return mapping


# ───────────────────────── execute ─────────────────────────
_ID_FIELDS = ("eventid", "itemid", "triggerid", "hostid", "serviceid", "clock")

# Hard cap on rows returned to the browser. A broad history/problem query can
# otherwise return tens of thousands of rows in a single JSON response and
# freeze the table / spike gateway memory. Tunable via env.
_MAX_RESULT_ROWS = int(os.environ.get("RST_MAX_RESULT_ROWS", "1000") or "1000")

# The UI time-range → time_from/time_till rules live in time_window.py
# (`parse_time_range` is re-exported from there for existing importers).


def _parse_tag_filter(tag: str) -> dict[str, Any] | None:
    """Turn a 'tag' or 'tag:value' string into a Zabbix tags-filter entry.
    operator 0=Like (value present), 4=Exists (no value)."""
    tag = (tag or "").strip()
    if not tag:
        return None
    if ":" in tag:
        k, v = tag.split(":", 1)
        return {"tag": k.strip(), "value": v.strip(), "operator": 0}
    return {"tag": tag, "operator": 4}


async def execute_search(
    host_group: str, call_obj: dict[str, Any], time_range: str | None = None,
    host: str | None = None, tag: str | None = None,
    since: Any = None, until: Any = None,
) -> dict[str, Any]:
    """Run a read-only JSON-RPC call and return an ES-shaped envelope.

    `call_obj` is `{"method": "...", "params": {...}}` produced by the LLM.
    The selected host group is injected as `groupids` for group-scoped methods
    (unless the model already set it); an optional `host` narrows to `hostids`
    and an optional `tag` adds a tag filter. `history.get` / `trend.get` may
    carry a helper `_item_keys` list which we resolve to `itemids` first. The
    UI time window (`time_range` token, or absolute `since`/`until`) overrides
    `time_from`/`time_till` for time-windowed methods (see time_window.py).
    """
    cli = get_client()
    method = (call_obj or {}).get("method", "")
    params = dict((call_obj or {}).get("params") or {})

    group_ids = await resolve_group_ids(host_group)

    # Host drill-down: resolve the host name → hostid and scope to it instead
    # of the whole group. If a host WAS specified but doesn't resolve, fail
    # loudly — silently widening to the whole group returns misleading results
    # the user thinks are scoped to one host.
    host_ids: list[str] = []
    if host and host.strip():
        hrows = await cli.call("host.get", {
            "output": ["hostid"], "groupids": group_ids, "filter": {"name": [host.strip()]},
        })
        host_ids = [h["hostid"] for h in (hrows or [])]
        if not host_ids:
            raise ScopeResolutionError(
                f"主机 '{host.strip()}' 在主机组 '{host_group}' 下未找到"
                "（请检查主机显示名是否正确，或清除主机筛选）"
            )

    if method in GROUP_SCOPED_METHODS and "groupids" not in params and "hostids" not in params:
        if host_ids:
            params["hostids"] = host_ids
        elif group_ids:
            params["groupids"] = group_ids
    whitelisted = index_whitelist.get().is_active()
    if whitelisted and method not in GROUP_SCOPED_METHODS | _ITEM_SCOPED_METHODS:
        # ponytail: methods we can't pin to a host group are refused under the
        # whitelist; add per-method scoping here if one is needed.
        raise ScopeResolutionError(f"已启用主机组白名单：{method} 无法限定到主机组，已拒绝")
    if whitelisted and method in GROUP_SCOPED_METHODS:
        # The call is model-written and user-editable: under RST_INDEX_WHITELIST
        # its own groupids/hostids can't step outside the selected (allowed)
        # group. Zabbix ANDs groupids with hostids, so a kept hostids only narrows.
        params["groupids"] = group_ids

    # Tag filter for problem/event/trigger/item.
    if tag and method in ("problem.get", "event.get", "trigger.get", "item.get") and "tags" not in params:
        entry = _parse_tag_filter(tag)
        if entry:
            params["tags"] = [entry]

    # The UI time window is the only time source for time-series / event
    # methods: it replaces whatever time_from/time_till the model wrote. For
    # methods that take no window (problem.get returns *current* problems) it
    # is flagged as not applied so the UI can say so.
    t_from, t_till = time_window.resolve_bounds(time_range, since, until)
    windowed, window_mode = time_window.apply_window(
        {"method": method, "params": params}, t_from, t_till,
    )
    params = windowed["params"]
    time_range_ignored = window_mode == time_window.MODE_IGNORED
    if window_mode is None:
        # 「自动」：说清楚实际生效的是问题里的哪段时间。
        q_from, q_till = time_window.question_window(windowed)
        if q_from is not None or q_till is not None:
            window_mode, t_from, t_till = time_window.MODE_QUESTION, q_from, q_till

    # Resolve helper item-key list → itemids for history/trend.
    dropped_item_keys: list[str] = []
    if method in ("history.get", "trend.get"):
        keys = params.pop("_item_keys", None)
        if keys and "itemids" not in params:
            its = await cli.call("item.get", {
                "output": ["itemid", "key_", "value_type"],
                "groupids": group_ids,
                "filter": {"key_": keys},
            })
            its = its or []
            if method == "history.get" and its:
                # history.get returns ONE value_type at a time. A mixed-type key
                # set would silently drop the non-matching items, so pick the
                # most common type, query only those, and report what we left
                # out instead of returning quietly-wrong data.
                counts: dict[int, int] = {}
                for it in its:
                    vt = int(it.get("value_type", 0))
                    counts[vt] = counts.get(vt, 0) + 1
                chosen = max(counts, key=counts.get)
                chosen_items = [it for it in its if int(it.get("value_type", 0)) == chosen]
                params["itemids"] = [it["itemid"] for it in chosen_items]
                if "history" not in params:
                    params["history"] = chosen
                if len(counts) > 1:
                    dropped_item_keys = sorted({
                        str(it.get("key_") or it.get("itemid"))
                        for it in its if int(it.get("value_type", 0)) != chosen
                    })
            else:
                params["itemids"] = [it["itemid"] for it in its]

    if whitelisted and method in _ITEM_SCOPED_METHODS:
        # history/trend take no groupids: re-resolve the model's itemids /
        # hostids to items inside the selected group (none → nothing).
        q: dict[str, Any] = {"output": ["itemid"], "groupids": group_ids}
        q.update({k: params[k] for k in ("itemids", "hostids") if params.get(k)})
        params.pop("hostids", None)
        params["itemids"] = [str(i["itemid"]) for i in await cli.call("item.get", q) or []] or ["0"]

    # Guardrail: bound result size for read methods, whatever the call asked for.
    # Fetch one extra row so we can tell "exactly at cap" from "more
    # exist" and flag truncation honestly.
    if method.endswith(".get") and not params.get("countOutput"):
        try:
            asked = int(params.get("limit") or 0)
        except (TypeError, ValueError):
            asked = 0
        params["limit"] = min(asked, _MAX_RESULT_ROWS + 1) if asked > 0 else _MAX_RESULT_ROWS + 1

    start = time.perf_counter()
    result = strip_secrets(await cli.call(method, params))
    took = int((time.perf_counter() - start) * 1000)

    rows = result if isinstance(result, list) else ([result] if result is not None else [])
    full_count = len(rows)
    truncated = full_count > _MAX_RESULT_ROWS
    if truncated:
        rows = rows[:_MAX_RESULT_ROWS]
    hits = []
    for i, obj in enumerate(rows):
        _id = None
        if isinstance(obj, dict):
            for f in _ID_FIELDS:
                if f in obj:
                    _id = str(obj[f])
                    break
        hits.append({"_id": _id or str(i), "_source": obj if isinstance(obj, dict) else {"value": obj}})

    envelope: dict[str, Any] = {
        "took": took,
        "timed_out": False,
        "hits": {
            "total": {
                "value": _MAX_RESULT_ROWS if truncated else full_count,
                "relation": "gte" if truncated else "eq",
            },
            "hits": hits,
        },
        "_zabbix": {"method": method, "groupids": group_ids},
    }
    if truncated:
        envelope["truncated"] = True
        envelope["_max_rows"] = _MAX_RESULT_ROWS
    if time_range_ignored:
        envelope["_time_range_ignored"] = True
    if window_mode:
        envelope["_time_window"] = {"mode": window_mode, "time_from": t_from, "time_till": t_till}
    if dropped_item_keys:
        envelope["_dropped_item_keys"] = dropped_item_keys

    # For time-series results, attach itemid → {key, name, host} so the chart
    # legend can show readable item keys instead of raw item ids.
    if method in ("history.get", "trend.get"):
        item_ids = sorted({str(r.get("itemid")) for r in rows if isinstance(r, dict) and r.get("itemid")})
        if item_ids:
            try:
                metas = await cli.call("item.get", {
                    "output": ["itemid", "key_", "name"],
                    "itemids": item_ids,
                    "selectHosts": ["name"],
                })
                item_map: dict[str, Any] = {}
                for m in (metas or []):
                    hosts_m = m.get("hosts") or []
                    item_map[str(m.get("itemid"))] = {
                        "key": m.get("key_", ""),
                        "name": m.get("name", ""),
                        "host": hosts_m[0].get("name") if hosts_m else "",
                    }
                envelope["_zabbix"]["items"] = item_map
            except Exception:
                pass

    return envelope


# ───────────────────────── trigger create (write) ─────────────────────────
_SEVERITY_PRIORITY = {
    "not_classified": 0, "information": 1, "warning": 2,
    "average": 3, "high": 4, "disaster": 5,
}


async def list_hosts(host_group: str) -> list[dict[str, Any]]:
    """Return [{hostid, name}] for a host group."""
    cli = get_client()
    group_ids = await resolve_group_ids(host_group)
    if not group_ids:
        return []
    hosts = await cli.call("host.get", {
        "output": ["hostid", "name"], "groupids": group_ids, "sortfield": "name",
    })
    return [{"hostid": h.get("hostid"), "name": h.get("name")} for h in (hosts or [])]


async def resolve_host_in_group(host_group: str, host: str) -> dict[str, Any]:
    """Resolve a host (visible name, then technical name) to {hostid, name},
    only WITHIN `host_group`. Raises ScopeResolutionError when it isn't there —
    callers use this to keep a model/user from reaching outside the scope."""
    host = (host or "").strip()
    group_ids = await resolve_group_ids(host_group)
    if not host or not group_ids:
        raise ScopeResolutionError(f"主机 '{host}' 在主机组 '{host_group}' 下未找到")
    cli = get_client()
    for field in ("name", "host"):
        rows = await cli.call("host.get", {
            "output": ["hostid", "host", "name"], "groupids": group_ids,
            "filter": {field: [host]}, "limit": 1,
        })
        if rows:
            return {"hostid": rows[0]["hostid"], "name": rows[0].get("name") or host}
    raise ScopeResolutionError(f"主机 '{host}' 在主机组 '{host_group}' 下未找到")


async def get_host_profile(hostid: str) -> dict[str, Any]:
    """Host facts for template recommendation: inventory, interface types,
    linked templates and the SNMP sysDescr/sysObjectID values if collected."""
    cli = get_client()
    rows = await cli.call("host.get", {
        "output": ["hostid", "host", "name", "description"], "hostids": [hostid],
        "selectInventory": ["type", "vendor", "model", "os", "hardware", "software"],
        "selectInterfaces": ["type", "ip", "dns"],
        "selectParentTemplates": ["templateid", "name"],
    }) or []
    if not rows:
        raise ScopeResolutionError(f"host {hostid} not found")
    h = rows[0]
    items = await cli.call("item.get", {
        "output": ["key_", "lastvalue"], "hostids": [hostid],
        "search": {"key_": "sys"}, "limit": 50,
    }) or []
    sys_vals = {
        it["key_"]: str(it.get("lastvalue") or "")[:300]
        for it in items if any(s in it.get("key_", "").lower() for s in ("sysdescr", "objectid", "system.descr"))
    }
    inv = h.get("inventory")
    return {
        "name": h.get("name"), "host": h.get("host"), "description": (h.get("description") or "")[:300],
        "inventory": {k: v for k, v in inv.items() if v} if isinstance(inv, dict) else {},
        # interface.type: 1 agent, 2 SNMP, 3 IPMI, 4 JMX
        "interface_types": sorted({int(i.get("type", 0)) for i in h.get("interfaces") or []}),
        "linked_templates": [t.get("name") for t in h.get("parentTemplates") or []],
        "snmp_system": sys_vals,
    }


async def list_templates(limit: int = 2000) -> list[dict[str, Any]]:
    """[{templateid, name, description}] — bounded, descriptions clipped."""
    rows = await get_client().call("template.get", {
        "output": ["templateid", "name", "description"], "sortfield": "name", "limit": limit,
    }) or []
    return [{"templateid": r.get("templateid"), "name": r.get("name", ""),
             "description": (r.get("description") or "")[:200]} for r in rows]


async def get_unsupported_items(
    host_group: str, *, hostid: str | None = None, itemids: list[str] | None = None, limit: int = 20,
) -> list[dict[str, Any]]:
    """Items in state 'not supported' (state=1) with their error + preprocessing,
    scoped to the host group (or one host / explicit itemids within it)."""
    group_ids = await resolve_group_ids(host_group)
    if not group_ids:
        return []
    params: dict[str, Any] = {
        "output": ["itemid", "key_", "name", "type", "snmp_oid", "error", "value_type", "delay", "master_itemid", "units"],
        "filter": {"state": 1},
        "selectPreprocessing": ["type", "params", "error_handler"],
        "selectHosts": ["name"],
        "groupids": group_ids,
        "limit": limit,
    }
    if hostid:
        params["hostids"] = [hostid]
    if itemids:
        params["itemids"] = itemids
    return await get_client().call("item.get", params) or []


async def create_maintenance(params: dict[str, Any]) -> dict[str, Any]:
    """maintenance.create — the caller (maintenance_routes) owns the confirm step."""
    res = await get_client().call("maintenance.create", params)
    return {"maintenanceids": (res or {}).get("maintenanceids", [])}


async def get_maintenance(maintenanceid: str) -> dict[str, Any] | None:
    rows = await get_client().call("maintenance.get", {
        "output": "extend", "maintenanceids": [maintenanceid],
        "selectHostGroups": ["groupid", "name"], "selectHosts": ["hostid", "name"],
    }) or []
    return rows[0] if rows else None


async def delete_maintenance(maintenanceid: str) -> list[str]:
    """maintenance.delete — the caller (maintenance_routes) checks ownership and scope."""
    res = await get_client().call("maintenance.delete", [maintenanceid])
    return list((res or {}).get("maintenanceids", []))


async def list_maintenances(group_ids: list[str] | None = None, limit: int = 200) -> list[dict[str, Any]]:
    """Maintenances whose active_till is still in the future (active or upcoming)."""
    params: dict[str, Any] = {
        "output": "extend",
        "selectHostGroups": ["groupid", "name"],
        "selectHosts": ["hostid", "name"],
        "selectTimeperiods": "extend",
        "selectTags": "extend",
        "sortfield": "maintenanceid", "sortorder": "DESC",
        "limit": limit,
    }
    if group_ids:
        params["groupids"] = group_ids
    rows = await get_client().call("maintenance.get", params) or []
    now = time.time()
    return [r for r in rows if int(r.get("active_till") or 0) > now]


# The host in `func(/host/key...)`; a `/` inside an item key follows `[`, not `(`.
_EXPRESSION_HOST = re.compile(r"\(\s*/([^/]*)/")


async def create_trigger(
    host_group: str, rule: dict[str, Any], hosts: list[str] | None = None
) -> dict[str, Any]:
    """Create a Zabbix trigger from a generated rule, forced to DISABLED status.

    This is the one deliberate WRITE path. The generated expression references
    the host group name in the `/host/key` position (the prompt's convention);
    we substitute each target host so the expression is valid. With `hosts`
    given, one disabled trigger is created per named host; otherwise the first
    host in the group is targeted.
    """
    all_hosts = await list_hosts(host_group)
    if not all_hosts:
        raise ZabbixApiError(f"主机组 '{host_group}' 下没有主机，无法创建触发器")
    if hosts:
        wanted = {h.strip() for h in hosts if h and h.strip()}
        targets = [h for h in all_hosts if h["name"] in wanted]
        if not targets:
            raise ZabbixApiError("选定的主机不在该主机组内")
    else:
        targets = [all_hosts[0]]

    cli = get_client()

    rmode_word = rule.get("recovery_mode")
    priority = rule.get("priority")
    if not isinstance(priority, int) or isinstance(priority, bool):
        priority = _SEVERITY_PRIORITY.get(str(rule.get("severity")), 0)
    tags: list[dict[str, str]] = []
    for t in (rule.get("tags") or []):
        if isinstance(t, str) and t.strip():
            if ":" in t:
                k, v = t.split(":", 1)
                tags.append({"tag": k.strip(), "value": v.strip()})
            else:
                tags.append({"tag": t.strip(), "value": ""})

    def _swap(expr: Any, target_name: str) -> str:
        return str(expr or "").replace(f"/{host_group}/", f"/{target_name}/").strip()

    # The expression is model-written and user-editable, and Zabbix puts the trigger
    # on every host it names. Check all targets before the first one is created.
    for target in targets:
        for field in ("expression", "recovery_expression"):
            others = set(_EXPRESSION_HOST.findall(_swap(rule.get(field), target["name"]))) - {target["name"]}
            if others:
                raise ZabbixApiError(f"触发器表达式引用了目标以外的主机：{'、'.join(sorted(others))}")

    created: list[dict[str, Any]] = []
    for target in targets:
        target_name = target["name"]

        expression = _swap(rule.get("expression"), target_name)
        if not expression:
            raise ZabbixApiError("触发器表达式为空")
        recovery_expression = _swap(rule.get("recovery_expression"), target_name)
        if rmode_word == "none":
            recovery_mode = 2
            recovery_expression = ""
        elif recovery_expression:
            recovery_mode = 1
        else:
            recovery_mode = 0

        params: dict[str, Any] = {
            "description": str(rule.get("name") or "RST Copilot trigger")[:255],
            "expression": expression,
            "priority": int(priority),
            "status": 1,  # 1 = disabled — operator enables after review
            "manual_close": str(rule.get("manual_close", "0")),
            "recovery_mode": recovery_mode,
            "comments": str(rule.get("comments") or ""),
            "tags": tags,
        }
        if recovery_mode == 1 and recovery_expression:
            params["recovery_expression"] = recovery_expression

        res = await cli.call("trigger.create", params)
        created.append({
            "triggerid": (res or {}).get("triggerids", [None])[0],
            "host": target_name,
            "hostid": target.get("hostid"),
            "expression": expression,
        })

    first = created[0]
    return {
        "created": created,
        "triggerid": first["triggerid"],
        "host": first["host"],
        "hostid": first["hostid"],
        "expression": first["expression"],
        "status": "disabled",
        "created_count": len(created),
        "host_count": len(all_hosts),
    }


async def acknowledge_events(
    eventids: list[str], close: bool = False, message: str | None = None
) -> dict[str, Any]:
    """Acknowledge (and optionally close) Zabbix problem events.

    event.acknowledge `action` is a bitmask: 1=close, 2=acknowledge, 4=message.
    Closing requires the trigger to allow manual close.
    """
    if not eventids:
        raise ZabbixApiError("没有要确认的事件")
    action = 2  # acknowledge
    if close:
        action |= 1
    msg = (message or "").strip()
    if msg:
        action |= 4
    params: dict[str, Any] = {"eventids": eventids, "action": action}
    if msg:
        params["message"] = msg
    res = await get_client().call("event.acknowledge", params)
    done = res.get("eventids", []) if isinstance(res, dict) else eventids
    return {"eventids": done, "acknowledged": len(done), "closed": close}


# ───────────────────── host snapshot (baseline / asset ledger) ─────────────────────
# Inventory fields the monitoring-health baseline, device EOL and the asset ledger
# read. A named list instead of "extend" keeps the payload small on big installs.
INVENTORY_FIELDS = [
    "type", "type_full", "vendor", "model", "hardware", "os", "os_full",
    "serialno_a", "asset_tag", "location", "contact", "tag", "macaddress_a",
    "software", "site_rack",
]


def host_inventory(host: dict[str, Any]) -> dict[str, Any]:
    """host.get returns inventory as [] (not {}) when inventory is disabled."""
    inv = host.get("inventory")
    return inv if isinstance(inv, dict) else {}


async def get_hosts_with_inventory(hostids: list[str] | None = None) -> list[dict[str, Any]]:
    """Monitored hosts with inventory, interfaces, linked templates and groups."""
    params: dict[str, Any] = {
        "output": ["hostid", "host", "name", "status", "inventory_mode"],
        "selectInventory": INVENTORY_FIELDS,
        "selectInterfaces": ["type", "ip", "dns", "main", "available"],
        "selectParentTemplates": ["templateid", "name"],
        "selectHostGroups": ["name"],
        "filter": {"status": 0},
        "sortfield": "name",
    }
    if hostids:
        params["hostids"] = hostids
    return await get_client().call("host.get", params) or []


async def get_sysdescr(hostids: list[str] | None = None) -> dict[str, str]:
    """hostid → SNMP sysDescr last value (the system.descr[...] item of the stock
    SNMP templates). Device vendor/model/firmware usually only live here."""
    params: dict[str, Any] = {"output": ["hostid", "lastvalue"], "search": {"key_": "system.descr"},
                              "filter": {"status": 0}}
    if hostids:
        params["hostids"] = hostids
    out: dict[str, str] = {}
    for it in await get_client().call("item.get", params) or []:
        if it.get("lastvalue"):
            out.setdefault(str(it.get("hostid")), str(it["lastvalue"]))
    return out


# ───────────────────── remote diagnostics (script.execute) ─────────────────────
async def find_script(name: str) -> dict[str, Any] | None:
    """Exact-name lookup of a Zabbix global script; None when absent."""
    rows = await get_client().call("script.get", {
        "output": ["scriptid", "name", "type", "execute_on", "scope"],
        "filter": {"name": [name]},
    })
    return (rows or [None])[0]


async def execute_script(scriptid: str, hostid: str) -> dict[str, Any]:
    """Run a global script against one host (write path). Callers enforce the
    allowlist, role check and confirm step — this only speaks the RPC."""
    res = await get_client().call("script.execute", {"scriptid": scriptid, "hostid": hostid})
    return res if isinstance(res, dict) else {"response": "success", "value": str(res or "")}
