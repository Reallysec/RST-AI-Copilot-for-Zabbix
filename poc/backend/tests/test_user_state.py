# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Per-owner state store: SQLite upsert + owner bucketing."""

import importlib

import pytest

from backend import user_state


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_USERSTATE_DB", str(tmp_path / "userstate.db"))
    mod = importlib.reload(user_state)
    return mod


def test_owner_for_personal_vs_shared(store):
    assert store.owner_for("pref", {"username": "alice"}) == "alice"
    assert store.owner_for("pref", None) == "_shared"          # no SSO
    assert store.owner_for("triage_status", {"username": "alice"}) == "_team"  # shared kind
    # 触发器页的团队规则库：一人存、全队可见。
    assert store.owner_for("detection_rule", {"username": "alice"}) == "_team"


async def test_put_get_upsert(store):
    await store.put("alice", "pref", "ui", {"pageSize": 20}, "alice")
    assert await store.get("alice", "pref", "ui") == {"pageSize": 20}
    # Upsert overwrites.
    await store.put("alice", "pref", "ui", {"pageSize": 50}, "alice")
    assert (await store.get("alice", "pref", "ui"))["pageSize"] == 50


async def test_owner_isolation(store):
    await store.put("alice", "saved_query", "q1", {"q": "a"}, "alice")
    await store.put("bob", "saved_query", "q1", {"q": "b"}, "bob")
    assert (await store.get("alice", "saved_query", "q1"))["q"] == "a"
    assert (await store.get("bob", "saved_query", "q1"))["q"] == "b"
    a_items = await store.list_items("alice", "saved_query")
    assert [i["key"] for i in a_items] == ["q1"] and a_items[0]["value"]["q"] == "a"


async def test_delete(store):
    await store.put("alice", "pref", "ui", {"x": 1}, "alice")
    assert await store.delete("alice", "pref", "ui") is True
    assert await store.get("alice", "pref", "ui") is None
    assert await store.delete("alice", "pref", "ui") is False  # already gone


async def test_list_empty(store):
    assert await store.list_items("nobody", "pref") == []
