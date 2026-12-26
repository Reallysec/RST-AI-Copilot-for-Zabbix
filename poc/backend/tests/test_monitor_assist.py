# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Monitoring-config assistant: normalizers, KB grounding, routes (mocked LLM + Zabbix RPC)."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import audit
from backend import detection_rule_assist as dra
from backend import monitor_assist_routes as mar
from backend import zabbix_client as zc


class FakeZbx:
    def __init__(self, handlers):
        self.handlers, self.calls = handlers, []

    async def call(self, method, params=None):
        self.calls.append((method, params))
        h = self.handlers.get(method)
        return h(params) if callable(h) else (h or [])


class FakeRouter:
    def __init__(self, payload):
        self.payload, self.prompts = payload, []

    async def chat_completion(self, **kw):
        self.prompts.append(kw["messages"][1]["content"])
        if isinstance(self.payload, Exception):
            raise self.payload
        content = json.dumps(self.payload, ensure_ascii=False)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))]), None


@pytest.fixture
def env(monkeypatch):
    events = []
    monkeypatch.setattr(audit, "write_event", lambda action, **kw: (action, kw))
    monkeypatch.setattr(audit, "fire_and_forget", events.append)
    monkeypatch.setattr(dra, "mask_doc", lambda d: d)
    zc.invalidate_mapping_cache()
    app = FastAPI()
    app.include_router(mar.router)

    def setup(llm_payload, zbx_handlers=None):
        router = FakeRouter(llm_payload)
        monkeypatch.setattr(dra, "get_router", lambda: router)
        fake = FakeZbx({"hostgroup.get": [{"groupid": "2", "name": "Core"}], **(zbx_handlers or {})})
        monkeypatch.setattr(zc, "get_client", lambda: fake)
        return TestClient(app), router, fake

    setup.events = events
    return setup


def test_kb_lookup_prefers_vendor_and_tags():
    hits = dra.kb_lookup("华为交换机 CPU 利用率", vendor="huawei")
    assert hits[0]["oid"] == "1.3.6.1.4.1.2011.5.25.31.1.1.1.1.5"
    assert all(h["vendor"] not in ("cisco", "juniper") for h in hits)


def test_item_key_route_grounds_prompt_and_marks_verified(env):
    client, router, _ = env({
        "suggestions": [
            {"name": "CPU", "item_type": "snmp", "key": "system.cpu.util[hwEntityCpuUsage.{#SNMPINDEX}]",
             "snmp_oid": "1.3.6.1.4.1.2011.5.25.31.1.1.1.1.5.{#SNMPINDEX}", "value_type": "float", "units": "%"},
            {"name": "made up", "item_type": "bogus", "key": "foo.bar", "snmp_oid": "1.3.6.1.4.1.99999.1"},
            {"name": "no key"},
        ],
        "confidence": "high",
    })
    r = client.post("/api/monitor-assist/item-key", json={"question": "华为 CPU 利用率", "vendor": "huawei"})
    assert r.status_code == 200
    s = r.json()["suggestions"]
    assert len(s) == 2 and s[0]["kb_verified"] is True and s[0]["lld"] is True
    assert s[1]["kb_verified"] is False and s[1]["item_type"] == "snmp"   # bogus type → inferred from OID
    assert "hwEntityCpuUsage" in router.prompts[0]                        # KB entry reached the prompt
    assert env.events[0][0] == "monitor_assist_item_key"


def test_item_key_empty_question_400(env):
    client, _, _ = env({})
    assert client.post("/api/monitor-assist/item-key", json={"question": "  "}).status_code == 400


def test_lld_draft_warns_on_prototype_without_macro():
    out = dra.normalize_lld({"rule": {
        "name": "Interfaces", "key": "net.if.discovery", "item_type": "zabbix_agent",
        "item_prototypes": [{"name": "in", "key": "net.if.in[eth0]"}, {"name": "ok", "key": "net.if.in[\"{#IFNAME}\"]"}],
        "trigger_prototypes": [{"name": "down", "expression": "last(/{HOST.HOST}/net.if.status[{#IFNAME}])=2", "severity": "nope"}],
    }})
    assert out["draft_only"] is True and len(out["rule"]["item_prototypes"]) == 2
    assert any("net.if.in[eth0]" in w for w in out["warnings"])
    assert out["rule"]["trigger_prototypes"][0]["severity"] == "warning"
    assert dra.normalize_lld({"rule": None, "explanation": "x"})["rule"] is None


def test_template_recommend_drops_invented_names(env):
    templates = [{"templateid": "1", "name": "Huawei VRP by SNMP", "description": ""},
                 {"templateid": "2", "name": "Cisco IOS by SNMP", "description": ""},
                 {"templateid": "3", "name": "Linux by Zabbix agent", "description": ""}]

    def host_get(p):
        if p.get("filter"):
            return [{"hostid": "10", "name": "sw1"}] if p["filter"].get("name") == ["sw1"] else []
        return [{"hostid": "10", "name": "sw1", "inventory": {"vendor": "Huawei"},
                 "interfaces": [{"type": "2"}], "parentTemplates": []}]

    client, router, _ = env(
        {"recommendations": [{"name": "Huawei VRP by SNMP", "reason": "sysObjectID 2011", "confidence": "high"},
                             {"name": "Totally Fake Template", "reason": "x"}]},
        {"host.get": host_get, "template.get": templates,
         "item.get": [{"key_": "system.objectid[sysObjectID.0]", "lastvalue": "1.3.6.1.4.1.2011.2.23.96"}]},
    )
    r = client.post("/api/monitor-assist/template-recommend", json={"index": "Core", "host": "sw1"})
    assert r.status_code == 200
    recs = r.json()["recommendations"]
    assert [x["name"] for x in recs] == ["Huawei VRP by SNMP"] and recs[0]["templateid"] == "1"
    assert "Huawei VRP by SNMP" in router.prompts[0]


def test_template_host_outside_scope_404(env):
    client, _, _ = env({}, {"host.get": []})
    r = client.post("/api/monitor-assist/template-recommend", json={"index": "Core", "host": "ghost"})
    assert r.status_code == 404


UNSUPPORTED = [
    {"itemid": "100", "key_": "net.if.in[ifHCInOctets.3]", "name": "in", "type": "20", "snmp_oid": "1.3.6.1.2.1.31.1.1.1.6.3",
     "error": "No Such Instance currently exists at this OID", "hosts": [{"name": "sw1"}], "preprocessing": []},
    {"itemid": "101", "key_": "custom.x", "name": "x", "type": "0", "error": "Unsupported item key.", "hosts": [{"name": "sw1"}]},
]


def test_classify_error():
    assert dra.classify_error("No Such Object available on this agent at this OID")["category"] == "snmp_oid"
    assert dra.classify_error("Timeout while connecting to \"10.0.0.1:161\".")["category"] == "snmp_timeout"
    assert dra.classify_error("Cannot apply multiplier \"8\" to value of type \"string\"")["category"] == "preprocessing"
    assert dra.classify_error("weird")["category"] == "other"


def test_unsupported_route_merges_diagnosis_and_scopes_query(env):
    client, _, fake = env(
        {"diagnoses": [{"itemid": "100", "cause": "接口已删除", "fix_steps": ["删除监控项"], "confidence": "high"},
                       {"itemid": "999", "cause": "invented"}], "summary": "s"},
        {"item.get": UNSUPPORTED},
    )
    r = client.post("/api/monitor-assist/unsupported", json={"index": "Core"})
    body = r.json()
    assert r.status_code == 200 and body["degraded"] is False
    assert [i["itemid"] for i in body["items"]] == ["100", "101"]
    assert body["items"][0]["diagnosis"]["cause"] == "接口已删除" and "diagnosis" not in body["items"][1]
    assert body["items"][1]["category"] == "unsupported_key"
    item_call = [p for m, p in fake.calls if m == "item.get"][0]
    assert item_call["filter"] == {"state": 1} and item_call["groupids"] == ["2"]


def test_unsupported_degrades_when_llm_down(env):
    client, _, _ = env(RuntimeError("provider down"), {"item.get": UNSUPPORTED})
    body = client.post("/api/monitor-assist/unsupported", json={"index": "Core"}).json()
    assert body["degraded"] is True and body["items"][0]["category"] == "snmp_oid"


def test_item_key_stream(env, monkeypatch):
    client, _, _ = env({})

    async def fake_stream(system, user):
        yield {"type": "chunk", "text": "{"}
        yield {"type": "done", "payload": {"suggestions": [{"key": "icmppingloss", "item_type": "simple"}]}}

    import backend.llm as llm
    monkeypatch.setattr(llm, "stream_structured", fake_stream)
    r = client.post("/api/monitor-assist/item-key/stream", json={"question": "ping 丢包"})
    events = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
    assert events[0]["type"] == "meta" and events[-1]["type"] == "done"
    assert events[-1]["result"]["suggestions"][0]["kb_verified"] is True
