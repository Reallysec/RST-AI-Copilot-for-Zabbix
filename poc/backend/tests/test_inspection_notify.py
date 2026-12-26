# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import pytest

from backend.inspection import notify


def test_card_header_color_by_status():
    def color(status):
        return notify.render_feishu_card({"task_name": "每日", "severity_max": "critical",
            "status": status, "findings_count": 3, "summary": "x", "id": "r1"})[
            "card"]["header"]["template"]
    assert color("fail") == "red"
    assert color("degraded") == "orange"
    assert color("ok") == "green"


def test_card_is_interactive():
    card = notify.render_feishu_card({"task_name": "每日", "severity_max": "low",
        "status": "ok", "findings_count": 0, "summary": "", "id": "r1"})
    assert card["msg_type"] == "interactive"
    # 全清（ok）→ 绿，不再是 grey
    assert card["card"]["header"]["template"] == "green"


def test_sign_stable():
    assert notify.sign("secret", 1700000000) == notify.sign("secret", 1700000000)
    assert notify.sign("a", 1) != notify.sign("b", 1)


@pytest.mark.asyncio
async def test_send_non_feishu_skips_no_throw():
    """Non-feishu channel should return early without throwing."""
    channel = {"type": "email", "address": "test@example.com"}
    report = {"task_name": "test"}
    # Should not raise
    await notify.send(channel, report)


@pytest.mark.asyncio
async def test_send_malformed_channel_no_throw():
    """Feishu channel missing webhook_url should return early without throwing."""
    channel = {"type": "feishu", "secret": "test"}
    report = {"task_name": "test", "status": "ok", "findings_count": 0, "summary": ""}
    # Should not raise
    await notify.send(channel, report)


@pytest.mark.asyncio
async def test_send_malformed_report_no_throw():
    """Report missing task_name should return early without throwing."""
    channel = {"type": "feishu", "webhook_url": "http://example.com/webhook"}
    report = {"status": "ok", "findings_count": 0}
    # Should not raise
    await notify.send(channel, report)
