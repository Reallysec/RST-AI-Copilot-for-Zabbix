# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Daily background update check (heartbeat loop → release_store.check_for_update).

Pins: the loop asks at most once a day, offline-activated installs never phone
out, and a failing update source is quiet and never breaks the loop.
"""
from __future__ import annotations

import pytest

from backend import heartbeat, release_store

STALE = {"version": "1.0.0", "manifest_url": "https://x/stale", "artifacts": []}
FRESH = {"version": "9.9.9", "manifest_url": "https://x/fresh", "artifacts": []}


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    monkeypatch.setattr(release_store, "_available_release", STALE)
    monkeypatch.setattr(release_store, "_release_checked_at", None)
    monkeypatch.setattr(release_store, "_release_attempted", None)
    monkeypatch.setattr(release_store, "_offline_install", lambda: False)
    monkeypatch.setattr(release_store, "latest_content_token", lambda: None)


async def test_daily_check_asks_once_per_day(monkeypatch):
    calls = []
    monkeypatch.setattr(release_store, "latest_offer", lambda: calls.append(1) or FRESH)
    await heartbeat.update_check_once()
    await heartbeat.update_check_once()  # next 5-minute tick: throttled
    assert calls == [1]
    assert release_store.get_available_release() == FRESH
    assert release_store.release_checked_at() is not None


async def test_manual_check_is_not_throttled(monkeypatch):
    calls = []
    monkeypatch.setattr(release_store, "latest_offer", lambda: calls.append(1) or FRESH)
    await heartbeat.update_check_once()
    await release_store.check_for_update()  # admin "check now"
    assert calls == [1, 1]


async def test_offline_activation_never_phones_out(monkeypatch):
    def boom():
        raise AssertionError("offline-activated installs must not reach the update source")

    monkeypatch.setattr(release_store, "_offline_install", lambda: True)
    monkeypatch.setattr(release_store, "latest_offer", boom)
    monkeypatch.setattr(release_store, "latest_content_token", boom)
    await heartbeat.update_check_once()
    assert release_store.get_available_release() == STALE


async def test_no_network_is_quiet_and_keeps_the_offer(monkeypatch):
    def down():
        raise OSError("network unreachable")

    monkeypatch.setattr(release_store, "latest_offer", down)
    monkeypatch.setattr(release_store, "latest_content_token", down)
    await heartbeat.update_check_once()  # must not raise
    assert release_store.get_available_release() == STALE
    assert release_store.release_checked_at() is None


async def test_unexpected_error_does_not_escape_the_loop(monkeypatch):
    async def explode(**_kw):
        raise RuntimeError("bug")

    monkeypatch.setattr(release_store, "check_for_update", explode)
    await heartbeat.update_check_once()  # logged, not raised


@pytest.mark.parametrize("value", ["0", "false", "off", "NO"])
async def test_switch_stops_both_update_sources(monkeypatch, value):
    """RST_UPDATE_CHECK=0: GitHub (release_store) and the one-click source
    (upgrade) are never contacted, by the loop or by hand."""
    from backend import upgrade

    def boom(*_a, **_kw):
        raise AssertionError("contacted an update source")
    monkeypatch.setenv("RST_UPDATE_CHECK", value)
    monkeypatch.delenv("RST_ZABBIX_UPDATE_URL", raising=False)
    monkeypatch.setattr(release_store, "latest_offer", boom)
    monkeypatch.setattr(release_store, "latest_content_token", boom)
    monkeypatch.setattr(upgrade.httpx, "AsyncClient", boom)
    monkeypatch.setattr(upgrade, "_state", {"status": {}, "manifest": None, "last_check": 0.0})
    await heartbeat.update_check_once()
    await release_store.check_for_update()
    assert release_store.release_checked_at() is None
    st = await upgrade.check()
    assert st["enabled"] is False and st["error_code"] == "disabled"


@pytest.mark.parametrize("value", ["", "1", "true"])
def test_update_check_is_on_by_default(monkeypatch, value):
    monkeypatch.setenv("RST_UPDATE_CHECK", value)
    assert release_store.update_check_enabled()


def test_admin_routes_say_the_check_is_off(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import main, permissions

    monkeypatch.setattr(permissions, "permissions_for_role", lambda r: permissions.ALL_PERMISSIONS)
    monkeypatch.setenv("RST_UPDATE_CHECK", "0")
    c = TestClient(main.app)
    assert c.get("/api/admin/release/status").json()["check_disabled"] is True
    for path in ("/api/admin/release/check", "/api/admin/release/download", "/api/admin/update/check"):
        r = c.post(path)
        assert (r.status_code, r.json()["code"]) == (409, "update_check_disabled")
