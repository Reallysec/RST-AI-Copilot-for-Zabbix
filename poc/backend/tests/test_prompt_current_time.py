# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Chat generation with the time picker on 自动: the model writes time_from itself,
so it must be told what "now" is (without it, it guessed ~8 months back)."""

import time

from backend.prompts import build_user_prompt


def test_auto_time_range_tells_the_model_what_now_is():
    p = build_user_prompt("看看最近 1 小时新出现的问题", "IDC-A", {})
    now = int(time.time())
    assert "当前时间" in p
    assert any(str(n) in p for n in range(now - 5, now + 1))


def test_picked_range_leaves_the_window_to_the_gateway():
    assert "当前时间" not in build_user_prompt("q", "IDC-A", {}, time_range="24h")


def test_item_rows_name_their_host():
    # Same key on three switches: without the host the model mixed up their ports.
    m = {"items": [{"host": "core-sw-01", "key_": "net.if.in.errors[ifInErrors.4]", "value_type": "uint",
                    "name": "Interface Gi1/0/1(uplink-access-sw-03): Inbound packets with errors"}]}
    p = build_user_prompt("q", "IDC-A", m)
    assert "Inbound packets with errors @ core-sw-01" in p


def test_large_group_lists_the_items_the_question_names_first():
    # IDC-A has 1131 items: the first 300 by key never reached the core-sw-01 ports.
    items = [{"host": f"srv-{i:03d}", "key_": f"agent.ping[{i}]", "value_type": "uint", "name": "Agent ping"}
             for i in range(600)]
    items += [{"host": h, "key_": "net.if.in.errors[ifInErrors.4]", "value_type": "uint",
               "name": "Interface Gi1/0/1: Inbound packets with errors"} for h in ("core-sw-01", "core-sw-02")]
    p = build_user_prompt("core-sw-01 Gi1/0/1 错包", "IDC-A", {"items": items})
    assert "net.if.in.errors[ifInErrors.4] — uint — Interface Gi1/0/1: Inbound packets with errors @ core-sw-01, core-sw-02" in p
    assert "另有 301 条监控项未列出" in p

