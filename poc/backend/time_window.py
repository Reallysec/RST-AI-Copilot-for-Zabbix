# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""界面上选的时间范围，落到 Zabbix API 调用上。

问题里说的时间由模型写进 params（`time_from` / `time_till`）；选择器选的时间是
页面的状态。两者同时存在时选择器赢：用户在界面上明明选了「昨晚」，结果却按模型
猜的窗口返回，比返回空更难排查。所以选择器是唯一的时间来源，模型写的
`time_from` / `time_till` 被替换。

Zabbix 的时间条件就是一对 unix 秒，没有 ES 那种「should 里三个 range」的形状，
所以这里只有替换、补上、不适用三种结果，没有「相交」。

只对按时间窗取数的方法生效（history / trend / event）。`problem.get` 返回的是
**当前**问题，套上 time_from 会把一直没恢复的老问题藏掉 —— 那里标成「不适用」，
界面照实说「所选时间范围未作用于当前问题列表」。

对原条件做了什么必须显示出来（``MODE_*``）—— 悄悄改写用户的查询比不改更糟。
"""

from __future__ import annotations

import time
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from .api_errors import ApiError

#: 这些方法的 params 认 time_from / time_till。
TIME_WINDOWED_METHODS = frozenset({"history.get", "trend.get", "event.get"})

#: 选择器上的相对范围。
RANGE_SECONDS = {
    "1h": 3600, "6h": 6 * 3600, "12h": 12 * 3600,
    "24h": 24 * 3600, "1d": 24 * 3600,
    "7d": 7 * 24 * 3600, "30d": 30 * 24 * 3600,
}

MODE_ADDED = "added"          # 原来没有时间条件
MODE_REPLACED = "replaced"    # 换掉了模型写的 time_from / time_till
MODE_IGNORED = "ignored"      # 这个方法不按时间窗取数，选择器未生效
MODE_QUESTION = "question"    # 选择器是「自动」，生效的是模型按问题写的时间


def question_window(call: dict[str, Any]) -> tuple[int | None, int | None]:
    """选择器为「自动」时，调用里模型自己写的 (time_from, time_till)；看不懂就当没有。"""
    params = (call or {}).get("params") or {}
    if (call or {}).get("method", "") not in TIME_WINDOWED_METHODS:
        return None, None
    try:
        return to_epoch(params.get("time_from"), "time_from"), to_epoch(params.get("time_till"), "time_till")
    except Exception:  # noqa: BLE001 — a label, never a reason to fail the query
        return None, None


def parse_time_range(time_range: str | None) -> int | None:
    """UI 相对范围（"24h"）→ 秒；认不出来返回 None。"""
    if not time_range:
        return None
    return RANGE_SECONDS.get(time_range.strip().lower())


def to_epoch(value: Any, what: str = "time") -> int | None:
    """ISO-8601 字符串 / unix 秒（数字或数字串）→ unix 秒。空 → None。"""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ApiError("invalid_time", what=what, value=value)
    if isinstance(value, (int, float)):
        return int(value)
    s = str(value).strip()
    if s.lstrip("-").isdigit():
        return int(s)
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        raise ApiError("invalid_time", what=what, value=s) from None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def resolve_bounds(
    time_range: str | None = None,
    since: Any = None,
    until: Any = None,
    now: float | None = None,
) -> tuple[int | None, int | None]:
    """选择器状态 → (time_from, time_till)。绝对时间优先于相对范围。"""
    t_from = to_epoch(since, "since")
    t_till = to_epoch(until, "until")
    if t_from is None and t_till is None:
        secs = parse_time_range(time_range)
        if secs:
            t_from = int((now if now is not None else time.time()) - secs)
    return t_from, t_till


def apply_window(
    call: dict[str, Any],
    time_from: int | None,
    time_till: int | None = None,
) -> tuple[dict[str, Any], str | None]:
    """给 `{"method", "params"}` 套上时间窗，返回 (新调用, 对原条件做了什么)。

    没有窗口（「全部时间」）原样返回、mode=None —— 默认值不该改变任何东西。
    """
    if time_from is None and time_till is None:
        return call, None
    method = (call or {}).get("method", "")
    if method not in TIME_WINDOWED_METHODS:
        return call, MODE_IGNORED

    out = deepcopy(call)
    params = out.setdefault("params", {})
    had = "time_from" in params or "time_till" in params
    params.pop("time_from", None)
    params.pop("time_till", None)
    if time_from is not None:
        params["time_from"] = int(time_from)
    if time_till is not None:
        params["time_till"] = int(time_till)
    return out, MODE_REPLACED if had else MODE_ADDED
