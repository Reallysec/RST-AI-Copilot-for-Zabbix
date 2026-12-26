# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Investigation gets the trigger-dependency incident the problem belongs to, so
the verdict does not call the downstream symptoms an unrelated incident."""

from backend import correlation, investigate, triage
from test_correlation import core_storm


def _wrap(events):
    return [{"_id": e["eventid"], "_source": e} for e in events]


def _patch(monkeypatch, events, incidents):
    async def fetch(_index, _query, _window, _max):
        return _wrap(events)

    async def correlate(_alerts):
        return incidents

    monkeypatch.setattr(triage, "_fetch_alerts", fetch)
    monkeypatch.setattr(correlation, "correlate_events", correlate)


async def test_downstream_symptom_gets_root_and_rule(monkeypatch):
    events, deps = core_storm(3)
    _patch(monkeypatch, events, correlation.correlate(events, trigger_deps=deps, window_s=600))
    symptom = events[1]

    out = await investigate.with_dependency_context("P", symptom, "IDC-A", 30)

    assert out.startswith("P")
    assert "core-sw-01" in out and "srv-000: Zabbix agent 不可用" in out
    assert "下游设备" in out
    assert "不要写成\"独立事件\"" in out


async def test_root_problem_is_marked_as_root(monkeypatch):
    events, deps = core_storm(3)
    _patch(monkeypatch, events, correlation.correlate(events, trigger_deps=deps, window_s=600))

    out = await investigate.with_dependency_context("P", events[0], "IDC-A", 30)

    assert "本问题所在主机是根因设备" in out


async def test_unchanged_without_dependency_incident(monkeypatch):
    events, _ = core_storm(3)
    group_only = [{"basis": "group", "eventids": [e["eventid"] for e in events],
                   "root": {"host": "core-sw-01"}, "symptom_hosts": []}]
    _patch(monkeypatch, events, group_only)

    assert await investigate.with_dependency_context("P", events[1], "IDC-A", 30) == "P"
    assert await investigate.with_dependency_context("P", {}, "IDC-A", 30) == "P"
