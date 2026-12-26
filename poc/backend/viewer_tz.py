# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""The viewer's time zone, for times the model writes into reports.

The UI sends its IANA zone in X-RST-Timezone; tool results and prompts render
Zabbix clocks in it, so an investigation read in Shanghai says 03:49, not the
UTC 19:49 the model would otherwise copy. Unknown or missing zone → UTC.
"""
from __future__ import annotations

from contextvars import ContextVar
from datetime import datetime, timezone, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

HEADER = "x-rst-timezone"
_tz: ContextVar[tzinfo] = ContextVar("viewer_tz", default=timezone.utc)


def parse(name: str | None) -> tzinfo:
    try:
        return ZoneInfo(name.strip()) if name and len(name) <= 64 else timezone.utc
    except (ZoneInfoNotFoundError, ValueError):
        return timezone.utc


def current() -> tzinfo:
    return _tz.get()


def iso(clock: Any) -> str:
    """Zabbix clock (epoch seconds) → ISO 8601 in the viewer's zone, '' if unparsable."""
    try:
        return datetime.fromtimestamp(int(clock), tz=current()).isoformat()
    except (TypeError, ValueError, OSError):
        return ""


# Zabbix epoch fields. The model can't be trusted with epoch arithmetic (it once
# wrote 07:16 for an event at 06:36), so it gets ISO plus the raw value for queries.
_CLOCK_KEYS = frozenset({"clock", "r_clock", "lastclock", "lastchange", "active_since", "active_till"})


def localize(doc: Any) -> Any:
    """Copy of doc with every Zabbix clock field as ISO in the viewer's zone and
    the original seconds kept under <key>_unix. 0 (= never / unresolved) stays 0."""
    if isinstance(doc, list):
        return [localize(v) for v in doc]
    if not isinstance(doc, dict):
        return doc
    out: dict[str, Any] = {}
    for k, v in doc.items():
        if k in _CLOCK_KEYS and str(v).isdigit() and int(v) > 0 and (s := iso(v)):
            out[k], out[f"{k}_unix"] = s, int(v)
        else:
            out[k] = localize(v)
    return out


def prompt_line() -> str:
    now = datetime.now(current())
    return f"时区: {current()}（UTC{now.strftime('%z')[:3]}:{now.strftime('%z')[3:]}），报告中的时间一律按此时区书写"


class ViewerTimezoneMiddleware:
    """Pure ASGI, so the value is visible to streaming bodies too."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        raw = dict(scope.get("headers") or []).get(HEADER.encode())
        token = _tz.set(parse(raw.decode("latin-1") if raw else None))
        try:
            await self.app(scope, receive, send)
        finally:
            _tz.reset(token)
