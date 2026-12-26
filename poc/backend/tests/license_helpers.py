# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""License state for tests that run with and without ``ee/``."""

from backend import ee_loader


def set_license(monkeypatch, status, payload=None):
    """Put the install in a license state. The open source tree has no license to
    set: it stays unactivated, which is what the core must cope with."""
    licensing = ee_loader.load_ee("licensing")
    if licensing is not None:
        monkeypatch.setitem(licensing._state, "status", status)
        monkeypatch.setitem(licensing._state, "payload", payload)


def enterprise(monkeypatch):
    set_license(monkeypatch, "valid", {"features": ["*"], "license_type": "enterprise"})
