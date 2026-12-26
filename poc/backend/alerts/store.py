# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Unified alert store — normalizes Zabbix problem events (poll) and Zabbix
webhook payloads into one shape and persists them, deduped, to SQLite.

One row per Zabbix problem event (``alert_id = zbx-<eventid>``), so the poll
and the webhook converge on the same row whichever arrives first. Raw source is
kept for fidelity; masking is applied only at external egress (LLM / notify).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..zabbix_client import severity_int, severity_name

logger = logging.getLogger("rst.alerts.store")

_init_done = False


def _db_path() -> Path:
    raw = os.environ.get("RST_ALERTS_DB", "").strip()
    return Path(raw) if raw else Path(__file__).resolve().parent.parent.parent / "state" / "alerts.db"


def _ttl_seconds() -> float:
    try:
        days = float(os.environ.get("RST_ALERTS_TTL_DAYS", "").strip())
        if days > 0:
            return days * 86400
    except (TypeError, ValueError):
        pass
    return 30 * 86400


def dig(src: dict, *paths: str) -> Any:
    """First non-empty value among dotted paths (also tries the flattened key)."""
    for path in paths:
        cur: Any = src
        ok = True
        for part in path.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                ok = False
                break
        if ok and cur not in (None, "", []):
            return cur
        if src.get(path) not in (None, "", []):
            return src.get(path)
    return None


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def to_epoch(v: Any) -> float | None:
    """Epoch seconds from a number or an ISO-8601 string; None when unparseable."""
    if v in (None, ""):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        pass
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def _is_macro(v: Any) -> bool:
    """An unexpanded Zabbix macro (``{HOST.IP}``) means "no value"."""
    s = str(v or "")
    return s.startswith("{") and s.endswith("}")


def normalize(src: dict[str, Any], *, origin: str = "poll") -> dict[str, Any]:
    """Map an event.get row or a webhook payload to the unified alert shape.

    Webhook payloads use the field names of poc/tools/zabbix_webhook (event_id,
    event_nseverity, host_name, …); event.get rows use Zabbix's own (eventid,
    severity, hosts[]). Both are accepted so a hand-written webhook works too.
    """
    clean = {k: v for k, v in src.items() if not _is_macro(v)}
    hosts = clean.get("hosts") if isinstance(clean.get("hosts"), list) else []
    h0 = hosts[0] if hosts and isinstance(hosts[0], dict) else {}
    eventid = str(dig(clean, "eventid", "event_id") or "")
    sev_raw = dig(clean, "event_nseverity", "nseverity", "severity", "event_severity")
    clock = to_epoch(dig(clean, "clock")) or time.time()
    host = str(h0.get("name") or dig(clean, "host_name", "host", "hostname") or "")
    value = str(dig(clean, "event_value", "value") or "1")
    # Only event.get's r_eventid counts: in a webhook problem message Zabbix may
    # expand {EVENT.RECOVERY.ID} to "*UNKNOWN*"; event_value says it there.
    r_eventid = str(clean.get("r_eventid") or "0")
    resolved = value == "0" or (r_eventid.isdigit() and r_eventid != "0")
    # event.get uses "0"/"1". A webhook may send Yes/true; anything else is not acked.
    ack = dig(clean, "acknowledged", "event_acknowledged", "event_ack_status")
    acknowledged = str(ack).strip().lower() in {"1", "true", "yes"}
    now = time.time()
    return {
        "alert_id": f"zbx-{eventid}" if eventid else "",
        "eventid": eventid,
        "triggerid": str(dig(clean, "objectid", "triggerid", "trigger_id") or ""),
        "rule_id": str(dig(clean, "objectid", "triggerid", "trigger_id") or ""),
        "rule_name": str(dig(clean, "name", "event_name", "trigger_name") or "未命名触发器"),
        "severity": severity_name(sev_raw),
        "zabbix_severity": severity_int(sev_raw),
        "clock": int(clock),
        "@timestamp": iso(clock),
        "host": host,
        "hostid": str(h0.get("hostid") or dig(clean, "hostid", "host_id") or ""),
        "subject_field": "host" if host else None,
        "subject_value": host or None,
        "origin": origin,  # poll | webhook
        "status": "resolved" if resolved else "problem",
        "acknowledged": acknowledged,
        "resolved_at": iso(now) if resolved else None,
        "summary": "",
        "ingested_at": iso(now),
        "raw": src,
    }


# ─────────────────────────────── SQLite plumbing ───────────────────────────────


def _connect() -> sqlite3.Connection:
    p = _db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn


def _init_sync() -> None:
    global _init_done
    conn = _connect()
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS alerts (
              alert_id TEXT PRIMARY KEY, eventid TEXT, triggerid TEXT, rule_name TEXT,
              severity TEXT, zabbix_severity INTEGER, ts REAL, host TEXT, hostid TEXT,
              origin TEXT, status TEXT, acknowledged INTEGER NOT NULL DEFAULT 0,
              ack_seen_at REAL,
              resolved_at TEXT, summary TEXT,
              summary_skipped INTEGER DEFAULT 0, ingested_at TEXT, raw_json TEXT)
            """
        )
        # Databases created before acknowledged was stored: add the column once.
        cols = {row[1] for row in conn.execute("PRAGMA table_info(alerts)")}
        if "acknowledged" not in cols:
            conn.execute(
                "ALTER TABLE alerts ADD COLUMN acknowledged INTEGER NOT NULL DEFAULT 0"
            )
        if "ack_seen_at" not in cols:
            # When this process last wrote the flag. A poll snapshot taken earlier must not overwrite it.
            conn.execute("ALTER TABLE alerts ADD COLUMN ack_seen_at REAL")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_alerts_ts ON alerts(ts)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_alerts_status_ts ON alerts(status, ts)")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS alert_cursors (id TEXT PRIMARY KEY, value TEXT, updated_at REAL)"
        )
        conn.commit()
        _init_done = True
    finally:
        conn.close()


def _run(fn, *args):
    """Run a sync DB function in a thread, initialising the schema on first use."""
    def _wrapped():
        if not _init_done:
            _init_sync()
        conn = _connect()
        try:
            return fn(conn, *args)
        finally:
            conn.close()
    return asyncio.to_thread(_wrapped)


async def init() -> None:
    await asyncio.to_thread(_init_sync)
    await purge()


def _row(r: sqlite3.Row, *, with_raw: bool = False) -> dict[str, Any]:
    host = r["host"] or ""
    out = {
        "alert_id": r["alert_id"], "eventid": r["eventid"], "triggerid": r["triggerid"],
        "rule_id": r["triggerid"], "rule_name": r["rule_name"], "severity": r["severity"],
        "zabbix_severity": r["zabbix_severity"], "clock": int(r["ts"] or 0),
        "@timestamp": iso(r["ts"] or 0), "host": host, "hostid": r["hostid"],
        "subject_field": "host" if host else None, "subject_value": host or None,
        "origin": r["origin"], "status": r["status"], "acknowledged": bool(r["acknowledged"]),
        "resolved_at": r["resolved_at"],
        "summary": r["summary"] or "", "ingested_at": r["ingested_at"],
    }
    if r["summary_skipped"]:
        out["summary_skipped"] = True
    if with_raw:
        out["raw"] = json.loads(r["raw_json"]) if r["raw_json"] else {}
    return out


def _store(conn: sqlite3.Connection, a: dict[str, Any]) -> bool:
    cur = conn.execute(
        "INSERT OR IGNORE INTO alerts (alert_id, eventid, triggerid, rule_name, severity, "
        "zabbix_severity, ts, host, hostid, origin, status, acknowledged, resolved_at, summary, "
        "summary_skipped, ingested_at, raw_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (a["alert_id"], a.get("eventid"), a.get("triggerid"), a.get("rule_name"),
         a.get("severity"), a.get("zabbix_severity"), float(a.get("clock") or time.time()),
         a.get("host"), a.get("hostid"), a.get("origin"), a.get("status") or "problem",
         1 if a.get("acknowledged") else 0,
         a.get("resolved_at"), a.get("summary") or "", 1 if a.get("summary_skipped") else 0,
         a.get("ingested_at"), json.dumps(a.get("raw") or {}, ensure_ascii=False, default=str)),
    )
    conn.commit()
    return cur.rowcount == 1


async def store_alert(alert: dict[str, Any]) -> bool:
    """Persist deduped by ``alert_id``. Returns True if new."""
    if not alert.get("alert_id"):
        return False
    try:
        return await _run(_store, alert)
    except Exception as e:  # noqa: BLE001
        logger.warning("alert_store_failed: %s %s", alert.get("alert_id"), e)
        return False


async def exists(alert_id: str) -> bool:
    if not alert_id:
        return False
    try:
        return await _run(lambda c: c.execute(
            "SELECT 1 FROM alerts WHERE alert_id = ?", (alert_id,)).fetchone() is not None)
    except Exception:  # noqa: BLE001 — degrade to "summarize anyway", never drop
        return False


async def mark_resolved(alert_id: str, resolved_at: str | None = None) -> bool:
    """Flip a stored problem to resolved. True if a row changed."""
    def _upd(conn):
        cur = conn.execute(
            "UPDATE alerts SET status='resolved', resolved_at=? WHERE alert_id=? AND status!='resolved'",
            (resolved_at or iso(time.time()), alert_id))
        conn.commit()
        return cur.rowcount == 1
    try:
        return await _run(_upd)
    except Exception as e:  # noqa: BLE001
        logger.warning("alert_resolve_failed: %s %s", alert_id, e)
        return False


def _sync_acknowledged(
    conn: sqlite3.Connection, states: dict[str, bool], observed_at: float | None = None,
) -> list[dict[str, Any]]:
    """Set each event's acknowledged flag. Returns rows whose stored flag changed.

    ``observed_at`` is when the caller read Zabbix. A local write newer than that
    read (an ack that landed while the poll was in flight) is left alone. Ties go
    to the local write. ``None`` means the caller just talked to Zabbix itself.
    """
    changed: list[str] = []
    written_at = time.time()
    for eventid, flag in states.items():
        if not eventid:
            continue
        bit = 1 if flag else 0
        if observed_at is None:
            cur = conn.execute(
                "UPDATE alerts SET acknowledged=?, ack_seen_at=? WHERE eventid=? AND acknowledged!=?",
                (bit, written_at, str(eventid), bit),
            )
        else:
            cur = conn.execute(
                "UPDATE alerts SET acknowledged=?, ack_seen_at=? WHERE eventid=? AND acknowledged!=? "
                "AND (ack_seen_at IS NULL OR ack_seen_at < ?)",
                (bit, written_at, str(eventid), bit, observed_at),
            )
        if cur.rowcount:
            changed.append(str(eventid))
    conn.commit()
    if not changed:
        return []
    q = ",".join("?" * len(changed))
    rows = conn.execute(f"SELECT * FROM alerts WHERE eventid IN ({q})", changed).fetchall()
    return [_row(r) for r in rows]


async def sync_acknowledged(
    states: dict[str, bool], *, observed_at: float | None = None,
) -> list[dict[str, Any]]:
    """Mirror Zabbix ack flags onto stored alerts. Unknown event ids are ignored."""
    if not states:
        return []
    try:
        return await _run(_sync_acknowledged, states, observed_at)
    except Exception as e:  # noqa: BLE001
        logger.warning("alert_ack_sync_failed: %s", e)
        return []


async def mark_acknowledged(eventids: list[str]) -> list[dict[str, Any]]:
    """Mark these events acknowledged. Rows already flagged are not returned."""
    return await sync_acknowledged({str(e): True for e in eventids if e})


async def open_eventids(limit: int = 5000) -> list[str]:
    """Eventids of stored alerts still marked as problems (newest first)."""
    return await _run(lambda c: [r["eventid"] for r in c.execute(
        "SELECT eventid FROM alerts WHERE status='problem' AND eventid != '' "
        "ORDER BY ts DESC LIMIT ?", (limit,)).fetchall()])


async def get_alert(alert_id: str) -> dict[str, Any] | None:
    """Full stored alert incl. ``raw`` (detail view), or None."""
    try:
        r = await _run(lambda c: c.execute(
            "SELECT * FROM alerts WHERE alert_id = ?", (alert_id,)).fetchone())
    except Exception:  # noqa: BLE001
        return None
    return _row(r, with_raw=True) if r else None


def _where(*, severity=None, before=None, rule=None, since=None, until=None, status=None, host=None,
           hostids=None):
    where, args = ["1=1"], []
    if hostids is not None:  # host-group scope; [] = nothing visible
        where.append("hostid IN (SELECT value FROM json_each(?))"); args.append(json.dumps(list(hostids)))
    if severity:
        where.append("severity = ?"); args.append(severity)
    if status:
        where.append("status = ?"); args.append(status)
    if host:
        where.append("host = ?"); args.append(host)
    if rule:
        esc = rule.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where.append("(rule_name LIKE ? ESCAPE '\\' OR triggerid = ?)")
        args += [f"%{esc}%", rule]
    for op, v in (("<", before), (">=", since), ("<=", until)):
        ts = to_epoch(v)
        if ts is not None:
            where.append(f"ts {op} ?"); args.append(ts)
    return " WHERE " + " AND ".join(where), args


async def list_alerts(limit: int = 50, severity: str | None = None, *,
                      before: str | None = None, rule: str | None = None,
                      since: str | None = None, until: str | None = None,
                      status: str | None = None, host: str | None = None,
                      hostids: list[str] | None = None) -> list[dict[str, Any]]:
    """Newest-first alerts. ``before`` (@timestamp or epoch) is the scroll cursor.
    ``hostids`` (None = unscoped) limits to a host-group scope."""
    clause, args = _where(severity=severity, before=before, rule=rule, since=since,
                          until=until, status=status, host=host, hostids=hostids)
    rows = await _run(lambda c: c.execute(
        f"SELECT * FROM alerts{clause} ORDER BY ts DESC LIMIT ?",
        [*args, max(1, min(limit, 200))]).fetchall())
    return [_row(r) for r in rows]


def histogram_seconds(since: float | None, until: float) -> int:
    """Bucket width for the window; hourly when it cannot be measured."""
    if since is None or until <= since:
        return 3600
    hours = (until - since) / 3600
    if hours <= 3:
        return 300
    if hours <= 48:
        return 3600
    return 86400


async def stats(*, rule: str | None = None, since: str | None = None,
                until: str | None = None, hostids: list[str] | None = None) -> dict[str, Any]:
    """Counts over the filtered window. Deliberately takes no ``severity``: the
    severity breakdown is what the overview draws (see the Elastic version)."""
    hi = to_epoch(until) or time.time()
    lo = to_epoch(since) or hi - 86400
    # Nothing older than retention exists; also bounds the bucket list below.
    lo = max(lo, hi - _ttl_seconds() - 86400)
    clause, args = _where(rule=rule, since=lo, until=hi, hostids=hostids)
    step = histogram_seconds(lo, hi)

    def _q(conn):
        total = conn.execute(f"SELECT COUNT(*) c FROM alerts{clause}", args).fetchone()["c"]
        by_sev = conn.execute(
            f"SELECT severity k, COUNT(*) c FROM alerts{clause} GROUP BY severity ORDER BY c DESC",
            args).fetchall()
        by_rule = conn.execute(
            f"SELECT rule_name k, COUNT(*) c FROM alerts{clause} GROUP BY rule_name "
            "ORDER BY c DESC LIMIT 10", args).fetchall()
        buckets = conn.execute(
            f"SELECT CAST(ts / ? AS INTEGER) b, COUNT(*) c FROM alerts{clause} GROUP BY b",
            [step, *args]).fetchall()
        return total, by_sev, by_rule, {r["b"]: r["c"] for r in buckets}

    total, by_sev, by_rule, counts = await _run(_q)
    over_time = [{"ts": iso(b * step), "count": counts.get(b, 0)}
                 for b in range(int(lo // step), int(hi // step) + 1)]
    return {
        "total": total,
        "by_severity": [{"key": r["k"], "count": r["c"]} for r in by_sev],
        "by_rule": [{"key": r["k"], "count": r["c"]} for r in by_rule],
        "over_time": over_time,
    }


async def purge() -> int:
    """Drop alerts past retention (RST_ALERTS_TTL_DAYS, default 30)."""
    def _del(conn):
        cur = conn.execute("DELETE FROM alerts WHERE ts < ?", (time.time() - _ttl_seconds(),))
        conn.commit()
        return cur.rowcount
    try:
        return await _run(_del)
    except Exception as e:  # noqa: BLE001
        logger.warning("alerts_purge_failed: %s", e)
        return 0


async def get_cursor(name: str) -> str | None:
    r = await _run(lambda c: c.execute(
        "SELECT value FROM alert_cursors WHERE id = ?", (name,)).fetchone())
    return r["value"] if r else None


async def set_cursor(name: str, value: str) -> None:
    def _set(conn):
        conn.execute("INSERT OR REPLACE INTO alert_cursors (id, value, updated_at) VALUES (?,?,?)",
                     (name, value, time.time()))
        conn.commit()
    await _run(_set)
