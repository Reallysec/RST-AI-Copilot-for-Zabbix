# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
from __future__ import annotations
import logging, os
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import yaml

from backend.notify import secret_box

logger = logging.getLogger("rst.inspection.config")
DEFAULT_PATH = Path(__file__).parent.parent.parent / "inspection.yml"

COMPARATORS = {"gt", "ge", "lt", "le", "eq", "ne"}
SEVERITIES = {"critical", "high", "medium", "low"}
CHECK_TYPES = {"metric_threshold", "host_availability", "problem_summary"}
SECTIONS = {"overview", "trend", "findings", "problems", "suggestion"}

DEFAULT_CHECKS: list[dict[str, Any]] = [
    {"id": "cpu_high", "type": "metric_threshold", "item_key": "system.cpu.util",
     "comparator": "gt", "threshold": 85.0, "host_group": "", "enabled": True, "severity": "high"},
    {"id": "mem_high", "type": "metric_threshold", "item_key": "vm.memory.utilization",
     "comparator": "gt", "threshold": 90.0, "host_group": "", "enabled": True, "severity": "high"},
    {"id": "disk_high", "type": "metric_threshold", "item_key": "vfs.fs.size[*,pused]",
     "comparator": "gt", "threshold": 85.0, "host_group": "", "enabled": True, "severity": "high"},
    {"id": "host_down", "type": "host_availability", "item_key": "", "comparator": "eq",
     "threshold": 0.0, "host_group": "", "enabled": True, "severity": "critical"},
    {"id": "net_unreachable", "type": "metric_threshold", "item_key": "icmpping",
     "comparator": "eq", "threshold": 0.0, "host_group": "", "enabled": True, "severity": "critical"},
]
DEFAULT_TEMPLATE: dict[str, Any] = {
    "id": "default", "title": "基础设施巡检报告",
    "sections": ["overview", "trend", "findings", "problems", "suggestion"],
    "ai_tone_prompt": "你是资深运维工程师，语气务实简洁，面向运维主管。",
    "alert_severity": "high",  # severity_max ≥ 此级别 → status=fail（卡片红）
}


def _path() -> Path:
    raw = os.environ.get("RST_INSPECTION_FILE", "").strip()
    return Path(raw) if raw else DEFAULT_PATH


def load() -> dict[str, Any]:
    p = _path()
    if not p.exists():
        return {"checks": [dict(c) for c in DEFAULT_CHECKS],
                "tasks": [], "templates": [dict(DEFAULT_TEMPLATE)], "channels": [],
                "timezone": "UTC"}
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except Exception as e:  # noqa: BLE001
        logger.warning(f"failed to read {p}: {e}")
        data = {}
    # 区分「键缺失/为 null」(回退默认) 与「显式空列表」(尊重用户禁用全部)
    checks = data.get("checks")
    templates = data.get("templates")
    return {
        "checks": [dict(c) for c in DEFAULT_CHECKS] if checks is None else checks,
        "tasks": data.get("tasks") or [],
        "templates": [dict(DEFAULT_TEMPLATE)] if templates is None else templates,
        "channels": [_open_channel(c) for c in data.get("channels") or []],
        "timezone": (data.get("timezone") or "UTC").strip() or "UTC",
    }


def _open_channel(ch: dict[str, Any]) -> dict[str, Any]:
    """On disk a channel holds ``webhook_url_enc`` / ``secret_enc`` (same Fernet
    box and key as the notify module). Callers get plaintext ``webhook_url`` /
    ``secret``. A file written before encryption still has them in clear —
    read as-is, so upgraded channels keep sending; the next ``save()`` seals them."""
    out = {k: v for k, v in ch.items() if k not in ("webhook_url_enc", "secret_enc")}
    for field in ("webhook_url", "secret"):
        enc = ch.get(f"{field}_enc")
        out[field] = secret_box.decrypt(str(enc)) if enc else str(ch.get(field) or "")
    return out


def _seal_channel(ch: dict[str, Any]) -> dict[str, Any]:
    return {"id": ch["id"], "type": ch["type"],
            "webhook_url_enc": secret_box.encrypt(ch["webhook_url"]),
            "secret_enc": secret_box.encrypt(ch["secret"])}


def _validate_check(c: dict[str, Any]) -> dict[str, Any]:
    cid = (c.get("id") or "").strip()
    if not cid:
        raise ValueError("check missing 'id'")
    ctype = c.get("type")
    if ctype not in CHECK_TYPES:
        raise ValueError(f"check '{cid}' bad type '{ctype}'")
    if c.get("comparator") not in COMPARATORS:
        raise ValueError(f"check '{cid}' bad comparator")
    if c.get("severity") not in SEVERITIES:
        raise ValueError(f"check '{cid}' bad severity")
    try:
        threshold = float(c.get("threshold", 0))
    except (TypeError, ValueError):
        raise ValueError(f"check '{cid}' threshold not numeric")
    return {"id": cid, "type": ctype, "item_key": str(c.get("item_key") or ""),
            "comparator": c["comparator"], "threshold": threshold,
            "host_group": str(c.get("host_group") or ""), "enabled": bool(c.get("enabled", True)),
            "severity": c["severity"]}


def _validate_task(t: dict[str, Any]) -> dict[str, Any]:
    tid = (t.get("id") or "").strip()
    if not tid:
        raise ValueError("task missing 'id'")
    cron = (t.get("cron") or "").strip()
    if cron and len(cron.split()) != 5:
        raise ValueError(f"task '{tid}' cron must have 5 fields")
    return {"id": tid, "name": str(t.get("name") or tid), "cron": cron,
            "enabled": bool(t.get("enabled", True)), "host_group": str(t.get("host_group") or ""),
            "checks": list(t.get("checks") or []), "template": str(t.get("template") or "default"),
            "channels": list(t.get("channels") or [])}


def _validate_timezone(tz: str) -> str:
    tz = (tz or "").strip() or "UTC"
    try:
        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        raise ValueError(f"bad timezone '{tz}'")
    return tz


CHANNEL_TYPES = {"feishu"}


def _validate_channel(ch: dict[str, Any]) -> dict[str, Any]:
    cid = (ch.get("id") or "").strip()
    if not cid:
        raise ValueError("channel missing 'id'")
    ctype = ch.get("type")
    if ctype not in CHANNEL_TYPES:
        raise ValueError(f"channel '{cid}' unsupported type '{ctype}'")
    url = (ch.get("webhook_url") or "").strip()
    if not url.startswith("https://"):
        raise ValueError(f"channel '{cid}' webhook_url must be an https URL")
    return {"id": cid, "type": ctype, "webhook_url": url,
            "secret": str(ch.get("secret") or "")}


def save(config: dict[str, Any]) -> dict[str, Any]:
    checks = [_validate_check(c) for c in config.get("checks", [])]
    tasks = [_validate_task(t) for t in config.get("tasks", [])]
    if len({t["id"] for t in tasks}) != len(tasks):
        raise ValueError("duplicate task id")
    if len({c["id"] for c in checks}) != len(checks):
        raise ValueError("duplicate check id")
    templates = config.get("templates") or [dict(DEFAULT_TEMPLATE)]
    channels = [_validate_channel(c) for c in config.get("channels", [])]
    if len({c["id"] for c in channels}) != len(channels):
        raise ValueError("duplicate channel id")
    timezone = _validate_timezone(config.get("timezone", "UTC"))
    out = {"checks": checks, "tasks": tasks, "templates": templates, "channels": channels,
           "timezone": timezone}
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    disk = {**out, "channels": [_seal_channel(c) for c in channels]}
    p.write_text(yaml.safe_dump(disk, sort_keys=False, allow_unicode=True), encoding="utf-8")
    logger.info(f"inspection config saved → {p}")
    return out


def get_task(config: dict[str, Any], task_id: str) -> dict[str, Any] | None:
    return next((t for t in config.get("tasks", []) if t["id"] == task_id), None)
