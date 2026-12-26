# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Asset ledger: CSV import (SQLite) + live Zabbix hosts, merged on host name / IP.

Zabbix is the source of truth for what exists (host.get + inventory + sysDescr);
the CSV adds what Zabbix doesn't know: business criticality, owner, department.
A CSV row joins a Zabbix host when any normalized host key (FQDN or short name,
case-insensitive) or the IP matches. CSV rows that match nothing are still
listed, as "csv"-only assets: that is usually a device nobody added to Zabbix.

CSV import is the security boundary, kept from the Elastic version: size and
row caps, a column whitelist, string-only values, validate everything before
writing anything.
"""
from __future__ import annotations

import asyncio
import csv as _csv
import hashlib
import io
import json
import logging
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from .. import index_whitelist, zabbix_client
from ..baseline.eol import parse_device

logger = logging.getLogger("rst.enrich.ledger")

MAX_BYTES = 2_000_000
MAX_ROWS = 50_000
ASSET_COLUMNS = {"name", "criticality", "category", "owner", "department", "host", "ip",
                 "vendor", "model", "serial", "location"}
_MAX_LIMIT = 200
_ZBX_TTL = 300.0

_lock = threading.Lock()
_init_done = False
# ponytail: one in-process copy of the Zabbix host list, refreshed every 5 min.
# Fine to ~tens of thousands of hosts; past that, page host.get per query.
_zbx_cache: dict[str, Any] = {"at": 0.0, "assets": None, "error": None}


class CsvImportError(ValueError):
    """Raised with a message naming the offending row/column. No partial write."""


# ─────────────────────────── normalisation ───────────────────────────

def normalize_host(v: Any) -> list[str]:
    v = str(v or "").strip().lower()
    if not v:
        return []
    short = v.split(".")[0]
    return [v] if short == v else [v, short]


def normalize_ip(v: Any) -> str:
    return str(v or "").strip()


# ─────────────────────────── SQLite (CSV rows) ───────────────────────────

def _db_path() -> Path:
    raw = os.environ.get("RST_ASSETS_DB", "").strip()
    return Path(raw) if raw else Path(__file__).resolve().parents[2] / "state" / "assets.db"


def _connect() -> sqlite3.Connection:
    p = _db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def _init_sync() -> None:
    global _init_done
    with _lock:
        if _init_done:
            return
        conn = _connect()
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS csv_assets (id TEXT PRIMARY KEY, doc TEXT, updated_at REAL)")
            conn.commit()
            _init_done = True
        finally:
            conn.close()


def _csv_rows_sync() -> list[dict[str, Any]]:
    if not _db_path().exists():  # never imported: don't create a DB just to read nothing
        return []
    _init_sync()
    conn = _connect()
    try:
        return [{"id": r["id"], **json.loads(r["doc"])}
                for r in conn.execute("SELECT id, doc FROM csv_assets")]
    finally:
        conn.close()


async def csv_rows() -> list[dict[str, Any]]:
    return await asyncio.to_thread(_csv_rows_sync)


# ─────────────────────────── CSV import ───────────────────────────

def _parse_and_validate(text: str) -> list[dict[str, str]]:
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise CsvImportError(f"CSV 超过大小上限（{MAX_BYTES} 字节）")
    reader = _csv.DictReader(io.StringIO(text.lstrip("﻿")))  # Excel writes a BOM
    cols = {c.strip() for c in reader.fieldnames or []}
    unknown = cols - ASSET_COLUMNS
    if unknown:
        raise CsvImportError(f"包含不允许的列: {', '.join(sorted(unknown))}（允许：{', '.join(sorted(ASSET_COLUMNS))}）")
    rows: list[dict[str, str]] = []
    for i, row in enumerate(reader, start=2):  # row 1 is the header
        if len(rows) >= MAX_ROWS:
            raise CsvImportError(f"行数超过上限（{MAX_ROWS}）")
        clean = {k.strip(): str(v).strip() for k, v in row.items()
                 if k and k.strip() in ASSET_COLUMNS and v is not None}
        if not clean.get("name"):
            raise CsvImportError(f"第 {i} 行缺少 name")
        if not clean.get("host") and not clean.get("ip"):
            raise CsvImportError(f"第 {i} 行至少需要 host 或 ip 之一，否则无法与 Zabbix 主机关联")
        rows.append(clean)
    return rows


def _to_doc(row: dict[str, str]) -> dict[str, Any]:
    doc: dict[str, Any] = {k: v for k, v in row.items() if k not in ("host", "ip")}
    doc["host"] = row.get("host", "")
    doc["keys"] = normalize_host(row.get("host"))
    doc["ip"] = normalize_ip(row.get("ip"))
    return doc


def _doc_id(doc: dict[str, Any]) -> str:
    """Join identity (host keys + ip), so re-importing a corrected sheet replaces rows."""
    blob = json.dumps([sorted(doc.get("keys") or []), doc.get("ip") or ""], sort_keys=True)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()


def _import_sync(docs: list[dict[str, Any]], replace: bool) -> None:
    _init_sync()
    conn = _connect()
    try:
        with conn:  # one transaction: all rows or none
            if replace:
                conn.execute("DELETE FROM csv_assets")
            now = time.time()
            conn.executemany("INSERT OR REPLACE INTO csv_assets VALUES (?,?,?)",
                             [(_doc_id(d), json.dumps(d, ensure_ascii=False), now) for d in docs])
    finally:
        conn.close()


async def import_csv(text: str, replace: bool = False) -> dict[str, Any]:
    try:
        docs = [_to_doc(r) for r in _parse_and_validate(text)]  # raises before any write
    except _csv.Error as e:  # oversized field, NUL byte: a 400, not a 500
        raise CsvImportError(f"CSV 格式错误：{e}") from e
    await asyncio.to_thread(_import_sync, docs, replace)
    return {"indexed": len(docs), "replaced": replace}


# ─────────────────────────── Zabbix side + merge ───────────────────────────

def _zabbix_asset(h: dict[str, Any], sysdescr: str) -> dict[str, Any]:
    inv = zabbix_client.host_inventory(h)
    dev = parse_device(inv, sysdescr)
    main = next((i for i in h.get("interfaces") or [] if str(i.get("main")) == "1"), None) \
        or next(iter(h.get("interfaces") or []), {})
    return {
        "hostid": h.get("hostid"), "host": h.get("host"), "name": h.get("name") or h.get("host"),
        "ip": (main or {}).get("ip") or "", "groups": [g.get("name") for g in h.get("hostgroups") or []],
        "vendor": inv.get("vendor") or dev["vendor"] or "", "model": dev["model"] or "",
        "version": dev["version"] or "", "serial": inv.get("serialno_a") or "",
        "location": inv.get("location") or "", "type": inv.get("type") or "",
    }


async def zabbix_assets(force: bool = False) -> list[dict[str, Any]]:
    now = time.monotonic()
    if not force and _zbx_cache["assets"] is not None and now - _zbx_cache["at"] < _ZBX_TTL:
        return _zbx_cache["assets"]
    try:
        hosts = await zabbix_client.get_hosts_with_inventory()
        descr = await zabbix_client.get_sysdescr()
    except Exception as e:  # noqa: BLE001 — ledger still shows CSV rows when Zabbix is down
        logger.warning("ledger_zabbix_fetch_failed", extra={"error": str(e)})
        _zbx_cache["error"] = str(e)[:200]
        return _zbx_cache["assets"] or []
    assets = [_zabbix_asset(h, descr.get(str(h.get("hostid")), "")) for h in hosts]
    _zbx_cache.update(at=now, assets=assets, error=None)
    return assets


_CSV_OVERLAY = ("criticality", "category", "owner", "department")
_CSV_FILL = ("vendor", "model", "serial", "location")


def merge(zbx: list[dict[str, Any]], rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_key: dict[str, dict[str, Any]] = {}
    by_ip: dict[str, dict[str, Any]] = {}
    for r in rows:
        for k in r.get("keys") or []:
            by_key.setdefault(k, r)
        if r.get("ip"):
            by_ip.setdefault(r["ip"], r)
    used: set[str] = set()
    out = []
    for a in zbx:
        keys = normalize_host(a["host"]) + normalize_host(a["name"])
        row = next((by_key[k] for k in keys if k in by_key), None) or by_ip.get(a["ip"])
        merged = {**a, "id": f"zbx-{a['hostid']}", "source": "zabbix",
                  **{k: "" for k in _CSV_OVERLAY}}
        if row:
            used.add(row["id"])
            merged["source"] = "zabbix+csv"
            merged["csv_name"] = row.get("name", "")
            merged.update({k: row.get(k, "") for k in _CSV_OVERLAY})
            # Zabbix inventory wins for device facts; CSV only fills the gaps.
            merged.update({k: row[k] for k in _CSV_FILL if row.get(k) and not merged.get(k)})
        out.append(merged)
    for r in rows:
        if r["id"] not in used:
            out.append({"id": f"csv-{r['id'][:12]}", "source": "csv", "hostid": None,
                        "host": r.get("host", ""), "name": r.get("name", ""), "ip": r.get("ip", ""),
                        "groups": [], "version": "", "type": "",
                        **{k: r.get(k, "") for k in (*_CSV_OVERLAY, *_CSV_FILL)}})
    return out


async def ledger() -> list[dict[str, Any]]:
    return merge(await zabbix_assets(), await csv_rows())


_SEARCH_FIELDS = ("name", "host", "ip", "vendor", "model", "owner", "department", "category", "location", "csv_name")


async def list_entries(q: str | None, limit: int, after: int) -> dict[str, Any]:
    limit, after = max(1, min(limit, _MAX_LIMIT)), max(0, after)
    rows = await ledger()
    terms = [t for t in (q or "").lower().split() if t]
    if terms:
        rows = [r for r in rows
                if all(any(t in str(r.get(f) or "").lower() for f in _SEARCH_FIELDS) for t in terms)]
    rows.sort(key=lambda r: str(r.get("name") or "").lower())
    page = rows[after:after + limit]
    nxt = after + len(page)
    return {"total": len(rows), "rows": page, "next": nxt if nxt < len(rows) else None}


async def summary() -> dict[str, Any]:
    rows = await ledger()
    zbx = [r for r in rows if r["source"] != "csv"]
    with_csv = sum(1 for r in zbx if r["source"] == "zabbix+csv")
    with_inv = sum(1 for r in zbx if r.get("vendor") and r.get("model"))
    return {
        "counts": {"assets": len(rows), "zabbix": len(zbx), "csv": sum(1 for r in rows if r["source"] != "zabbix"),
                   "csv_only": len(rows) - len(zbx)},
        # "Did the import take?" — share of Zabbix hosts that picked up CSV context.
        "coverage": {"hosts": len(zbx), "with_csv": with_csv, "with_vendor_model": with_inv,
                     "ratio": round(with_csv / len(zbx), 3) if zbx else None},
    }


def status() -> dict[str, Any]:
    return {"sources": {"zabbix_inventory": _zbx_cache["error"] is None, "csv": True},
            "zabbix_error": _zbx_cache["error"],
            "zabbix_synced_age_s": int(time.monotonic() - _zbx_cache["at"]) if _zbx_cache["at"] else None}


async def resolve(host_name: str) -> dict[str, Any] | None:
    """The asset behind a host name, or None when its host is outside RST_INDEX_WHITELIST."""
    keys = set(normalize_host(host_name))
    if not keys:
        return None
    for a in await ledger():
        if (keys & set(normalize_host(a.get("host")) + normalize_host(a.get("name")))
                and await index_whitelist.host_allowed(a.get("hostid"))):
            return a
    return None
