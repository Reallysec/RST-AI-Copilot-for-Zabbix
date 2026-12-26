# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import pytest
from backend.inspection import checks


def test_compare_all_ops():
    assert checks.compare(90, "gt", 85)
    assert not checks.compare(80, "gt", 85)
    assert checks.compare(85, "ge", 85)
    assert checks.compare(0, "eq", 0)
    assert checks.compare(1, "ne", 0)
    assert checks.compare(5, "lt", 10)
    assert checks.compare(10, "le", 10)


@pytest.mark.asyncio
async def test_metric_threshold_flags_over(monkeypatch):
    async def fake_call(method, params=None):
        assert method == "item.get"
        return [{"key_": "system.cpu.util", "lastvalue": "92",
                 "hosts": [{"host": "web-1"}]},
                {"key_": "system.cpu.util", "lastvalue": "40",
                 "hosts": [{"host": "web-2"}]}]
    class FakeClient:
        call = staticmethod(fake_call)
    monkeypatch.setattr(checks.zabbix_client, "get_client", lambda: FakeClient())
    monkeypatch.setattr(checks.zabbix_client, "resolve_group_ids",
                        lambda g: _async_list(["10"]))
    check = {"id": "cpu_high", "type": "metric_threshold", "item_key": "system.cpu.util",
             "comparator": "gt", "threshold": 85.0, "host_group": "", "severity": "high"}
    res = await checks.run_check(check, default_group="Linux servers")
    hosts = {f["host"] for f in res["findings"]}
    assert hosts == {"web-1"} and res["error"] is None


async def _async_list(v):
    return v


def test_map_zbx_severity_table():
    assert checks.map_zbx_severity("0", "high") == "low"
    assert checks.map_zbx_severity("1", "high") == "low"
    assert checks.map_zbx_severity("2", "high") == "medium"
    assert checks.map_zbx_severity("3", "high") == "medium"
    assert checks.map_zbx_severity("4", "low") == "high"
    assert checks.map_zbx_severity("5", "low") == "critical"


def test_map_zbx_severity_fallback_on_missing_or_unknown():
    assert checks.map_zbx_severity(None, "high") == "high"
    assert checks.map_zbx_severity("", "critical") == "critical"
    assert checks.map_zbx_severity("9", "medium") == "medium"


@pytest.mark.asyncio
async def test_problem_summary_uses_real_severity(monkeypatch):
    # Zabbix 7.0 problem.get 不支持 selectHosts → problem.get(objectid) + trigger.get 解析 host
    calls: list[str] = []

    async def fake_call(method, params=None):
        calls.append(method)
        if method == "problem.get":
            assert "selectHosts" not in params, "problem.get 不接受 selectHosts"
            assert "severity" in params["output"]
            return [
                {"eventid": "1", "name": "磁盘满", "severity": "5", "objectid": "t1"},
                {"eventid": "2", "name": "负载略高", "severity": "2", "objectid": "t2"},
                {"eventid": "3", "name": "未知级别", "objectid": "t3"},
            ]
        if method == "trigger.get":
            assert set(params["triggerids"]) == {"t1", "t2", "t3"}
            return [
                {"triggerid": "t1", "hosts": [{"host": "db-1"}]},
                {"triggerid": "t2", "hosts": [{"host": "web-1"}]},
                {"triggerid": "t3", "hosts": [{"host": "web-2"}]},
            ]
        raise AssertionError(f"unexpected method {method}")

    class FakeClient:
        call = staticmethod(fake_call)
    monkeypatch.setattr(checks.zabbix_client, "get_client", lambda: FakeClient())
    monkeypatch.setattr(checks.zabbix_client, "resolve_group_ids",
                        lambda g: _async_list([]))
    check = {"id": "problems", "type": "problem_summary", "item_key": "",
             "comparator": "eq", "threshold": 0.0, "host_group": "", "severity": "medium"}
    res = await checks.run_check(check, default_group="")
    by_host = {f["host"]: f["severity"] for f in res["findings"]}
    assert by_host == {"db-1": "critical", "web-1": "medium", "web-2": "medium"}
    assert res["error"] is None
    assert "problem.get" in calls and "trigger.get" in calls


@pytest.mark.asyncio
async def test_problem_summary_no_problems_skips_trigger_lookup(monkeypatch):
    calls: list[str] = []

    async def fake_call(method, params=None):
        calls.append(method)
        if method == "problem.get":
            return []
        raise AssertionError("trigger.get should not be called when no problems")

    class FakeClient:
        call = staticmethod(fake_call)
    monkeypatch.setattr(checks.zabbix_client, "get_client", lambda: FakeClient())
    monkeypatch.setattr(checks.zabbix_client, "resolve_group_ids",
                        lambda g: _async_list([]))
    check = {"id": "problems", "type": "problem_summary", "item_key": "",
             "comparator": "eq", "threshold": 0.0, "host_group": "", "severity": "medium"}
    res = await checks.run_check(check, default_group="")
    assert res["findings"] == [] and res["error"] is None
    assert calls == ["problem.get"]


@pytest.mark.asyncio
async def test_run_check_missing_type_no_exception():
    """Verify that run_check handles missing 'type' field gracefully without raising KeyError."""
    check = {"id": "test_check", "item_key": "system.cpu.util",
             "comparator": "gt", "threshold": 85.0, "severity": "high"}
    # Missing "type" field
    res = await checks.run_check(check, default_group="Linux servers")
    assert res["check_id"] == "test_check"
    assert res["type"] is None
    assert res["error"] is not None
    assert "error" in res


@pytest.mark.asyncio
async def test_run_check_missing_id_no_exception():
    """Verify that run_check handles missing 'id' field gracefully without raising KeyError."""
    check = {"type": "metric_threshold", "item_key": "system.cpu.util",
             "comparator": "gt", "threshold": 85.0, "severity": "high"}
    # Missing "id" field
    res = await checks.run_check(check, default_group="Linux servers")
    assert res["check_id"] is None
    assert res["type"] == "metric_threshold"
    assert res["error"] is not None
    assert "error" in res
