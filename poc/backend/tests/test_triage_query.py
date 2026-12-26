# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Unit tests for triage QUERY override normalization (event.get compat)."""

from backend.triage import _normalize_query_overrides


def test_bare_params_pass_through():
    # New placeholder format: bare event.get overrides.
    assert _normalize_query_overrides({"severities": [4, 5]}) == {"severities": [4, 5]}


def test_envelope_is_unwrapped():
    # Old placeholder format (JSON-RPC envelope) must not reach event.get as-is.
    q = {"method": "problem.get", "params": {"severities": [4, 5]}}
    assert _normalize_query_overrides(q) == {"severities": [4, 5]}


def test_problem_get_only_keys_dropped():
    # `recent`/`method` are problem.get-only and 400 on event.get.
    q = {"method": "problem.get", "params": {"severities": [0, 1], "recent": True}}
    assert _normalize_query_overrides(q) == {"severities": [0, 1]}


def test_top_level_recent_dropped():
    assert _normalize_query_overrides({"severities": [5], "recent": True}) == {"severities": [5]}


def test_empty_query():
    assert _normalize_query_overrides({}) == {}


# ── all allowed groups scope (cross-group storms) ──

import asyncio  # noqa: E402

import pytest  # noqa: E402

from backend import index_whitelist, triage  # noqa: E402


class _Cli:
    def __init__(self):
        self.calls = []

    async def call(self, method, params=None):
        self.calls.append((method, params))
        if method == "hostgroup.get":
            return [{"groupid": "10", "name": "核心网络"}, {"groupid": "11", "name": "接入交换机"},
                    {"groupid": "12", "name": "Lab"}]
        return []


@pytest.fixture
def cli(monkeypatch):
    c = _Cli()
    monkeypatch.setattr(triage, "get_client", lambda: c)
    from backend import zabbix_client
    monkeypatch.setattr(zabbix_client, "get_client", lambda: c)
    monkeypatch.setattr(index_whitelist, "_singleton", None)
    return c


def _groupids(cli):
    return [p.get("groupids", "UNSCOPED") for m, p in cli.calls if m in ("event.get", "problem.get")]


def test_all_groups_respects_whitelist(cli, monkeypatch):
    monkeypatch.setenv("RST_INDEX_WHITELIST", "核心网络,接入交换机")
    asyncio.run(triage._fetch_alerts(triage.ALL_GROUPS, None, 60, 100))
    assert _groupids(cli) == [["10", "11"], ["10", "11"]]


def test_all_groups_unscoped_without_whitelist(cli, monkeypatch):
    monkeypatch.delenv("RST_INDEX_WHITELIST", raising=False)
    asyncio.run(triage._fetch_alerts(triage.ALL_GROUPS, None, 60, 100))
    assert _groupids(cli) == ["UNSCOPED", "UNSCOPED"]


def test_all_groups_request_skips_single_group_check(monkeypatch):
    from fastapi import HTTPException

    from backend import main
    from backend.schemas import TriageBatchRequest

    monkeypatch.setenv("RST_INDEX_WHITELIST", "核心网络")
    monkeypatch.setattr(index_whitelist, "_singleton", None)
    assert main._triage_scope(TriageBatchRequest(all_groups=True)) == triage.ALL_GROUPS
    with pytest.raises(HTTPException):
        main._triage_scope(TriageBatchRequest(index="Lab"))
    with pytest.raises(HTTPException):
        main._triage_scope(TriageBatchRequest())
