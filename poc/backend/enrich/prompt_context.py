# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Asset-context block for investigation prompts, with the masking-mode egress gate.

Device facts (vendor / model / firmware / class / criticality) help the model
reason about a network fault and carry nothing personal, so they go out in
every mode. Owner, department and location identify people and sites, so —
like the Elastic version — they are injected only when the LLM is on-prem
(masking mode private / airgapped).
"""
from __future__ import annotations

import logging
from typing import Any

from ..field_masking import MODE_AIRGAPPED, MODE_PRIVATE, current_mode
from ..prompts import _fenced
from . import ledger

logger = logging.getLogger("rst.enrich.prompt_context")

_PUBLIC = (("vendor", "厂商"), ("model", "型号"), ("version", "软件版本"), ("type", "设备类型"),
           ("criticality", "重要度"), ("category", "类别"))
_PRIVATE = (("owner", "负责人"), ("department", "部门"), ("location", "位置"))


def problem_host(alert: dict[str, Any]) -> str | None:
    """Host name of a problem/event doc (problem.get selectHosts, or flat fields)."""
    hosts = alert.get("hosts")
    if isinstance(hosts, list) and hosts and isinstance(hosts[0], dict):
        name = hosts[0].get("host") or hosts[0].get("name")
        if name:
            return str(name)
    for f in ("_host", "hostname", "host"):
        v = alert.get(f)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def format_block(asset: dict[str, Any], private: bool) -> str | None:
    fields = _PUBLIC + (_PRIVATE if private else ())
    parts = [f"{label} {asset[k]}" for k, label in fields if asset.get(k)]
    if not parts:
        return None
    name = (asset.get("csv_name") or asset.get("name")) if private else "该设备"
    return f"涉及资产：{name}（{'，'.join(parts)}；来源 {asset.get('source')}）"


async def asset_context_block(alert: dict[str, Any]) -> str | None:
    """Best-effort: any failure returns None and the prompt goes out unchanged."""
    host = problem_host(alert if isinstance(alert, dict) else {})
    if not host:
        return None
    try:
        asset = await ledger.resolve(host)
    except Exception as e:  # noqa: BLE001
        logger.debug("asset_context_block resolve failed: %s", e)
        return None
    if not asset:
        return None
    return format_block(asset, current_mode() in (MODE_PRIVATE, MODE_AIRGAPPED))


async def with_asset_context(user_prompt: str, alert: dict[str, Any]) -> str:
    """Prefix the prompt with the asset block when there is one (one-line hook for callers)."""
    block = await asset_context_block(alert)
    # Inventory and CSV values are editable by anyone with Zabbix host write
    # access: fence them like every other untrusted region of the prompt.
    return f"资产语境:\n{_fenced('UNTRUSTED-ASSET', block)}\n\n{user_prompt}" if block else user_prompt
