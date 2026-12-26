# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Problem batch triage: cluster pending Zabbix problems by (trigger, host),
ask LLM to score + rank + recommend per cluster, return a prioritized list.

Alert storms are collapsed first (correlation.py): clusters on downstream
"symptom" hosts of a correlated incident are not scored individually; the
incident and its root cluster carry them. Correlation is best-effort — with no
incidents found (or it failing) triage behaves exactly as before.
"""

import json
import logging
import time
from typing import Any

from fastapi import HTTPException

from . import correlation
from .zabbix_client import get_client, resolve_group_ids, severity_int
from .field_masking import mask_doc
from .llm import _parse_json
from .llm_router import get_router
from . import content_store
from .prompts import TRIAGE_SYSTEM_PROMPT, build_triage_prompt
from .rag import augment_prompt

logger = logging.getLogger("rst.triage")

_LEVELS = ["info", "low", "medium", "high", "critical"]
_VALID_SEVERITY = set(_LEVELS)

# How a Zabbix problem/event identifies its "rule" (the trigger) and subject.
_RULE_FIELDS = [
    "name",          # trigger / problem name
    "objectid",      # triggerid
]

_SUBJECT_FIELDS = [
    "_host",         # flattened from hosts[0].name (see _cluster_alerts)
    "host.name", "hostname", "host",
]


async def triage_alerts(
    alerts: list[dict[str, Any]] | None = None,
    *,
    index: str | None = None,
    query: dict[str, Any] | None = None,
    window_minutes: int = 60,
    max_alerts: int = 100,
    max_clusters_to_llm: int = 30,
) -> dict[str, Any]:
    """Triage a batch of pending alerts. Either pass `alerts` directly, or pass
    `index` (+ optional `query` / `window_minutes`) to fetch from ES.
    """
    if alerts is None:
        if not index:
            raise HTTPException(status_code=400, detail="alerts or index is required")
        alerts = await _fetch_alerts(index, query, window_minutes, max_alerts)

    if not isinstance(alerts, list):
        raise HTTPException(status_code=400, detail="alerts must be a list")
    if len(alerts) > max_alerts:
        raise HTTPException(
            status_code=400,
            detail=f"too many alerts: {len(alerts)} > cap {max_alerts}",
        )

    alerts = await _with_hosts(alerts)
    incidents = await correlation.correlate_events(alerts)
    prepared = _prepare(alerts, max_clusters_to_llm, incidents)
    if "short" in prepared:
        return prepared["short"]
    prepared["user"] = await augment_prompt(prepared["user"], top_k=3)

    try:
        resp, _provider = await get_router().chat_completion(
            messages=[
                {"role": "system", "content": content_store.get("prompt.triage.system", TRIAGE_SYSTEM_PROMPT)},
                {"role": "user", "content": prepared["user"]},
            ],
            temperature=0,
        )
        payload = _parse_json(resp.choices[0].message.content or "")
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001 — any model failure degrades, never empties the page
        logger.warning("triage LLM unavailable, returning unscored result: %s", e)
        return degraded(prepared["ctx"])
    return finalize(payload, prepared["ctx"])


def _prepare(
    alerts: list[dict[str, Any]], max_clusters_to_llm: int,
    incidents: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Cluster + pick the batch to score. Returns {"short": result} when there
    is nothing to send to the LLM, else {"system","user","ctx"}."""
    incidents = incidents or []
    clusters = _cluster_alerts(alerts)
    total_clusters = len(clusters)
    # host name → (incident, is_root). Symptom-host clusters are collapsed into
    # their incident; root-host clusters are scored first.
    role: dict[str, tuple[dict[str, Any], bool]] = {}
    for inc in incidents:
        for h in inc.get("symptom_hosts") or []:
            role.setdefault(str(h), (inc, False))
        role[str(inc["root"]["host"])] = (inc, True)
    collapsed = [c for c in clusters if c["subject_value"] in role and not role[c["subject_value"]][1]]
    kept = [c for c in clusters if not (c["subject_value"] in role and not role[c["subject_value"]][1])]
    sorted_clusters = sorted(
        kept, key=lambda c: (not role.get(c["subject_value"], (None, False))[1], -c["count"]))
    to_score = sorted_clusters[:max_clusters_to_llm]
    skipped = sorted_clusters[max_clusters_to_llm:]
    truncated = len(skipped) > 0
    if not to_score:
        return {"short": {
            "total_alerts": len(alerts), "total_clusters": 0,
            "scored_clusters": 0, "truncated": False, "clusters": [],
        }}
    user_prompt = build_triage_prompt([_cluster_to_llm_payload(c) for c in to_score])
    root_cids: dict[str, list[str]] = {}
    for c in to_score:
        inc, is_root = role.get(c["subject_value"], (None, False))
        if is_root:
            root_cids.setdefault(inc["incident_id"], []).append(c["cluster_id"])
    if incidents:
        user_prompt += _incident_context(incidents, root_cids, collapsed, role)
    return {
        "system": content_store.get("prompt.triage.system", TRIAGE_SYSTEM_PROMPT),
        "user": user_prompt,
        "ctx": {
            "to_score": to_score, "total_clusters": total_clusters,
            "truncated": truncated, "skipped": skipped, "total_alerts": len(alerts),
            "incidents": incidents, "collapsed": collapsed, "role": role,
            "root_cids": root_cids,
        },
    }


def _incident_context(incidents, root_cids, collapsed, role) -> str:
    """Prompt addendum: which clusters are storm roots and how much was folded
    under them. Refers to cluster ids only — no new entity values reach the LLM."""
    folded: dict[str, int] = {}
    for c in collapsed:
        iid = role[c["subject_value"]][0]["incident_id"]
        folded[iid] = folded.get(iid, 0) + c["count"]
    lines = []
    for inc in incidents:
        cids = root_cids.get(inc["incident_id"])
        if cids:
            lines.append(
                f"- cluster {', '.join(cids)} 判定为告警风暴根因（依据：{inc['basis']}，"
                f"置信度 {inc['confidence']}），下游 {inc['hosts_affected'] - 1} 台主机的 "
                f"{folded.get(inc['incident_id'], 0)} 条问题已收敛、不单独列出。"
            )
    if not lines:
        return ""
    return "\n已识别的告警风暴（根因 cluster 应优先处置，建议里说明下游影响）：\n" + "\n".join(lines) + "\n"


async def prepare(
    alerts: list[dict[str, Any]] | None = None, *, index: str | None = None,
    query: dict[str, Any] | None = None, window_minutes: int = 60,
    max_alerts: int = 100, max_clusters_to_llm: int = 30,
) -> dict[str, Any]:
    """Async prepare for the streaming path: fetches alerts if needed, then
    clusters + builds the prompt (with RAG augmentation)."""
    if alerts is None:
        if not index:
            raise HTTPException(status_code=400, detail="alerts or index is required")
        alerts = await _fetch_alerts(index, query, window_minutes, max_alerts)
    if not isinstance(alerts, list):
        raise HTTPException(status_code=400, detail="alerts must be a list")
    if len(alerts) > max_alerts:
        raise HTTPException(status_code=400, detail=f"too many alerts: {len(alerts)} > cap {max_alerts}")
    alerts = await _with_hosts(alerts)
    incidents = await correlation.correlate_events(alerts)
    prepared = _prepare(alerts, max_clusters_to_llm, incidents)
    if "short" not in prepared:
        prepared["user"] = await augment_prompt(prepared["user"], top_k=3)
    return prepared


# Zabbix severity 0-5 → triage severity, used when the model could not score.
_ZBX_TO_TRIAGE = ["info", "info", "low", "medium", "high", "critical"]


def degraded(ctx: dict[str, Any]) -> dict[str, Any]:
    """Result without the model: same clusters and correlated incidents (root
    device, collapsed problems, blast radius), severity taken from Zabbix and
    ranked root-first, then by severity and count. The UI shows its own
    "AI scoring unavailable" notice; the provider error stays in the log."""
    role = ctx.get("role") or {}
    order = sorted(
        ctx["to_score"],
        key=lambda c: (
            not role.get(c["subject_value"], (None, False))[1],
            -severity_int((c.get("_latest_src") or {}).get("severity")),
            -c["count"],
        ),
    )
    scores = {
        "clusters": [
            {"cluster_id": c["cluster_id"], "priority_rank": i,
             "severity": _ZBX_TO_TRIAGE[severity_int((c.get("_latest_src") or {}).get("severity"))]}
            for i, c in enumerate(order, 1)
        ]
    }
    result = finalize(scores, ctx)
    result["scored_clusters"] = 0
    result["degraded"] = True
    result["degraded_reason"] = "llm_unavailable"
    return result


def finalize(payload: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    """Merge LLM scores back onto clusters + renormalize ranks."""
    to_score = ctx["to_score"]
    scored_by_id = _index_llm_scores(payload)
    roots = {cid for cids in (ctx.get("root_cids") or {}).values() for cid in cids}
    out_clusters = [_merge_cluster(c, scored_by_id.get(c["cluster_id"]), c["cluster_id"] in roots) for c in to_score]
    out_clusters = _renormalize_ranks(out_clusters, roots)
    out_clusters.sort(key=lambda c: c["priority_rank"])
    result: dict[str, Any] = {
        "total_alerts": ctx["total_alerts"],
        "total_clusters": ctx["total_clusters"],
        "scored_clusters": len(out_clusters),
        "truncated": ctx["truncated"],
        "clusters": out_clusters,
    }
    incidents = ctx.get("incidents") or []
    if incidents:
        by_id = {c["cluster_id"]: c for c in out_clusters}
        folded: dict[str, list[dict[str, Any]]] = {}
        for c in ctx["collapsed"]:
            folded.setdefault(ctx["role"][c["subject_value"]][0]["incident_id"], []).append(c)
        out_incidents = []
        for inc in incidents:
            iid = inc["incident_id"]
            cids = ctx["root_cids"].get(iid, [])
            members = folded.get(iid, [])
            for cid in cids:
                by_id[cid]["incident_id"] = iid
                by_id[cid]["is_root_cause"] = True
                by_id[cid]["symptom_hosts"] = inc["hosts_affected"] - 1
            # The card shows the root clusters' final severity, the one the queue shows
            # for the same rows (Zabbix's own level of the members is `max_severity`).
            sevs = [by_id[cid]["severity"] for cid in cids] + [inc["max_severity"]]
            out_incidents.append({
                **{k: v for k, v in inc.items() if k not in ("eventids", "symptom_hostids")},
                "severity": max(sevs, key=_LEVELS.index),
                "root_cluster_ids": cids,
                "collapsed_cluster_ids": [c["cluster_id"] for c in members][:500],
                "collapsed_alerts": sum(c["count"] for c in members),
            })
        result["incidents"] = out_incidents
        result["collapsed_clusters"] = len(ctx["collapsed"])
    else:
        result["incidents"] = []
        result["collapsed_clusters"] = 0
    if ctx["truncated"]:
        result["skipped_clusters"] = [
            {"cluster_id": c["cluster_id"], "count": c["count"], "reason": "exceeded LLM batch cap"}
            for c in ctx["skipped"]
        ]
    return result


# problem.get-only keys that event.get rejects with "unexpected parameter".
_EVENT_GET_INCOMPATIBLE = ("method", "recent")
# Set by the server: what is read, in which shape and how much. Host groups are
# handled in _fetch_alerts, because an unscoped request may narrow them.
_FIXED_PARAMS = ("source", "object", "output", "limit", "countOutput", "groupBy", "preservekeys", "editable")


def _normalize_query_overrides(query: dict[str, Any]) -> dict[str, Any]:
    """Turn a user QUERY override into valid event.get params.

    Tolerates a JSON-RPC style envelope ({"method": ..., "params": {...}}) by
    unwrapping `params`, and drops problem.get-only keys that event.get rejects.
    """
    inner = query.get("params")
    overrides = inner if isinstance(inner, dict) else query
    return {k: v for k, v in overrides.items()
            if k not in _EVENT_GET_INCOMPATIBLE and k not in _FIXED_PARAMS
            and not str(k).lower().startswith("select")}


# `index` value meaning "every allowed host group" (TriageBatchRequest.all_groups).
ALL_GROUPS = "*all-allowed-groups*"


async def _scope_group_ids(index: str) -> list[str] | None:
    """Group ids to filter on; None = unscoped (all groups, no whitelist)."""
    if index == ALL_GROUPS:
        from . import index_whitelist
        return await index_whitelist.allowed_groupids()
    return await resolve_group_ids(index)


async def _with_hosts(alerts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Caller-supplied problem.get rows (chat → 送去分诊) carry no `hosts`, so
    clustering saw subject "unknown" and correlation found no storm. Look the
    hosts up by eventid (event.get supports selectHosts), inside the allowed
    groups only. Best-effort: on failure the alerts go on unchanged."""
    def src(a: dict[str, Any]) -> dict[str, Any]:
        s = a.get("_source") if isinstance(a, dict) and isinstance(a.get("_source"), dict) else a
        return s if isinstance(s, dict) else {}
    missing = sorted({str(src(a).get("eventid")) for a in alerts
                      if isinstance(a, dict) and src(a).get("eventid") and not src(a).get("hosts")})
    if not missing:
        return alerts
    try:
        group_ids = await _scope_group_ids(ALL_GROUPS)
        rows = await get_client().call("event.get", {
            "eventids": missing, "output": ["eventid"], "selectHosts": ["hostid", "name"],
            **({"groupids": group_ids} if group_ids is not None else {}),
        }) or []
    except Exception as e:  # noqa: BLE001
        logger.warning("triage_host_lookup_failed: %s", e)
        return alerts
    hosts = {str(r.get("eventid")): r.get("hosts") for r in rows if r.get("hosts")}
    out = []
    for a in alerts:
        s = src(a)
        h = hosts.get(str(s.get("eventid"))) if not s.get("hosts") else None
        if not h:
            out.append(a)
        elif isinstance(a.get("_source"), dict):
            out.append({**a, "_source": {**s, "hosts": h}})
        else:
            out.append({**a, "hosts": h})
    return out


async def _fetch_alerts(
    index: str, query: dict[str, Any] | None, window_minutes: int, max_alerts: int
) -> list[dict[str, Any]]:
    """Fetch problem events for a host group via Zabbix event.get: those that
    started inside the window plus problems still open that started before it
    (an outage that began yesterday is still an outage).

    event.get (not problem.get) is used because it supports selectHosts, so the
    cluster subject can be the host name; problem.get only supplies the eventids
    of the open problems.
    """
    cli = get_client()
    group_ids = await _scope_group_ids(index)
    scope = {"groupids": group_ids} if group_ids is not None else {}
    window_start = int(time.time() - window_minutes * 60)
    params: dict[str, Any] = {
        "output": ["eventid", "objectid", "name", "severity", "clock", "value", "r_eventid"],
        "source": 0,        # trigger events
        "object": 0,        # trigger
        "value": 1,         # problem (not recovery)
        **scope,
        "selectHosts": ["hostid", "name"],
        "selectTags": "extend",
        "sortfield": ["clock", "eventid"],
        "sortorder": "DESC",
        "limit": max_alerts,
        "time_from": window_start,
    }
    overrides = _normalize_query_overrides(query) if isinstance(query, dict) else {}
    # Allow the caller to override / add filters (e.g. severities).
    params.update(overrides)
    params.update(scope)  # never a caller's own groupids: that would leave the allowed groups
    try:
        events = list(await cli.call("event.get", params) or [])
        open_ids = [p.get("eventid") for p in await cli.call("problem.get", {
            "output": ["eventid"], "source": 0, "object": 0, **scope,
            "time_till": window_start, "sortfield": ["eventid"], "sortorder": "DESC",
            "limit": max_alerts,
        }) or [] if p.get("eventid")]
        seen = {str(e.get("eventid")) for e in events}
        open_ids = [i for i in open_ids if str(i) not in seen]
        if open_ids:
            older = {k: v for k, v in params.items() if k not in ("time_from", "time_till")}
            older["eventids"] = open_ids
            events += await cli.call("event.get", older) or []
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Zabbix event.get failed: {e}")
    events.sort(key=lambda e: (int(e.get("clock") or 0), str(e.get("eventid") or "")), reverse=True)
    return [{"_id": e.get("eventid"), "_source": e} for e in events[:max_alerts]]


def _cluster_alerts(alerts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    buckets: dict[tuple[str, str], dict[str, Any]] = {}
    for a in alerts:
        src = a.get("_source") if isinstance(a, dict) and "_source" in a else a
        if not isinstance(src, dict):
            src = {}
        # Flatten the Zabbix host name (hosts:[{name}]) so it can be a subject.
        if "_host" not in src:
            hosts = src.get("hosts")
            if isinstance(hosts, list) and hosts and isinstance(hosts[0], dict):
                src["_host"] = hosts[0].get("name", "")
        rule_id = _first_nonempty(src, _RULE_FIELDS) or "unknown"
        subject_field, subject_value = _pick_subject(src)
        key = (str(rule_id), str(subject_value))
        bucket = buckets.get(key)
        ts = src.get("clock") or src.get("@timestamp")
        if bucket is None:
            bucket = {
                "cluster_id": f"{rule_id}__{subject_value}",
                "rule_id": str(rule_id),
                "subject_field": subject_field or "",
                "subject_value": str(subject_value),
                "count": 0,
                "alert_ids": [],
                "first_seen": ts,
                "last_seen": ts,
                "_subjects": set(),
                "_latest_src": src,
                "_latest_ts": ts,
            }
            buckets[key] = bucket
        bucket["count"] += 1
        if a.get("_id") and len(bucket["alert_ids"]) < 20:
            bucket["alert_ids"].append(str(a["_id"]))
        if subject_value:
            bucket["_subjects"].add(str(subject_value))
        if ts and (bucket["first_seen"] is None or ts < bucket["first_seen"]):
            bucket["first_seen"] = ts
        if ts and (bucket["last_seen"] is None or ts > bucket["last_seen"]):
            bucket["last_seen"] = ts
        if ts and (bucket["_latest_ts"] is None or ts >= bucket["_latest_ts"]):
            bucket["_latest_ts"] = ts
            bucket["_latest_src"] = src

    return list(buckets.values())


def _cluster_to_llm_payload(cluster: dict[str, Any]) -> dict[str, Any]:
    masked = mask_doc(cluster.get("_latest_src") or {})
    sample_json = json.dumps(masked, ensure_ascii=False)[:1500]
    others = sorted(s for s in cluster["_subjects"] if s != cluster["subject_value"])[:3]
    return {
        "cluster_id": cluster["cluster_id"],
        "count": cluster["count"],
        "rule_id": cluster["rule_id"],
        "subject_field": cluster["subject_field"],
        "subject_value": cluster["subject_value"],
        "sample_alert": sample_json,
        "other_subjects": others,
    }


def _index_llm_scores(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    items = payload.get("clusters") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        return out
    for item in items:
        if not isinstance(item, dict):
            continue
        cid = item.get("cluster_id")
        if isinstance(cid, str) and cid:
            out[cid] = item
    return out


def _merge_cluster(cluster: dict[str, Any], score: dict[str, Any] | None, is_root: bool = False) -> dict[str, Any]:
    score = score or {}
    sev = score.get("severity")
    if not isinstance(sev, str) or sev not in _VALID_SEVERITY:
        sev = "info"
    # The trigger's severity is the ops team's call: the model may raise it one
    # level, no more (an Info "/etc/passwd changed" must not outrank an outage).
    # A storm root is exempt: its weight comes from the downstream problems it carries.
    if not is_root:
        zbx = _ZBX_TO_TRIAGE[severity_int((cluster.get("_latest_src") or {}).get("severity"))]
        sev = _LEVELS[min(_LEVELS.index(sev), _LEVELS.index(zbx) + 1)]
    rank = score.get("priority_rank")
    if not isinstance(rank, int) or rank < 1:
        rank = 9999
    return {
        "cluster_id": cluster["cluster_id"],
        "rule_id": cluster["rule_id"],
        "subject_field": cluster["subject_field"],
        "subject_value": cluster["subject_value"],
        "count": cluster["count"],
        "alert_ids": cluster["alert_ids"],
        "first_seen": cluster["first_seen"],
        "last_seen": cluster["last_seen"],
        "severity": sev,
        "priority_rank": rank,
        "recommendation": _clip(score.get("recommendation"), 400),
        "is_likely_fp": bool(score.get("is_likely_fp", False)),
        "fp_reason": _clip(score.get("fp_reason"), 400),
        "attack_intent": _clip(score.get("attack_intent") or "unknown", 60),
    }


def _renormalize_ranks(clusters: list[dict[str, Any]], roots: set[str] = frozenset()) -> list[dict[str, Any]]:
    # Storm roots first (their downstream problems are folded into them), then final severity
    # (after the cap, so a capped group can't keep the model's top rank), then the model's order.
    ordered = sorted(clusters, key=lambda c: (c["cluster_id"] not in roots, -_LEVELS.index(c["severity"]),
                                              c["priority_rank"], -c["count"]))
    for i, c in enumerate(ordered, 1):
        c["priority_rank"] = i
    return ordered


def _first_nonempty(src: dict[str, Any], fields: list[str]) -> str | None:
    for f in fields:
        v = _get_nested(src, f)
        if v is not None and str(v).strip():
            return str(v)
    return None


def _pick_subject(src: dict[str, Any]) -> tuple[str | None, str]:
    for f in _SUBJECT_FIELDS:
        v = _get_nested(src, f)
        if v is not None and str(v).strip():
            return f, str(v)
    return None, "unknown"


def _get_nested(obj: dict[str, Any], path: str) -> Any:
    cur: Any = obj
    for p in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(p)
    return cur


def _clip(s: Any, max_len: int) -> str:
    s = "" if s is None else str(s)
    if len(s) <= max_len:
        return s
    return s[: max_len - 1] + "…"
