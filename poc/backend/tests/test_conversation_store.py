# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Conversation store: SQLite persistence + owner isolation.

The old in-memory LRU lost everything on restart and had no per-user scoping.
These cover the two properties that fixed: history survives a restart, and
one owner can never read/list/delete another owner's conversations.
"""

import importlib

import pytest

from backend import conversation


@pytest.fixture
def store(tmp_path, monkeypatch):
    """Fresh module state pointed at a temp DB, so each test is isolated and the
    reload trick below genuinely simulates a cold start."""
    monkeypatch.setenv("RST_CONVERSATION_DB", str(tmp_path / "conv.db"))
    mod = importlib.reload(conversation)
    return mod


async def test_persists_across_restart(store, tmp_path, monkeypatch):
    conv_id, _ = await store.get_or_create(None, owner="alice")
    await store.append_turn(conv_id, {"question": "cpu?", "dsl": {"q": 1}}, owner="alice")

    # Simulate a gateway restart: reload the module (clears all in-process state)
    # while keeping the same DB file. The old LRU would return None here.
    monkeypatch.setenv("RST_CONVERSATION_DB", str(tmp_path / "conv.db"))
    fresh = importlib.reload(conversation)

    got = await fresh.get(conv_id, owner="alice")
    assert got is not None
    assert got["turns"][0]["question"] == "cpu?"


async def test_owner_isolation_get_and_list(store):
    a_id, _ = await store.get_or_create(None, owner="alice")
    await store.append_turn(a_id, {"question": "alice-q", "dsl": None}, owner="alice")
    b_id, _ = await store.get_or_create(None, owner="bob")
    await store.append_turn(b_id, {"question": "bob-q", "dsl": None}, owner="bob")

    # B cannot read A's conversation.
    assert await store.get(a_id, owner="bob") is None
    # Each owner's list contains only their own.
    a_list = await store.list_all(owner="alice")
    b_list = await store.list_all(owner="bob")
    assert [c["id"] for c in a_list["conversations"]] == [a_id]
    assert [c["id"] for c in b_list["conversations"]] == [b_id]
    assert a_list["total"] == 1 and b_list["total"] == 1


async def test_owner_isolation_delete_denied(store):
    a_id, _ = await store.get_or_create(None, owner="alice")

    # B's delete is a no-op; A's conversation survives.
    assert await store.delete(a_id, owner="bob") is False
    assert await store.get(a_id, owner="alice") is not None
    # Owner can delete their own.
    assert await store.delete(a_id, owner="alice") is True
    assert await store.get(a_id, owner="alice") is None


async def test_turn_retention_and_summary(store):
    conv_id, _ = await store.get_or_create(None, owner="alice")
    for i in range(store.TURN_RETAIN + 3):
        await store.append_turn(conv_id, {"question": f"q{i}", "dsl": None}, owner="alice")
    got = await store.get(conv_id, owner="alice")
    assert len(got["turns"]) == store.TURN_RETAIN  # capped
    summary = (await store.list_all(owner="alice"))["conversations"][0]
    assert summary["turn_count"] == store.TURN_RETAIN
    assert summary["first_question"] == "q3"  # oldest retained turn


async def test_none_owner_matches_any(store):
    """An unscoped (None) caller — demo/internal — sees everything, and legacy
    rows with no owner are visible to any scoped caller."""
    a_id, _ = await store.get_or_create(None, owner="alice")
    assert await store.get(a_id, owner=None) is not None
    assert (await store.list_all(owner=None))["total"] == 1


async def test_expired_not_listed(store, monkeypatch):
    monkeypatch.setenv("RST_CONVERSATION_TTL_DAYS", "7")
    conv_id, _ = await store.get_or_create(None, owner="alice")

    # Backdate last_at well past the TTL directly in the DB.
    conn = store._connect()
    try:
        conn.execute(
            "UPDATE conversations SET last_at = ? WHERE id = ?",
            (0.0, conv_id),  # unix epoch — decades stale
        )
        conn.commit()
    finally:
        conn.close()

    assert await store.get(conv_id, owner="alice") is None
    assert (await store.list_all(owner="alice"))["total"] == 0
