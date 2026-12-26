# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Network device EOL / firmware judgement.

Deterministic and offline, like the Elastic version: a pure function over
the host's inventory + SNMP sysDescr, a local catalog (data/eol_network.json,
or RST_EOL_CATALOG) and an injected `today`. Never calls a vendor site.

Network EOL is two things on one box: the hardware model (end of support of
the chassis) and the software train (IOS 12.x, Junos 12.x ...). Catalog
entries carry a regex run against the combined text, so one entry can match
either, and a box fails if any matching entry is past end of support.

verdict matrix:
  vendor not recognisable                 → manual_review
  vendor known, no catalog entry matches  → manual_review
  any matched entry past its date / "true" → fail
  a matched entry with unknown date ("")  → manual_review (unless another fails)
  all matched entries before date / "false" → pass
"""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

logger = logging.getLogger("rst.baseline.eol")

PASS, FAIL, ERROR, MANUAL = "pass", "fail", "error", "manual_review"

_DEFAULT_CATALOG = Path(__file__).resolve().parent / "data" / "eol_network.json"

# Order matters: first hit wins. Patterns run against vendor/model/os/sysDescr text.
_VENDORS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("cisco", re.compile(r"(?i)\bcisco\b")),
    ("huawei", re.compile(r"(?i)huawei|quidway|\bvrp\b")),
    ("h3c", re.compile(r"(?i)\bh3c\b|comware|new h3c")),
    ("juniper", re.compile(r"(?i)juniper|junos")),
    ("ruijie", re.compile(r"(?i)ruijie|\brgos\b")),
    ("arista", re.compile(r"(?i)\barista\b")),
)

_MODEL_RE = {
    "cisco": re.compile(r"\b(WS-C\S+|C9\d{3}\S*|C\d{4}[A-Z]?\b|ASA ?\d{4}\S*|ISR\d+\S*|N\dK-\S+)"),
    "juniper": re.compile(r"(?i)\b((?:ex|srx|mx|qfx|acx)\d+[\w-]*)"),
    "huawei": re.compile(r"\b((?:S|CE|AR|USG|NE)\d{3,5}[A-Z0-9-]*)"),
    "h3c": re.compile(r"\b((?:S|MSR|SR)\d{3,5}[A-Z0-9-]*)"),
    "ruijie": re.compile(r"\b(RG-[\w-]+|S\d{4}[\w-]*)"),
    "arista": re.compile(r"\b(DCS-[\w-]+)"),
}

_VERSION_RE = (
    re.compile(r"\b(V\d{3}R\d{3}(?:C\d+)?(?:SPC\d+)?)"),          # Huawei VRP
    re.compile(r"(?i)junos[^0-9]{0,20}([0-9][\w.\-]*)"),
    re.compile(r"(?i)\brgos\s+([0-9][^\s,]*)"),
    re.compile(r"(?i)\bversion\s+([0-9][^\s,]*)"),
)


def _catalog_path() -> Path:
    raw = os.environ.get("RST_EOL_CATALOG", "").strip()
    return Path(raw) if raw else _DEFAULT_CATALOG


@lru_cache(maxsize=4)
def _load(path: str) -> tuple[dict[str, Any], ...]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    out = []
    for e in data.get("entries", []):
        try:
            out.append({**e, "_re": re.compile(e["match"])})
        except (KeyError, re.error) as err:
            logger.warning("eol_catalog_bad_entry", extra={"entry": e.get("product"), "error": str(err)})
    return tuple(out)


def catalog() -> tuple[dict[str, Any], ...]:
    return _load(str(_catalog_path()))


def device_text(inventory: dict[str, Any], sysdescr: str = "") -> str:
    parts = [inventory.get(k) or "" for k in ("vendor", "model", "hardware", "type_full", "os", "os_full")]
    return " ".join(str(p) for p in [*parts, sysdescr] if p)


def detect_vendor(text: str) -> str | None:
    return next((v for v, rx in _VENDORS if rx.search(text)), None)


def parse_device(inventory: dict[str, Any], sysdescr: str = "") -> dict[str, str | None]:
    """{vendor, model, version} from inventory first, sysDescr as fallback."""
    text = device_text(inventory, sysdescr)
    vendor = detect_vendor(text)
    model = (inventory.get("model") or "").strip() or None
    if not model and vendor in _MODEL_RE:
        m = _MODEL_RE[vendor].search(text)
        model = m.group(1) if m else None
    version = None
    for rx in _VERSION_RE:
        m = rx.search(text)
        if m:
            version = m.group(1).rstrip(",.")
            break
    return {"vendor": vendor, "model": model, "version": version}


def compare_eol(eol_raw: str | None, today: date) -> str:
    """Last-date-of-support semantics: the date itself still passes, the day after fails."""
    low = (eol_raw or "").strip().lower()
    if low == "false":
        return PASS
    if low == "true":
        return FAIL
    if not low:
        return MANUAL
    try:
        return FAIL if today > date.fromisoformat(low) else PASS
    except ValueError:
        return ERROR


def judge(inventory: dict[str, Any], sysdescr: str, today: date,
          entries: tuple[dict[str, Any], ...] | None = None) -> tuple[str, str, dict[str, Any]]:
    """(verdict, actual, detail) for one device."""
    entries = catalog() if entries is None else entries
    text = device_text(inventory, sysdescr)
    dev = parse_device(inventory, sysdescr)
    label = " ".join(x for x in (dev["vendor"], dev["model"], dev["version"]) if x) or "未知设备"
    if not dev["vendor"]:
        return MANUAL, "无法从资产清单 / sysDescr 识别厂商，转人工核对", {"device": dev, "matches": []}
    hits = [e for e in entries if e.get("vendor") == dev["vendor"] and e["_re"].search(text)]
    if not hits:
        return MANUAL, f"{label}：EOL 目录中没有匹配的型号或软件版本，转人工核对", {"device": dev, "matches": []}
    matches = [{"product": e.get("product"), "cycle": e.get("cycle"), "kind": e.get("kind"),
                "eol": e.get("eol_raw") or "", "verdict": compare_eol(e.get("eol_raw"), today),
                "source": e.get("source"), "verified": bool(e.get("verified")), "note": e.get("note", "")}
               for e in hits]
    verdicts = {m["verdict"] for m in matches}
    verdict = next(v for v in (FAIL, ERROR, MANUAL, PASS) if v in verdicts)
    shown = "；".join(
        f"{m['product']}({m['cycle']}) 支持截止="
        + {"true": "已终止", "false": "仍受支持", "": "待核实"}.get(m["eol"].lower(), m["eol"])
        + ("" if m["verified"] else " [目录待核实]") for m in matches)
    return verdict, f"{label} → {shown}", {"device": dev, "matches": matches}
