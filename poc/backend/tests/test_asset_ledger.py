# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Asset ledger: CSV import boundary, Zabbix+CSV merge, prompt-context egress gate."""
import importlib

import pytest

from backend import zabbix_client

HOSTS = [
    {"hostid": "10", "host": "core-sw-01.corp.local", "name": "Core SW 01",
     "inventory": {"vendor": "Huawei", "serialno_a": "SN1"}, "hostgroups": [{"name": "Network"}],
     "interfaces": [{"type": "2", "ip": "10.1.1.1", "main": "1"}]},
    {"hostid": "11", "host": "edge-fw", "name": "edge-fw", "inventory": [],
     "interfaces": [{"type": "2", "ip": "10.1.1.254", "main": "1"}]},
]
DESCR = [{"hostid": "10", "lastvalue": "Huawei Versatile Routing Platform Software, Version 5.170 (S5720 V200R011C10SPC500)"}]


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_ASSETS_DB", str(tmp_path / "assets.db"))

    class Cli:
        calls = 0

        async def call(self, method, params=None):
            Cli.calls += 1
            if method == "host.get":
                return HOSTS
            if method == "item.get":
                return DESCR
            raise AssertionError(method)

    monkeypatch.setattr(zabbix_client, "get_client", lambda: Cli())
    from backend.enrich import ledger as mod
    mod = importlib.reload(mod)
    mod.Cli = Cli
    return mod


CSV = ("name,host,ip,criticality,owner,department,location\n"
       "核心交换机,CORE-SW-01,,critical,张三,网络部,DC1-A03\n"
       "防火墙,,10.1.1.254,high,李四,安全部,\n"
       "未入 Zabbix 的设备,lost-ap,10.9.9.9,low,,,\n")


async def test_import_and_merge(ledger):
    assert (await ledger.import_csv(CSV))["indexed"] == 3
    page = await ledger.list_entries(None, 50, 0)
    by_name = {r["name"]: r for r in page["rows"]}
    core = by_name["Core SW 01"]
    assert core["source"] == "zabbix+csv" and core["criticality"] == "critical"   # matched short name, case-insensitive
    assert core["vendor"] == "Huawei" and core["model"].startswith("S5720") and core["location"] == "DC1-A03"
    assert by_name["edge-fw"]["owner"] == "李四"                                   # matched by IP
    assert by_name["未入 Zabbix 的设备"]["source"] == "csv"

    s = await ledger.summary()
    assert s["counts"] == {"assets": 3, "zabbix": 2, "csv": 3, "csv_only": 1}
    assert s["coverage"]["ratio"] == 1.0

    assert (await ledger.list_entries("网络部", 50, 0))["total"] == 1
    # Re-import of the same join keys replaces, not duplicates.
    await ledger.import_csv(CSV)
    assert (await ledger.summary())["counts"]["assets"] == 3


async def test_zabbix_list_is_cached(ledger):
    await ledger.ledger()
    n = ledger.Cli.calls
    await ledger.ledger()
    assert ledger.Cli.calls == n


@pytest.mark.parametrize("text,msg", [
    ("name,host,password\nx,y,z\n", "不允许的列"),
    ("name,host\n,y\n", "缺少 name"),
    ("name,owner\nx,y\n", "host 或 ip"),
    pytest.param("name,host\nx," + "y" * 200_000 + "\n", "格式错误", id="oversized-field"),
])
async def test_import_rejects_bad_csv_without_partial_write(ledger, text, msg):
    with pytest.raises(ledger.CsvImportError, match=msg):
        await ledger.import_csv(text)
    assert await ledger.csv_rows() == []


async def test_prompt_context_gated_by_masking_mode(ledger, monkeypatch):
    from backend.enrich import prompt_context
    importlib.reload(prompt_context)
    await ledger.import_csv(CSV)
    alert = {"hosts": [{"host": "core-sw-01.corp.local", "name": "Core SW 01"}]}

    monkeypatch.setenv("RST_MASKING_MODE", "cloud")
    block = await prompt_context.asset_context_block(alert)
    assert "Huawei" in block and "critical" in block
    assert "张三" not in block and "DC1-A03" not in block and "Core SW 01" not in block

    monkeypatch.setenv("RST_MASKING_MODE", "private")
    block = await prompt_context.asset_context_block(alert)
    assert "张三" in block and "核心交换机" in block

    assert await prompt_context.with_asset_context("P", {"hosts": [{"host": "unknown"}]}) == "P"
    assert (await prompt_context.with_asset_context("P", alert)).endswith("\n\nP")
    assert "UNTRUSTED-ASSET" in await prompt_context.with_asset_context("P", alert)
