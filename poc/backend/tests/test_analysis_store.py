# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Analysis archive: SQLite persistence + owner isolation + derive/summary."""

import importlib

import pytest

from backend import analysis_store


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_ANALYSIS_DB", str(tmp_path / "analysis.db"))
    # field_masking.current_mode() is called by record(); it must import cleanly.
    return importlib.reload(analysis_store)


_INV = {
    "alert_type": "SSH 暴力破解", "severity": "high", "summary": "多次失败登录",
    "affected_assets": [{"type": "host", "id": "web-01"}],
}
_TRIAGE = {
    "total_clusters": 2,
    "clusters": [
        {"severity": "critical", "recommendation": "隔离主机", "priority_rank": 1},
        {"severity": "low", "recommendation": "忽略", "priority_rank": 2},
    ],
}


async def test_record_and_get_investigation(store):
    rid = await store.record("investigation", _INV, owner="alice")
    assert rid
    rec = await store.get_record(rid, owner="alice")
    assert rec["kind"] == "investigation"
    assert rec["title"] == "SSH 暴力破解"
    assert rec["severity"] == "high"
    assert rec["subject"] == {"type": "host", "value": "web-01"}
    assert rec["payload"]["summary"] == "多次失败登录"


async def test_triage_derive_max_severity(store):
    rid = await store.record("triage", _TRIAGE, owner="alice")
    rec = await store.get_record(rid, owner="alice")
    assert rec["severity"] == "critical"          # max across clusters
    assert rec["title"] == "2 个 cluster 分诊"


async def test_owner_isolation(store):
    a = await store.record("investigation", _INV, owner="alice")
    await store.record("triage", _TRIAGE, owner="bob")

    assert await store.get_record(a, owner="bob") is None   # B can't read A's
    a_list = await store.list_records(None, 30, None, owner="alice")
    b_list = await store.list_records(None, 30, None, owner="bob")
    assert a_list["total"] == 1 and b_list["total"] == 1
    assert a_list["records"][0]["id"] == a


async def test_kind_filter(store):
    await store.record("investigation", _INV, owner="alice")
    await store.record("triage", _TRIAGE, owner="alice")
    inv = await store.list_records("investigation", 30, None, owner="alice")
    assert [r["kind"] for r in inv["records"]] == ["investigation"]


async def test_none_owner_sees_all(store):
    await store.record("investigation", _INV, owner="alice")
    assert (await store.list_records(None, 30, None, owner=None))["total"] == 1


async def test_expired_hidden(store, monkeypatch):
    monkeypatch.setenv("RST_ANALYSIS_TTL_DAYS", "30")
    rid = await store.record("investigation", _INV, owner="alice")
    conn = store._connect()
    try:
        conn.execute("UPDATE analysis_records SET created_at = 0.0 WHERE id = ?", (rid,))
        conn.commit()
    finally:
        conn.close()
    assert await store.get_record(rid, owner="alice") is None
    assert (await store.list_records(None, 30, None, owner="alice"))["total"] == 0


async def test_q_filters_title_summary_subject(store):
    await store.record("investigation", _INV, owner="alice")
    await store.record("triage", _TRIAGE, owner="alice")
    hit = await store.list_records(None, 30, None, owner="alice", q="web-01")
    assert [r["kind"] for r in hit["records"]] == ["investigation"] and hit["total"] == 1
    assert (await store.list_records(None, 30, None, owner="alice", q="隔离"))["total"] == 1
    # LIKE wildcards in the term are literal, not "match everything".
    assert (await store.list_records(None, 30, None, owner="alice", q="%"))["total"] == 0


async def test_default_listing_hides_unlisted_kinds(store):
    # /api/explain-result archives as result_explain; the records page's "All"
    # tab must not show it (it has no renderer for that kind).
    await store.record("investigation", _INV, owner="alice")
    await store.record("triage", _TRIAGE, owner="alice")
    rid = await store.record("result_explain", {"summary": "x", "severity": "low"}, owner="alice")
    listed = await store.list_records(None, 30, None, owner="alice")
    assert listed["total"] == 2
    assert {r["kind"] for r in listed["records"]} == {"investigation", "triage"}
    # Explicit kind filter still works, and the record itself stays readable.
    assert (await store.list_records("triage", 30, None, owner="alice"))["total"] == 1
    assert (await store.get_record(rid, owner="alice"))["kind"] == "result_explain"
