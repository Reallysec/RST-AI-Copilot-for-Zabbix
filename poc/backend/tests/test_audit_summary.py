# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Audit store summary: the shape the audit page draws (KPIs, action mix, volume)."""
from __future__ import annotations

import asyncio

from backend import audit_store


def _ev(ts, action, outcome="success", user="alice", duration=None):
    return {"@timestamp": ts, "action": action, "outcome": outcome,
            "user": {"username": user}, "duration_ms": duration}


def test_summary_counts_filters_and_buckets(tmp_path, monkeypatch):
    monkeypatch.setattr(audit_store, "_DB_PATH", tmp_path / "audit.db")
    monkeypatch.setattr(audit_store, "_init_done", False)
    for e in [
        _ev("2026-10-05T10:05:00+00:00", "generate", duration=100),
        _ev("2026-10-05T10:20:00+00:00", "generate", "fail", duration=300),
        _ev("2026-10-05T11:10:00+00:00", "login", user="bob"),
        _ev("2026-10-04T09:00:00+00:00", "generate"),  # outside the window
    ]:
        asyncio.run(audit_store.insert(e))

    s = asyncio.run(audit_store.summary(
        from_ts="2026-10-05T10:00:00+00:00", to_ts="2026-10-05T12:00:00+00:00"))
    assert s["by_action"] == [{"key": "generate", "count": 2}, {"key": "login", "count": 1}]
    assert {"key": "fail", "count": 1} in s["by_outcome"]
    assert s["by_user"][0] == {"key": "alice", "count": 2}
    assert s["duration_p50_ms"] == 100.0 and s["duration_p95_ms"] == 300.0
    # 2h window → 5-minute buckets spanning the whole window, failures split out
    assert len(s["over_time"]) == 25
    assert sum(b["count"] for b in s["over_time"]) == 3
    assert sum(b["failed"] for b in s["over_time"]) == 1

    only_login = asyncio.run(audit_store.summary(
        from_ts="2026-10-05T10:00:00+00:00", to_ts="2026-10-05T12:00:00+00:00", action="login"))
    assert only_login["by_action"] == [{"key": "login", "count": 1}]
    assert only_login["duration_p50_ms"] is None  # "no timing" is not "0 ms"


def test_action_filter_accepts_a_comma_list(tmp_path, monkeypatch):
    monkeypatch.setattr(audit_store, "_DB_PATH", tmp_path / "audit.db")
    monkeypatch.setattr(audit_store, "_init_done", False)
    for e in [
        _ev("2026-10-05T10:05:00+00:00", "generate"),
        _ev("2026-10-05T10:10:00+00:00", "explain_log", "fail"),
        _ev("2026-10-05T10:15:00+00:00", "login"),
        _ev("2026-10-05T10:20:00+00:00", "settings_save"),
    ]:
        asyncio.run(audit_store.insert(e))
    win = dict(from_ts="2026-10-05T10:00:00+00:00", to_ts="2026-10-05T12:00:00+00:00")

    s = asyncio.run(audit_store.summary(**win, action="generate, explain_log,"))
    assert sorted(b["key"] for b in s["by_action"]) == ["explain_log", "generate"]
    assert sum(b["count"] for b in s["over_time"]) == 2
    assert sum(b["failed"] for b in s["over_time"]) == 1

    total, events = asyncio.run(audit_store.query(**win, action="generate,explain_log", size=10))
    assert total == 2 and {e["action"] for e in events} == {"generate", "explain_log"}
