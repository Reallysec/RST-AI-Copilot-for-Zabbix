# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Routes that spend an LLM call are declared at the route (llm_cost); the
rate-limit buckets read that registry.

Ported from the Elastic edition's guard: adding an LLM route without @llm_post
must turn something red.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

_APP = Path(__file__).resolve().parent.parent.parent
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

import pytest  # noqa: E402

from backend import ee_loader, llm_cost, main, rate_limit  # noqa: E402

# Snapshot. Editing it = deciding that a route spends model calls.
EXPECTED_REGISTERED = {
    "/api/alerts/ingest",  # alert summaries (Zabbix's webhook, not a user)
    "/api/generate",
    "/api/generate/stream",
    "/api/execute",  # may call repair_zabbix_call (LLM) on a failed Zabbix call
    "/api/explain-log",
    "/api/explain-result",
    "/api/suggest-angles",
    "/api/investigate-alert",
    "/api/investigate-alert/stream",
    "/api/detection-rule/generate",
    "/api/detection-rule/generate/stream",
    "/api/triage/batch",
    "/api/triage/batch/stream",
    "/api/report/incident",
    "/api/kb/search",
    "/api/platform/interpret",
    "/api/maintenance/draft",
    "/api/monitor-assist/item-key",
    "/api/monitor-assist/item-key/stream",
    "/api/monitor-assist/lld-draft",
    "/api/monitor-assist/lld-draft/stream",
    "/api/monitor-assist/template-recommend",
    "/api/monitor-assist/unsupported",
}


def test_registry_matches_expected():
    assert set(llm_cost.registered()) == EXPECTED_REGISTERED


@pytest.mark.parametrize("path", sorted(EXPECTED_REGISTERED))
def test_every_marked_route_has_a_rate_limit_bucket(path):
    """Own bucket, or aliased to one (stream twins)."""
    rate_limit.reload()
    assert rate_limit._resolve_bucket(path) is not None, f"{path} has no rate-limit bucket"


def test_registered_paths_are_real_routes():
    """A typo (or a router prefix left off) would guard a route that doesn't exist."""
    def paths(routes):
        for r in routes:
            if hasattr(r, "path"):
                yield r.path
            inner = getattr(r, "original_router", None)
            if inner is not None:
                yield from paths(inner.routes)

    declared = set(paths(main.app.routes))
    missing = sorted(p for p in llm_cost.registered() if p not in declared)
    assert not missing, f"registered but no such route: {missing}"


# Every module that really spends an LLM call → the registered route that drives it.
EXPECTED_LLM_CALL_SITES = {
    "ee/agentic_investigate.py": "/api/investigate-alert",
    # Alert summaries: bounded by severity floor + one summary per storm incident.
    "alerts/summarize.py": "/api/alerts/ingest",  # + the background poller (no route)
    "corrections.py": "/api/generate",
    "detection_rule.py": "/api/detection-rule/generate",
    "detection_rule_assist.py": "/api/monitor-assist/item-key",
    "explain.py": "/api/explain-log",
    "inspection/engine.py": "-",  # scheduled inspections + /api/inspection/run (not gated)
    "investigate.py": "/api/investigate-alert",
    "llm.py": "/api/generate",
    "llm_router.py": "-",  # the router itself
    "maintenance_assist.py": "/api/maintenance/draft",
    "platform_ops/interpret.py": "/api/platform/interpret",
    "ee/incident_report.py": "/api/report/incident",
    "suggest_angles.py": "/api/suggest-angles",
    "triage.py": "/api/triage/batch",
}


def test_every_llm_call_site_is_accounted_for():
    backend = Path(__file__).resolve().parent.parent
    found = set()
    for p in sorted(backend.rglob("*.py")):
        rel = p.relative_to(backend).as_posix()
        if rel.startswith("tests/"):
            continue
        if re.search(r"chat_completion(_stream)?[(]", p.read_text(encoding="utf-8")):
            found.add(rel)
    # The open source tree has no ee/, so those are not there to be found.
    expected = {m for m in EXPECTED_LLM_CALL_SITES
                if ee_loader.EE_INSTALLED or not m.startswith("ee/")}
    assert found == expected, f"new/removed LLM call sites: {sorted(found ^ expected)}"
    registered = set(llm_cost.registered())
    for mod, route in EXPECTED_LLM_CALL_SITES.items():
        if route != "-":
            assert route in registered, f"{mod} hangs off unregistered route {route}"


def test_streaming_variants_share_their_parent_bucket():
    for stream in [p for p in EXPECTED_REGISTERED if p.endswith("/stream")]:
        assert rate_limit._canonical_path(stream) == stream.removesuffix("/stream")
