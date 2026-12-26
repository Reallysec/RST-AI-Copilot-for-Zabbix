# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""monitor_kb.json integrity: OID format, no duplicates, every entry carries verified/source.

OIDs were resolved against public MIBs (docs/MIB-VERIFICATION.md); this guards the file shape so a
hand-edited entry can't slip in malformed or unsourced.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

KB = json.loads((Path(__file__).resolve().parents[1] / "monitor_kb.json").read_text(encoding="utf-8"))["entries"]
OID_RE = re.compile(r"^1(\.(0|[1-9]\d*))+$")
MIB_RE = re.compile(r"^[A-Z][A-Za-z0-9]*(-[A-Za-z0-9]+)*-MIB$")


def test_every_entry_has_verified_flag_and_source():
    for e in KB:
        assert isinstance(e.get("verified"), bool), e["topic"]
        assert str(e.get("source") or "").strip(), e["topic"]


def test_snmp_entries_have_wellformed_oid_from_named_mib():
    for e in KB:
        if e["item_type"] == "snmp":
            assert OID_RE.match(e["oid"]), (e["topic"], e["oid"])
            assert MIB_RE.match(e["source"]), (e["topic"], e["source"])
            # Zabbix item keys are free-form; SNMP OID-field syntax (discovery[]/walk[]/get[]) never goes in the key.
            assert not re.match(r"^(discovery|walk|get)\[", e["key"]), e["key"]
        else:
            assert e["oid"] == "", e["topic"]


def test_no_duplicate_oids_keys_or_topics():
    for field in ("oid", "key", "topic"):
        vals = [e[field] for e in KB if e[field]]
        dupes = {v for v in vals if vals.count(v) > 1}
        assert not dupes, (field, dupes)


def test_oids_quoted_in_notes_are_wellformed():
    for e in KB:
        for oid in re.findall(r"\b1\.3\.6\.1(?:\.\d+)+", e["note"]):
            assert OID_RE.match(oid), (e["topic"], oid)


def test_unverified_entry_does_not_mark_suggestion_kb_verified(monkeypatch):
    from backend import detection_rule_assist as dra
    e = {"key": "x.cpu[a.{#SNMPINDEX}]", "oid": "1.3.6.1.4.1.99999.1"}
    monkeypatch.setattr(dra, "kb_entries", lambda: ({**e, "verified": False},))
    assert not dra._kb_known("x.cpu[a.1]", "1.3.6.1.4.1.99999.1.1")
    monkeypatch.setattr(dra, "kb_entries", lambda: ({**e, "verified": True},))
    assert dra._kb_known("x.cpu[a.1]", "1.3.6.1.4.1.99999.1.1")
