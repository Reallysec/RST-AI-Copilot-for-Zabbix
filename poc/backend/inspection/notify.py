# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Inspection → notify bridge.

Inspection reports go out through the shared notify outbox (durable, retried,
dead-lettered, visible in /api/notify/deliveries). A task's ``channels`` list may
name either:
  - a legacy inline inspection channel (``config["channels"]``: feishu webhook +
    secret, kept working as-is), or
  - a notify target id (any channel: feishu / dingtalk / wecom / teams / slack / email).
"""

from __future__ import annotations

import logging
from typing import Any

from backend.notify import config as notify_config
from backend.notify import feishu, outbox, payload

logger = logging.getLogger("rst.inspection.notify")


def render_feishu_card(report: dict[str, Any]) -> dict[str, Any]:
    """Feishu card for an inspection report (header colour follows status)."""
    return feishu.render(payload.from_inspection(report))


def sign(secret: str, timestamp: int) -> str:
    return feishu.sign(secret, str(timestamp))


def _inline_target(ch: dict[str, Any]) -> dict[str, Any]:
    return {"id": ch.get("id"), "channel": "feishu", "name": ch.get("name") or ch.get("id"),
            "webhook_url": ch.get("webhook_url") or "", "secret": ch.get("secret") or ""}


async def _resolve_targets(channel_ids: list[str], config: dict[str, Any]) -> list[dict[str, Any]]:
    inline = {c.get("id"): c for c in config.get("channels", [])}
    out: list[dict[str, Any]] = []
    for cid in channel_ids:
        if cid in inline:
            out.append(_inline_target(inline[cid]))
            continue
        target = await notify_config.get_target_raw(cid)
        if target and target.get("enabled", True):
            out.append(target)
        else:
            logger.warning("inspection_channel_unknown", extra={"channel": cid})
    return out


async def dispatch(channel_ids: list[str], config: dict[str, Any], report: dict[str, Any]) -> int:
    """Enqueue ``report`` to every channel the task names. Never raises — a
    notify problem must not fail the inspection run."""
    try:
        targets = await _resolve_targets(list(channel_ids or []), config)
        return await outbox.dispatch_inspection(report, targets)
    except Exception as e:  # noqa: BLE001
        logger.warning("inspection_dispatch_failed", extra={"error": str(e)})
        return 0


async def send(channel: dict[str, Any], report: dict[str, Any]) -> None:
    """Synchronous connectivity probe for an inline feishu channel (test-notify).
    Bypasses the outbox; logs and returns on any failure, never raises."""
    if channel.get("type") != "feishu":
        logger.warning(f"unsupported channel type {channel.get('type')}")
        return
    if not channel.get("webhook_url"):
        logger.warning("feishu channel missing webhook_url")
        return
    try:
        body = render_feishu_card(report)
        await feishu.send(channel["webhook_url"], body, secret=channel.get("secret") or None)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"feishu test send failed: {outbox._scrub(e)}")
