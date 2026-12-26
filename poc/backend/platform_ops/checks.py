# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Deterministic verdicts over the read-only probes in `probe.py`.

Rule-based on purpose (same as the Elastic version): an unattended check-up
must give the same answer for the same server state, and "is the queue
backed up" is a threshold comparison, not a reasoning task. Each check
degrades to UNKNOWN instead of raising, so one missing permission never
blanks the whole report.

What a Zabbix server going unhealthy looks like, roughly in causal order:
a busy process type (pollers, history syncers) → items pile up in the queue
→ caches fill → data arrives late → triggers fire late or not at all. The
checks map to those stages so the interpretation layer can tie them together.
"""

from __future__ import annotations

import logging
import os
import re
import time
from datetime import datetime, timezone
from typing import Any

from . import probe
from ..output_lang import t

logger = logging.getLogger("rst.platform_ops")

OK = "ok"
WARN = "warn"
FAIL = "fail"
UNKNOWN = "unknown"

_SEVERITY = {OK: 0, UNKNOWN: 1, WARN: 2, FAIL: 3}

DEFAULT_QUEUE_10M_WARN = 1
DEFAULT_QUEUE_10M_FAIL = 100
DEFAULT_BUSY_WARN_PCT = 75
DEFAULT_BUSY_FAIL_PCT = 90
DEFAULT_CACHE_WARN_PCT = 75
DEFAULT_CACHE_FAIL_PCT = 90
DEFAULT_PROXY_WARN_S = 300
DEFAULT_PROXY_FAIL_S = 1800
DEFAULT_INTERNAL_STALE_S = 900
DEFAULT_UNSUPPORTED_FAIL_PCT = 20

# proxy.get `compatibility` (7.0): 0 undefined, 1 current, 2 outdated, 3 unsupported
_PROXY_OUTDATED, _PROXY_UNSUPPORTED = "2", "3"
# hanode.get `status`: 0 standby, 1 stopped, 2 unavailable, 3 active
_HA_STATUS = {"0": "standby", "1": "stopped", "2": "unavailable", "3": "active"}

_BUSY_RE = re.compile(r"^zabbix\[process,(.+),avg,busy\]$")
_CACHE_RE = re.compile(r"^zabbix\[(\w+),(\w+),pused\]$")
_CACHE_NAMES = {
    "rcache": ("配置缓存 (CacheSize)", "Configuration cache (CacheSize)"),
    "wcache": ("历史写缓存", "History write cache"),
    "vcache": ("值缓存 (ValueCacheSize)", "Value cache (ValueCacheSize)"),
    "tcache": ("趋势函数缓存", "Trend function cache"),
    "vmware": ("VMware 缓存", "VMware cache"),
}
_CACHE_PARAM = {
    ("rcache", "buffer"): "CacheSize",
    ("wcache", "history"): "HistoryCacheSize",
    ("wcache", "index"): "HistoryIndexCacheSize",
    ("wcache", "trend"): "TrendCacheSize",
    ("vcache", "buffer"): "ValueCacheSize",
    ("tcache", "cache"): "TrendFunctionCacheSize",
    ("vmware", "buffer"): "VMwareCacheSize",
}


def _env_int(name: str, default: int) -> int:
    try:
        v = int(os.environ.get(name, "").strip())
        return v if v > 0 else default
    except (TypeError, ValueError):
        return default


def _result(id_: str, title: str, verdict: str, summary: str, detail: dict, advice: str) -> dict:
    return {"id": id_, "title": title, "verdict": verdict, "summary": summary,
            "detail": detail, "advice": advice}


def _unknown(id_: str, title: str, reason: str) -> dict:
    return _result(id_, title, UNKNOWN, t(f"无法检查：{reason}", f"Could not check: {reason}"), {}, "")


def _num(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _worst(verdicts: list[str]) -> str:
    return max(verdicts, key=lambda v: _SEVERITY[v], default=OK)


def _by_key(items: list[dict]) -> dict[str, dict]:
    return {it.get("key_", ""): it for it in items}


def _missing_items_advice() -> str:
    host = probe.server_host()
    return t(f"在 Zabbix 中确认主机「{host}」已链接模板「Zabbix server health」，"
             "且网关的 API 账号对该主机有读权限；主机名不同可设置 RST_ZABBIX_SERVER_HOST。",
             f"In Zabbix, check that host '{host}' is linked to the 'Zabbix server health' template "
             "and that the gateway's API account can read it; for a different host name set RST_ZABBIX_SERVER_HOST.")


# ───────────────────────────── checks ─────────────────────────────


async def check_server_version(_items: list | None = None) -> dict:
    title = t("Zabbix 版本", "Zabbix version")
    ver, err = await probe.server_version()
    if err:
        return _unknown("server_version", title, err)
    m = re.match(r"(\d+)\.(\d+)", str(ver or ""))
    if not m:
        return _unknown("server_version", title, t(f"无法解析版本号「{ver}」", f"Cannot parse version '{ver}'"))
    major, minor = int(m.group(1)), int(m.group(2))
    detail = {"version": ver}
    if major < 6:
        return _result("server_version", title, WARN,
                       t(f"Zabbix API 版本 {ver}，低于 6.0 LTS，官方已停止支持。",
                         f"Zabbix API version {ver} is older than 6.0 LTS and no longer supported."), detail,
                       t("规划升级到 7.0 LTS；本产品按 7.0 的 API 设计，部分检查在旧版本上会显示为无法检查。",
                         "Plan an upgrade to 7.0 LTS; this product targets the 7.0 API, so some checks show as "
                         "'could not check' on older versions."))
    if major == 6 and minor != 0:
        return _result("server_version", title, WARN,
                       t(f"Zabbix API 版本 {ver}，是非 LTS 版本，支持期短。",
                         f"Zabbix API version {ver} is a non-LTS release with a short support period."), detail,
                       t("建议升级到 7.0 LTS。", "Upgrade to 7.0 LTS."))
    return _result("server_version", title, OK, t(f"Zabbix API 版本 {ver}。", f"Zabbix API version {ver}."), detail, "")


async def check_self_monitoring(items: list | None) -> dict:
    """Are the server's own zabbix[...] items there and updating? Every other
    internal-item check depends on this one; stale values mean the server is
    down or too backed up to process even its own internal checks."""
    title = t("自监控数据", "Self-monitoring data")
    if items is None:
        return _unknown("self_monitoring", title, t("未能读取内部监控项", "Could not read the internal items"))
    if not items:
        return _result("self_monitoring", title, WARN,
                       t(f"主机「{probe.server_host()}」上没有找到 zabbix[...] 内部监控项，队列/进程/缓存检查无法进行。",
                         f"No zabbix[...] internal items found on host '{probe.server_host()}', so the queue / "
                         "process / cache checks cannot run."),
                       {"host": probe.server_host()}, _missing_items_advice())
    stale_s = _env_int("RST_OPS_INTERNAL_STALE_S", DEFAULT_INTERNAL_STALE_S)
    now = time.time()
    clocks = [_num(it.get("lastclock")) or 0 for it in items]
    newest = max(clocks)
    unsupported = [it.get("key_") for it in items if str(it.get("state")) == "1"]
    detail = {"host": probe.server_host(), "items": len(items),
              "newest_age_s": int(now - newest) if newest else None,
              "unsupported": unsupported[:20]}
    if not newest or now - newest > stale_s:
        return _result("self_monitoring", title, FAIL,
                       t("服务器内部监控项已停止更新：Zabbix server 可能已宕机，或积压到连自身检查都处理不了。",
                         "The server's internal items stopped updating: Zabbix server may be down, or so "
                         "backed up it cannot process even its own checks."),
                       detail,
                       t("登录 Zabbix server 主机检查 zabbix_server 进程与日志（/var/log/zabbix/zabbix_server.log），"
                         "以及数据库连接是否正常。",
                         "On the Zabbix server host, check the zabbix_server process and its log "
                         "(/var/log/zabbix/zabbix_server.log), and the database connection."))
    if unsupported:
        return _result("self_monitoring", title, WARN,
                       t(f"{len(unsupported)} 个内部监控项处于不支持状态。",
                         f"{len(unsupported)} internal item(s) are unsupported."), detail,
                       t("多为模板与 server 版本不匹配，导入与 server 同版本的「Zabbix server health」模板。",
                         "Usually a template / server version mismatch: import the 'Zabbix server health' "
                         "template matching the server version."))
    return _result("self_monitoring", title, OK, t(f"{len(items)} 个内部监控项正常更新。", f"{len(items)} internal item(s) updating normally."), detail, "")


async def check_queue(items: list | None) -> dict:
    title = t("监控队列", "Monitoring queue")
    if not items:
        return _unknown("queue", title, t("缺少内部监控项 zabbix[queue]", "Internal item zabbix[queue] is missing"))
    keys = _by_key(items)
    total = _num((keys.get("zabbix[queue]") or {}).get("lastvalue"))
    late = _num((keys.get("zabbix[queue,10m]") or {}).get("lastvalue"))
    if total is None and late is None:
        return _unknown("queue", title, t("缺少 zabbix[queue] / zabbix[queue,10m]", "zabbix[queue] / zabbix[queue,10m] are missing"))
    detail = {"queue": total, "queue_over_10m": late}
    warn_n = _env_int("RST_OPS_QUEUE_10M_WARN", DEFAULT_QUEUE_10M_WARN)
    fail_n = _env_int("RST_OPS_QUEUE_10M_FAIL", DEFAULT_QUEUE_10M_FAIL)
    advice = t("在 Zabbix 前端「管理 → 队列」查看延迟最多的监控项类型与 proxy；"
               "通常是对应的 poller 进程不够（见进程繁忙度），或设备/proxy 不可达导致超时堆积。",
               "In the Zabbix frontend (Administration → Queue) find the item types and proxies with the "
               "most delay; usually too few pollers of that type (see process busy), or unreachable "
               "devices / proxies piling up timeouts.")
    if late is not None and late >= fail_n:
        return _result("queue", title, FAIL,
                       t(f"{int(late)} 个监控项延迟超过 10 分钟：这些指标的数据和触发器判断都已滞后。",
                         f"{int(late)} item(s) delayed over 10 minutes: their data and trigger evaluation are lagging."),
                       detail, advice)
    if late is not None and late >= warn_n:
        return _result("queue", title, WARN, t(f"{int(late)} 个监控项延迟超过 10 分钟。", f"{int(late)} item(s) delayed over 10 minutes."), detail, advice)
    return _result("queue", title, OK,
                   t(f"队列中 {int(total or 0)} 个监控项，无延迟超过 10 分钟的。",
                     f"{int(total or 0)} item(s) in the queue, none delayed over 10 minutes."), detail, "")


async def check_process_busy(items: list | None) -> dict:
    title = t("进程繁忙度", "Process busy")
    if not items:
        return _unknown("process_busy", title, t("缺少内部监控项 zabbix[process,*,avg,busy]", "Internal items zabbix[process,*,avg,busy] are missing"))
    warn_p = _env_int("RST_OPS_BUSY_WARN_PCT", DEFAULT_BUSY_WARN_PCT)
    fail_p = _env_int("RST_OPS_BUSY_FAIL_PCT", DEFAULT_BUSY_FAIL_PCT)
    procs: dict[str, float] = {}
    for it in items:
        m = _BUSY_RE.match(it.get("key_", ""))
        v = _num(it.get("lastvalue"))
        if m and v is not None:
            procs[m.group(1)] = round(v, 1)
    if not procs:
        return _unknown("process_busy", title, t("缺少 zabbix[process,*,avg,busy] 监控项", "zabbix[process,*,avg,busy] items are missing"))
    hot = {p: v for p, v in procs.items() if v >= warn_p}
    detail = {"busy_pct": dict(sorted(procs.items(), key=lambda kv: -kv[1]))}
    if not hot:
        top = max(procs.items(), key=lambda kv: kv[1])
        return _result("process_busy", title, OK,
                       t(f"所有进程繁忙度低于 {warn_p}%（最高：{top[0]} {top[1]}%）。",
                         f"All processes are below {warn_p}% busy (highest: {top[0]} {top[1]}%)."), detail, "")
    verdict = FAIL if max(hot.values()) >= fail_p else WARN
    listing = t("、", ", ").join(f"{p} {v}%" for p, v in sorted(hot.items(), key=lambda kv: -kv[1]))
    return _result("process_busy", title, verdict, t(f"繁忙进程：{listing}。", f"Busy processes: {listing}."), detail,
                   t("在 zabbix_server.conf 增加对应进程数（如 StartPollers、StartPollersUnreachable、"
                     "StartTrappers、StartPreprocessors、StartDBSyncers），重启 server 生效。"
                     "unreachable poller 繁忙通常意味着大量设备不可达，先查网络/接口而不是加进程；"
                     "history syncer 繁忙多是数据库写入慢。",
                     "Raise the matching process count in zabbix_server.conf (StartPollers, "
                     "StartPollersUnreachable, StartTrappers, StartPreprocessors, StartDBSyncers) and restart "
                     "the server. A busy unreachable poller usually means many devices are unreachable: check "
                     "the network / interfaces before adding processes. A busy history syncer usually means "
                     "slow database writes."))


async def check_cache_usage(items: list | None) -> dict:
    title = t("缓存使用率", "Cache usage")
    if not items:
        return _unknown("cache_usage", title, t("缺少内部监控项 zabbix[*cache,*,pused]", "Internal items zabbix[*cache,*,pused] are missing"))
    warn_p = _env_int("RST_OPS_CACHE_WARN_PCT", DEFAULT_CACHE_WARN_PCT)
    fail_p = _env_int("RST_OPS_CACHE_FAIL_PCT", DEFAULT_CACHE_FAIL_PCT)
    caches: dict[str, float] = {}
    params: dict[str, str] = {}
    for it in items:
        m = _CACHE_RE.match(it.get("key_", ""))
        v = _num(it.get("lastvalue"))
        if m and v is not None:
            label = _CACHE_NAMES.get(m.group(1))
            name = f"{t(*label) if label else m.group(1)}:{m.group(2)}"
            caches[name] = round(v, 1)
            params[name] = _CACHE_PARAM.get((m.group(1), m.group(2)), "")
    vc_mode = _num((_by_key(items).get("zabbix[vcache,cache,mode]") or {}).get("lastvalue"))
    if not caches and vc_mode is None:
        return _unknown("cache_usage", title, t("缺少缓存使用率监控项", "Cache usage items are missing"))
    detail = {"used_pct": caches, "value_cache_low_memory_mode": vc_mode == 1}
    hot = {c: v for c, v in caches.items() if v >= warn_p}
    if vc_mode == 1:
        return _result("cache_usage", title, FAIL,
                       t("值缓存已进入低内存模式：触发器计算会直接查数据库，server 和数据库压力都会陡增。",
                         "The value cache is in low-memory mode: trigger evaluation hits the database "
                         "directly, so server and database load climb sharply."),
                       detail, t("调大 zabbix_server.conf 的 ValueCacheSize 并重启 server。",
                                 "Raise ValueCacheSize in zabbix_server.conf and restart the server."))
    if not hot:
        return _result("cache_usage", title, OK, t(f"所有缓存使用率低于 {warn_p}%。", f"All caches are below {warn_p}% used."), detail, "")
    verdict = FAIL if max(hot.values()) >= fail_p else WARN
    listing = t("、", ", ").join(f"{c} {v}%" for c, v in hot.items())
    knobs = t("、", ", ").join(sorted({params[c] for c in hot if params.get(c)})) or t("对应缓存参数", "the matching cache size")
    return _result("cache_usage", title, verdict, t(f"缓存使用率偏高：{listing}。", f"High cache usage: {listing}."), detail,
                   t(f"调大 zabbix_server.conf 的 {knobs} 并重启 server。历史写缓存持续高通常是数据库写入跟不上，"
                     "先看 history syncer 繁忙度与数据库性能。",
                     f"Raise {knobs} in zabbix_server.conf and restart the server. A history write cache that "
                     "stays high usually means database writes cannot keep up: check history syncer busy and "
                     "database performance first."))


async def check_ha_nodes(_items: list | None = None) -> dict:
    title = t("HA 节点", "HA nodes")
    nodes, err = await probe.ha_nodes()
    if err:
        return _unknown("ha_nodes", title, t(f"{err}（hanode.get 需要超级管理员权限）", f"{err} (hanode.get needs Super admin rights)"))
    # Standalone (HANodeName unset) still has one ha_node row, with an empty name.
    if not nodes or all(not n.get("name") for n in nodes):
        return _result("ha_nodes", title, OK, t("未启用 HA 集群（单节点部署）。", "HA cluster not enabled (single-node deployment)."), {"nodes": []}, "")
    now = time.time()
    rows = [{"name": n.get("name"), "address": n.get("address"),
             "status": _HA_STATUS.get(str(n.get("status")), str(n.get("status"))),
             "lastaccess_age_s": int(now - (_num(n.get("lastaccess")) or now))}
            for n in nodes]
    detail = {"nodes": rows}
    active = [r for r in rows if r["status"] == "active"]
    down = [r["name"] for r in rows if r["status"] in ("unavailable", "stopped")]
    if not active:
        return _result("ha_nodes", title, FAIL,
                       t("HA 集群中没有 active 节点：监控已停止。", "No active node in the HA cluster: monitoring has stopped."),
                       detail,
                       t("在各节点执行 `zabbix_server -R ha_status` 查看状态，检查数据库连通性与 HANodeName 配置。",
                         "Run `zabbix_server -R ha_status` on each node, and check database connectivity and HANodeName."))
    if down:
        return _result("ha_nodes", title, WARN,
                       t(f"active 节点 {active[0]['name']}；以下节点不可用：{'、'.join(map(str, down))}，当前没有完整的故障切换能力。",
                         f"Active node {active[0]['name']}; unavailable: {', '.join(map(str, down))}. Failover is not fully available."),
                       detail,
                       t("检查这些节点上的 zabbix_server 进程；已退役的节点用 `zabbix_server -R ha_remove_node` 移除。",
                         "Check zabbix_server on those nodes; remove retired ones with `zabbix_server -R ha_remove_node`."))
    return _result("ha_nodes", title, OK,
                   t(f"HA 集群 {len(rows)} 个节点，active：{active[0]['name']}。",
                     f"HA cluster of {len(rows)} node(s), active: {active[0]['name']}."), detail, "")


async def check_proxies(_items: list | None = None) -> dict:
    title = t("Proxy 状态", "Proxy status")
    proxies, err = await probe.proxies()
    if err:
        return _unknown("proxies", title, err)
    if not proxies:
        return _result("proxies", title, OK, t("未配置 proxy。", "No proxy configured."), {"proxies": []}, "")
    warn_s = _env_int("RST_OPS_PROXY_WARN_S", DEFAULT_PROXY_WARN_S)
    fail_s = _env_int("RST_OPS_PROXY_FAIL_S", DEFAULT_PROXY_FAIL_S)
    now = time.time()
    rows, verdicts, problems = [], [], []
    for p in proxies:
        name = p.get("name") or p.get("host") or p.get("proxyid")
        last = _num(p.get("lastaccess")) or 0
        age = int(now - last) if last else None
        compat = str(p.get("compatibility", ""))
        v = OK
        if age is None or age >= fail_s:
            v = FAIL
            problems.append(t(f"{name} 失联" + (f" {age // 60} 分钟" if age else ""),
                              f"{name} lost" + (f" for {age // 60} min" if age else "")))
        elif age >= warn_s:
            v = WARN
            problems.append(t(f"{name} {age} 秒未通信", f"{name} silent for {age}s"))
        if compat == _PROXY_UNSUPPORTED:
            v = FAIL
            problems.append(t(f"{name} 版本 {p.get('version') or '?'} 不受 server 支持",
                              f"{name} version {p.get('version') or '?'} is not supported by the server"))
        elif compat == _PROXY_OUTDATED:
            v = _worst([v, WARN])
            problems.append(t(f"{name} 版本 {p.get('version') or '?'} 过旧", f"{name} version {p.get('version') or '?'} is outdated"))
        verdicts.append(v)
        rows.append({"name": name, "lastaccess_age_s": age, "version": p.get("version"),
                     "compatibility": compat, "verdict": v})
    detail = {"proxies": rows}
    worst = _worst(verdicts)
    if worst == OK:
        return _result("proxies", title, OK, t(f"{len(rows)} 个 proxy 均在线且版本兼容。", f"All {len(rows)} proxies are online and compatible."), detail, "")
    return _result("proxies", title, worst, t("；", "; ").join(problems) + t("。", "."), detail,
                   t("失联的 proxy 下所有设备的数据都会中断：检查 proxy 主机上的 zabbix_proxy 进程、"
                     "到 server 的网络（10051 端口）以及 proxy 配置的 Server/Hostname。"
                     "版本过旧的 proxy 在 7.0 下只能有限工作，需升级到与 server 相同的主版本。",
                     "Every device behind a lost proxy stops reporting: check the zabbix_proxy process on the "
                     "proxy host, the network to the server (port 10051) and the proxy's Server/Hostname. "
                     "Outdated proxies only partly work with 7.0; upgrade them to the server's major version."))


async def check_unsupported_items(_items: list | None = None) -> dict:
    title = t("不支持的监控项", "Unsupported items")
    counts, err = await probe.item_counts()
    if err:
        return _unknown("unsupported_items", title, err)
    enabled, bad = counts["enabled"], counts["unsupported"]
    top = sorted(counts["by_host"].items(), key=lambda kv: -kv[1])[:10]
    detail = {"enabled": enabled, "unsupported": bad, "top_hosts": [{"host": h, "count": n} for h, n in top]}
    if bad == 0:
        return _result("unsupported_items", title, OK, t(f"{enabled} 个启用的监控项全部受支持。", f"All {enabled} enabled items are supported."), detail, "")
    pct = round(bad / enabled * 100, 1) if enabled else 100.0
    detail["unsupported_pct"] = pct
    verdict = FAIL if pct >= _env_int("RST_OPS_UNSUPPORTED_FAIL_PCT", DEFAULT_UNSUPPORTED_FAIL_PCT) else WARN
    hosts = t("、", ", ").join(f"{h}({n})" for h, n in top[:5])
    return _result("unsupported_items", title, verdict,
                   t(f"{bad} 个监控项不受支持（占启用监控项 {pct}%），集中在：{hosts}。",
                     f"{bad} item(s) unsupported ({pct}% of enabled items), mostly on: {hosts}."), detail,
                   t("不支持的监控项照样占用 poller 时间并每隔 UnavailableDelay 重试。"
                     "在「数据采集 → 监控项」按状态筛选查看错误原因：常见是 SNMP OID 不存在、"
                     "agent 版本不支持该 key 或权限不足；确实不需要的监控项应在模板中禁用。",
                     "Unsupported items still take poller time and are retried every UnavailableDelay. "
                     "Filter Data collection → Items by state to see why: usually a missing SNMP OID, an "
                     "agent that does not support the key, or missing permissions. Disable items you do "
                     "not need in the template."))


_CHECKS = (
    check_server_version,
    check_self_monitoring,
    check_queue,
    check_process_busy,
    check_cache_usage,
    check_ha_nodes,
    check_proxies,
    check_unsupported_items,
)


async def run_all() -> dict:
    # Internal items are fetched once and shared by the four checks that read them.
    items, items_err = await probe.internal_items()
    if items_err:
        logger.warning("internal_items_unavailable", extra={"error": items_err})
    results = [await _safe_run(fn, items) for fn in _CHECKS]

    counts = {OK: 0, WARN: 0, FAIL: 0, UNKNOWN: 0}
    for r in results:
        counts[r["verdict"]] += 1
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "server_host": probe.server_host(),
        "verdict": _worst([r["verdict"] for r in results]),
        "counts": counts,
        "checks": results,
    }


async def _safe_run(fn, items: list | None) -> dict:
    # One check's bug (or an odd RPC response shape) must not take down the report.
    try:
        return await fn(items)
    except Exception as e:  # noqa: BLE001
        logger.warning("check_failed", extra={"check": fn.__name__, "error": str(e)})
        return _unknown(fn.__name__.removeprefix("check_"), fn.__name__, t("内部错误，详见服务端日志", "Internal error, see the server log"))
