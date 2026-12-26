# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Report archive (SQLite). Free to read: a lapsed or community install still opens
the reports it already has."""

from datetime import datetime, timedelta, timezone

from backend import report_store


def _report(rid, period, generated_at, summary=None):
    return {
        "id": rid, "period": period, "generated_at": generated_at,
        "start_at": generated_at, "end_at": generated_at,
        "license_status": "active", "summary": summary or {"total": 3, "success_rate": 1.0},
        "markdown": f"# {period} report {rid}",
    }


async def test_archive_insert_list_get(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_REPORT_DB", str(tmp_path / "reports.db"))
    await report_store.init()
    # Relative to now: fixed dates age past the retention window and get pruned.
    now = datetime.now(timezone.utc)
    await report_store.insert(_report("r1", "daily", (now - timedelta(days=2)).isoformat()))
    await report_store.insert(_report("r2", "weekly", (now - timedelta(days=1)).isoformat()))

    rows = await report_store.list_reports()
    assert [r["id"] for r in rows] == ["r2", "r1"]  # newest first
    assert "markdown" not in rows[0]  # list is summary-only

    daily = await report_store.list_reports(period="daily")
    assert [r["id"] for r in daily] == ["r1"]

    full = await report_store.get_report("r1")
    assert full["markdown"].startswith("# daily report")


async def test_archive_retention_prunes_old(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_REPORT_DB", str(tmp_path / "reports.db"))
    monkeypatch.setenv("RST_REPORT_RETENTION_DAYS", "30")
    await report_store.init()
    # Ancient report — older than retention; pruned on the next insert.
    await report_store.insert(_report("old", "daily", "2000-01-01T00:00:00+00:00"))
    # "now", not a fixed date: a fixed date ages past retention and gets pruned too.
    await report_store.insert(_report("new", "daily", datetime.now(timezone.utc).isoformat()))

    ids = [r["id"] for r in await report_store.list_reports()]
    assert ids == ["new"]
    assert await report_store.get_report("old") is None
