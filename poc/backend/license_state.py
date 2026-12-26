# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""What the core knows about the license: status, edition, entitlements.

Activation, heartbeat and verification are in ``ee/licensing.py``; the functions
here forward to it. The open source build has no ``ee/``: no license, no license
server, and every Enterprise feature answers False.
"""

import os
from typing import Any, Optional

from . import ee_loader

APP_VERSION = os.environ.get("APP_VERSION", "1.1.0")

# The statuses the core itself looks at; the rest are in ee/licensing.py.
STATUS_UNACTIVATED = "unactivated"
STATUS_VALID = "valid"
STATUS_EXPIRING = "expiring"
STATUS_GRACE = "grace"

# Enterprise-only features; any of them (or "*") makes a license Enterprise.
# Everything else is free. Keep in step with PaidFeature in frontend/src/lib/api.ts.
ENTERPRISE_FEATURES = (
    "agentic_investigation", "incident_report", "scheduled_reports",
    "sso_oidc", "audit_forwarding", "llm_failover", "offline_issuance",
)


def _licensing():
    return ee_loader.load_ee("licensing")


async def initial_load() -> None:
    """Called from FastAPI lifespan startup."""
    if (ee := _licensing()) is not None:
        await ee.initial_load()


def get_state() -> dict[str, Any]:
    ee = _licensing()
    return ee.get_state() if ee is not None else {"status": STATUS_UNACTIVATED, "features": []}


def premium_entitled(feature: str) -> bool:
    """May this install use an Enterprise feature?"""
    ee = _licensing()
    return ee is not None and ee.premium_entitled(feature)


def edition() -> str:
    """community / trial / enterprise — what the UI calls the install."""
    ee = _licensing()
    return ee.edition() if ee is not None else "community"


def is_offline_activation() -> bool:
    """True when this install was activated with an offline (air-gapped) token."""
    ee = _licensing()
    return ee is not None and ee.is_offline_activation()


async def perform_heartbeat() -> bool:
    """One license heartbeat; False when it failed or there is nothing to report."""
    ee = ee_loader.load_ee("license_heartbeat")
    return ee is not None and await ee.heartbeat_once()


def report_release_verify_failed(reason: str, version: Optional[str] = None) -> None:
    """Tell the license server about a forged release or content pack. Activated
    installs only; the open source build reports nothing to anyone."""
    if (ee := _licensing()) is not None:
        ee.report_release_verify_failed(reason, version)
