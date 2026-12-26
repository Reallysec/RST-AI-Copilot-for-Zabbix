# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Unit tests for the in-process LLM response cache (A#4)."""

import pytest

from backend import response_cache as rc


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    # Default TTL on, empty store for every test.
    monkeypatch.delenv("RST_DSL_CACHE_TTL_S", raising=False)
    rc.clear()
    yield
    rc.clear()


def test_miss_then_hit():
    key = rc.make_key("generate", "q", "logs")
    assert rc.get(key) is None                       # miss
    rc.set(key, ("dsl", "why", "high", None))
    assert rc.get(key) == ("dsl", "why", "high", None)  # hit


def test_ttl_expiry(monkeypatch):
    t = {"now": 1000.0}
    monkeypatch.setattr(rc.time, "time", lambda: t["now"])
    key = rc.make_key("generate", "q", "logs")
    rc.set(key, "v", ttl=10)
    t["now"] = 1005.0
    assert rc.get(key) == "v"        # within TTL
    t["now"] = 1011.0
    assert rc.get(key) is None       # expired, and evicted


def test_kill_switch(monkeypatch):
    monkeypatch.setenv("RST_DSL_CACHE_TTL_S", "0")
    assert rc.enabled() is False
    key = rc.make_key("generate", "q", "logs")
    rc.set(key, "v", ttl=999)        # explicit ttl still vetoed by kill-switch
    assert rc.get(key) is None


def test_key_isolation_by_masking_mode():
    # Same question+index, different masking mode → different key (no cross-mode
    # contamination). This is the guard behind folding current_mode() into the key.
    base = ("generate", "q", "logs", "fp", "v3")
    assert rc.make_key(*base, "cloud", "") != rc.make_key(*base, "airgapped", "")


def test_key_stable_across_dict_order():
    a = rc.make_key("generate", {"x": 1, "y": 2})
    b = rc.make_key("generate", {"y": 2, "x": 1})
    assert a == b


def test_lru_eviction(monkeypatch):
    monkeypatch.setattr(rc, "_MAX_ENTRIES", 3)
    for i in range(3):
        rc.set(f"k{i}", i)
    rc.get("k0")           # touch k0 → most-recently-used
    rc.set("k3", 3)        # overflow → evicts LRU (k1)
    assert rc.get("k1") is None
    assert rc.get("k0") == 0
    assert rc.get("k3") == 3
