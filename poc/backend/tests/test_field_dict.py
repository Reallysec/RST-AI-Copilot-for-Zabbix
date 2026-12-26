# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
from backend import field_dict
from backend.tests.fake_zabbix import FakeZabbix


async def test_field_dict_groups_keys_and_exposes_name_units(monkeypatch):
    items = [
        {"key_": "system.cpu.util", "name": "CPU utilization", "units": "%",
         "value_type": "0", "lastvalue": "12.5", "hosts": [{"name": "sw-01"}]},
        {"key_": "system.cpu.util", "name": "CPU utilization", "units": "%",
         "value_type": "0", "lastvalue": "12.5", "hosts": [{"name": "sw-02"}]},
        {"key_": "agent.version", "name": "Agent version", "units": "",
         "value_type": "1", "lastvalue": "", "hosts": [{"name": "sw-01"}]},
    ]
    fake = FakeZabbix({"item.get": items})
    monkeypatch.setattr(field_dict, "get_client", lambda: fake)

    async def _groups(_name):
        return ["7"]

    monkeypatch.setattr(field_dict, "resolve_group_ids", _groups)

    r = await field_dict.get_field_dictionary("Network devices")

    assert r["doc_count"] == 2
    assert r["total_fields_in_mapping"] == 2
    by = {f["name"]: f for f in r["fields"]}
    cpu = by["system.cpu.util"]
    assert cpu["type"] == "float"
    assert cpu["item_name"] == "CPU utilization"
    assert cpu["units"] == "%"
    assert cpu["cardinality_approx"] == 1
    assert cpu["samples"] == [{"value": "12.5", "count": 2}]
    # No last value → no samples, cardinality unknown.
    assert by["agent.version"]["samples"] == []
    assert by["agent.version"]["cardinality_approx"] is None
