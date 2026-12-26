# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Source A — incremental poll of Zabbix problem events.

Each tick asks ``event.get`` for trigger problem events with
``eventid_from = cursor + 1`` (sorted by eventid asc, bounded pages), stores +
streams each new one, then advances a persisted eventid cursor. Eventids are
monotonic in Zabbix, so unlike a timestamp cursor there are no boundary ties.
A second, cheap call flips stored problems to ``resolved`` once Zabbix reports a
recovery event for them.

On by default (read-only, one small call per tick); RST_ALERT_INGEST_POLL=0
turns it off. ``handle_new_alert`` is shared with source B (webhook).
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from typing import Any

from .. import index_whitelist
from ..zabbix_client import configured as zabbix_configured, get_client, resolve_group_ids
from . import broker, store
from . import summarize as _summ
from .summarize import summarize as summarize_alert

logger = logging.getLogger("rst.alerts.ingest")

_CURSOR = "event_poll"
_BATCH = 200
_MAX_PAGES_PER_TICK = 10
_LOOKBACK_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
_task: asyncio.Task | None = None
_last: dict[str, Any] = {"tick_at": None, "error": None, "new": 0}


def poll_enabled() -> bool:
    return os.environ.get("RST_ALERT_INGEST_POLL", "1").strip().lower() not in ("0", "false", "no", "off")


def _interval() -> float:
    try:
        v = float(os.environ.get("RST_ALERT_INGEST_INTERVAL_SECONDS", "15"))
        return v if v >= 3 else 15.0
    except (TypeError, ValueError):
        return 15.0


def _groups() -> list[str]:
    return [g.strip() for g in os.environ.get("RST_ALERT_INGEST_GROUPS", "").split(",") if g.strip()]


def _cold_start_from() -> int:
    """time_from for the very first tick (no cursor yet). RST_ALERT_INGEST_LOOKBACK
    (e.g. ``24h``, ``7d``) widens the default one hour."""
    raw = os.environ.get("RST_ALERT_INGEST_LOOKBACK", "").strip()
    secs = 3600
    m = re.fullmatch(r"(\d+)([smhdw])", raw)
    if m:
        secs = int(m.group(1)) * _LOOKBACK_UNITS[m.group(2)]
    elif raw:
        logger.warning("alert_ingest_lookback_invalid: %s", raw)
    return int(time.time() - secs)


def summary_concurrency() -> int:
    try:
        v = int(os.environ.get("RST_ALERT_INGEST_CONCURRENCY", "4"))
    except (TypeError, ValueError):
        return 4
    return v if 1 <= v <= 32 else 4


def summary_budget_s() -> float:
    """Time budget for LLM summaries per tick / per webhook request. Past it,
    alerts are still stored and streamed, just without a summary — a missing
    summary beats a webhook retry storm or a stalled poll."""
    try:
        v = float(os.environ.get("RST_ALERT_INGEST_BUDGET_S", "20"))
    except (TypeError, ValueError):
        return 20.0
    return v if v > 0 else 20.0


_SKIP_WINDOW_S = 3600.0
_summary_skipped: list[float] = []


def _note_summary_skipped() -> None:
    now = time.time()
    _summary_skipped.append(now)
    while _summary_skipped and _summary_skipped[0] < now - _SKIP_WINDOW_S:
        _summary_skipped.pop(0)


_whitelist_dropped = {"total": 0, "last_at": None}


def note_whitelist_dropped(n: int) -> None:
    """Webhook alerts refused at ingest because their host is outside RST_INDEX_WHITELIST."""
    if n > 0:
        _whitelist_dropped["total"] += n
        _whitelist_dropped["last_at"] = time.time()


def summary_skipped_recent() -> int:
    cutoff = time.time() - _SKIP_WINDOW_S
    return sum(1 for t in _summary_skipped if t >= cutoff)


# ───────────────────────── storms: one summary per incident ─────────────────────────

# hostid → (incident summary, expires). A storm that trickles in one webhook
# request per alert reuses the summary of the incident its host already joined.
# ponytail: per-process memory; another worker just summarises once more.
_recent_storms: dict[str, tuple[str, float]] = {}


def _as_event(a: dict[str, Any]) -> dict[str, Any]:
    """Normalised alert → the event.get shape correlation understands."""
    return {"eventid": a.get("eventid"), "objectid": a.get("triggerid"), "name": a.get("rule_name"),
            "severity": a.get("zabbix_severity"), "clock": a.get("clock"),
            "hosts": [{"hostid": a.get("hostid") or "", "name": a.get("host") or ""}]}


async def storm_summaries(alerts: list[dict[str, Any]]) -> dict[str, str]:
    """alert_id → shared summary for alerts that belong to a multi-host incident.

    One LLM call per correlated incident instead of one per alert; alerts not in
    any incident are absent (the caller summarises them one by one as before).
    """
    if not _summ.enabled():
        return {}
    from .. import correlation

    now = time.time()
    for hid in [h for h, (_, exp) in _recent_storms.items() if exp < now]:
        _recent_storms.pop(hid, None)
    out: dict[str, str] = {}
    fresh: list[dict[str, Any]] = []
    for a in alerts:
        if a.get("status") != "problem" or not a.get("alert_id"):
            continue
        hit = _recent_storms.get(str(a.get("hostid") or ""))
        if hit:
            out[a["alert_id"]] = hit[0]
        else:
            fresh.append(a)
    if len({a.get("hostid") or a.get("host") for a in fresh}) < 2:
        return out
    by_event = {str(a.get("eventid")): a for a in fresh}
    for inc in await correlation.correlate_events([_as_event(a) for a in fresh]):
        members = [by_event[e] for e in inc.get("eventids") or [] if e in by_event]
        if len(members) < 2:
            continue
        text = await _summ.summarize_incident(inc, members)
        for m in members:
            out[m["alert_id"]] = text
        if text:
            root = (inc.get("root") or {}).get("hostid")
            for hid in [root, *(inc.get("symptom_hostids") or [])]:
                if hid:
                    _recent_storms[str(hid)] = (text, now + correlation.window_seconds())
        logger.info("alert_storm_summarised: incident=%s alerts=%s", inc.get("incident_id"), len(members))
    return out


async def ingest_alerts(alerts: list[dict[str, Any]], *, in_budget) -> int:
    """Store a batch: storms get one shared summary, the rest one each while
    ``in_budget()`` holds. Returns how many were new."""
    shared = await storm_summaries(alerts) if in_budget() else {}
    new = 0
    for alert in alerts:
        if alert.get("alert_id") in shared:
            alert["summary"] = shared[alert["alert_id"]]
            ok = await handle_new_alert(alert, summarize=False)
        else:
            ok = await handle_new_alert(alert, summarize=in_budget())
        new += 1 if ok else 0
    return new


async def handle_new_alert(alert: dict[str, Any], *, summarize: bool = True) -> bool:
    """Store (deduped) → stream → dispatch. Returns True if new.

    A recovery for an already-stored problem flips that row to resolved and
    streams the update instead (returns False: nothing new was ingested).
    """
    alert_id = alert.get("alert_id") or ""
    if await store.exists(alert_id):
        if alert.get("status") == "resolved" and await store.mark_resolved(alert_id, alert.get("resolved_at")):
            updated = await store.get_alert(alert_id)
            if updated:
                updated.pop("raw", None)
                broker.publish(updated)
        return False
    if summarize and not alert.get("summary"):
        alert["summary"] = await summarize_alert(alert)
    elif not alert.get("summary"):
        alert["summary_skipped"] = True
        _note_summary_skipped()
    if not await store.store_alert(alert):
        return False
    broker.publish({k: v for k, v in alert.items() if k != "raw"})
    try:
        # be-notify-update track owns notify; dispatch when it exists.
        from ..notify import outbox  # type: ignore[attr-defined]
        await outbox.dispatch_alert(alert, alert_id)
    except ImportError:
        pass
    except Exception as e:  # noqa: BLE001
        logger.warning("alert_dispatch_failed: %s", e)
    return True


async def scope_groupids() -> tuple[list[str] | None, str | None]:
    """(groupids, error). groupids None = all host groups.

    With a host-group whitelist active, polling "everything" would stream
    problems from groups the operator excluded, so it then requires
    RST_ALERT_INGEST_GROUPS and filters it through the whitelist."""
    names = _groups()
    wl = index_whitelist.get()
    if not names:
        if wl.is_active():
            return [], "主机组白名单已启用，请用 RST_ALERT_INGEST_GROUPS 指定要接入的主机组"
        return None, None
    allowed = [n for n in names if wl.is_allowed(n)]
    if not allowed:
        return [], "RST_ALERT_INGEST_GROUPS 中的主机组都不在白名单内"
    ids: list[str] = []
    for n in allowed:
        ids += await resolve_group_ids(n)
    if not ids:
        return [], f"Zabbix 中找不到主机组：{', '.join(allowed)}"
    return sorted(set(ids)), None


async def tick() -> int:
    """One poll pass. Returns count of new alerts ingested. Exposed for tests."""
    if not poll_enabled():
        return 0
    groupids, err = await scope_groupids()
    if err:
        _last["error"] = err
        return 0
    cursor = await store.get_cursor(_CURSOR)
    cli = get_client()
    deadline = time.monotonic() + summary_budget_s()
    new_count = 0
    last_id = int(cursor) if cursor and cursor.isdigit() else None

    for _page in range(_MAX_PAGES_PER_TICK):
        params: dict[str, Any] = {
            "output": ["eventid", "objectid", "name", "severity", "clock", "value",
                       "r_eventid", "acknowledged", "opdata"],
            "source": 0, "object": 0, "value": 1,
            "selectHosts": ["hostid", "name"],
            "selectTags": "extend",
            "sortfield": ["eventid"], "sortorder": "ASC",
            "limit": _BATCH,
        }
        if last_id is not None:
            params["eventid_from"] = last_id + 1
        else:
            params["time_from"] = _cold_start_from()
        if groupids:
            params["groupids"] = groupids
        events = await cli.call("event.get", params) or []
        # Background poller: not route-bound, so no rate-limit bucket applies; summary spend is bounded by the per-cycle
        # deadline, RST_ALERT_SUMMARY / RST_ALERT_SUMMARY_MIN_SEVERITY, and one
        # summary per correlated incident during a storm.
        new_count += await ingest_alerts([store.normalize(ev, origin="poll") for ev in events],
                                         in_budget=lambda: time.monotonic() < deadline)
        for ev in events:
            try:
                last_id = max(last_id or 0, int(ev.get("eventid")))
            except (TypeError, ValueError):
                pass
        if last_id is not None and str(last_id) != cursor:
            await store.set_cursor(_CURSOR, str(last_id))
            cursor = str(last_id)
        if len(events) < _BATCH:
            break
    else:
        logger.warning("ingest_page_cap_reached: new=%s", new_count)

    await _sweep_resolved(cli)
    if new_count:
        logger.info("ingest_tick: new=%s", new_count)
    return new_count


async def note_acknowledged(eventids: list[str]) -> None:
    """Persist an acknowledgement made through this gateway and push the rows.

    Called after Zabbix has already accepted the ack. A failure here must not
    be reported as a failed ack — the next poll sweep reconciles the flag.
    """
    for row in await store.mark_acknowledged(eventids):
        broker.publish(row)


async def _sweep_resolved(cli) -> None:
    """Mark stored problems resolved, and mirror Zabbix's acknowledged flag.

    Acknowledgement is not sticky in one direction: an operator can also clear
    it in the Zabbix UI. Each sweep writes whichever value Zabbix has now,
    unless this process acknowledged the event after the snapshot was taken.
    """
    observed_at = time.time()
    ids = await store.open_eventids()
    rows: list[dict[str, Any]] = []
    # Chunked so problems beyond the newest 500 still get resolved in a storm.
    for i in range(0, len(ids), 500):
        rows += await cli.call("event.get", {"eventids": ids[i:i + 500],
                                             "output": ["eventid", "r_eventid", "acknowledged"]}) or []
    states: dict[str, bool] = {}
    for r in rows:
        eid = str(r.get("eventid") or "")
        if eid:
            states[eid] = str(r.get("acknowledged") or "0") == "1"
        if str(r.get("r_eventid") or "0") != "0":
            aid = f"zbx-{r.get('eventid')}"
            if await store.mark_resolved(aid):
                updated = await store.get_alert(aid)
                if updated:
                    updated.pop("raw", None)
                    broker.publish(updated)
    for updated in await store.sync_acknowledged(states, observed_at=observed_at):
        broker.publish(updated)


async def status() -> dict[str, Any]:
    """Live ingest posture for the GUI config block."""
    try:
        cursor = await store.get_cursor(_CURSOR)
    except Exception:  # noqa: BLE001
        cursor = None
    try:
        scope_error = (await scope_groupids())[1]
    except Exception as e:  # noqa: BLE001 — Zabbix unreachable
        scope_error = str(e)[:200]
    return {
        "source": "zabbix",
        "enabled": poll_enabled(),
        "interval": _interval(),
        "groups": _groups(),
        "scope_error": scope_error,
        "webhook_enabled": bool((os.environ.get("RST_ALERT_WEBHOOK_SECRET") or "").strip()),
        "cursor_eventid": cursor,
        "last_tick_at": _last["tick_at"],
        "last_error": _last["error"],
        "summary_skipped_recent": summary_skipped_recent(),
        # Since gateway start; the UI shows 已丢弃 N 条（不在白名单内）.
        "whitelist_dropped": _whitelist_dropped["total"],
        "whitelist_dropped_last_at": _whitelist_dropped["last_at"],
        "summary_budget_s": summary_budget_s(),
        "summary_concurrency": summary_concurrency(),
    }


async def _loop() -> None:
    logger.info("alert_ingest_started interval_s=%s", _interval())
    n = 0
    while True:
        if not zabbix_configured():
            # Fresh install: the Zabbix connection is entered in the UI later.
            # Nothing to poll yet, and nothing worth a warning every interval.
            try:
                await asyncio.sleep(_interval())
            except asyncio.CancelledError:
                break
            continue
        try:
            _last["error"] = None
            await tick()
            _last["tick_at"] = store.iso(time.time())
            n += 1
            if n % 240 == 0:  # ~hourly at the default interval
                await store.purge()
        except asyncio.CancelledError:
            break
        except Exception as e:  # noqa: BLE001
            _last["error"] = str(e)[:300]
            logger.warning("alert_ingest_tick_failed: %s", e)
        try:
            await asyncio.sleep(_interval())
        except asyncio.CancelledError:
            break


def start() -> None:
    global _task
    if _task is None or _task.done():
        _task = asyncio.create_task(_loop())


async def stop() -> None:
    global _task
    if _task and not _task.done():
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
    _task = None
