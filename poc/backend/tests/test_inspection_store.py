# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import pytest
from backend.inspection import store

@pytest.mark.asyncio
async def test_insert_and_get(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_AUDIT_DB", str(tmp_path / "audit.db"))
    await store.init()
    rep = {"id": "r1", "task_id": "daily", "task_name": "每日巡检",
           "created_at": "2026-07-03T00:00:00+00:00", "status": "ok",
           "severity_max": "high", "findings_count": 2, "summary": "两项异常",
           "markdown": "# 报告", "payload_json": "{}"}
    await store.insert(rep)
    got = await store.get_report("r1")
    assert got["markdown"] == "# 报告"
    rows = await store.list_reports()
    assert rows[0]["id"] == "r1" and "markdown" not in rows[0]


@pytest.mark.asyncio
async def test_latest_for_task_returns_most_recent_and_isolates_task(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_AUDIT_DB", str(tmp_path / "audit.db"))
    await store.init()

    def rep(rid, task_id, created_at):
        return {"id": rid, "task_id": task_id, "task_name": "t",
                "created_at": created_at, "status": "ok", "severity_max": "low",
                "findings_count": 0, "summary": "", "markdown": "#",
                "payload_json": f'{{"id":"{rid}"}}'}

    await store.insert(rep("a1", "daily", "2026-07-01T00:00:00+00:00"))
    await store.insert(rep("a2", "daily", "2026-07-03T00:00:00+00:00"))
    await store.insert(rep("b1", "weekly", "2026-07-05T00:00:00+00:00"))

    latest = await store.latest_for_task("daily")
    assert latest["id"] == "a2"                 # 最近一条
    assert "payload_json" in latest             # 含完整 payload
    assert (await store.latest_for_task("weekly"))["id"] == "b1"   # 隔离 task_id
    assert await store.latest_for_task("missing") is None
