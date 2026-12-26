# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Admin-only reads: the UI hides these from non-admins, the backend must refuse them too.

The guard is now the route's `require(perm)` dependency, so this goes through
HTTP (test_permissions.py covers every route; these stay as named regressions).
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend import auth, main


@pytest.mark.parametrize("method,path", [
    ("GET", "/api/feedback/failed-cases"),
    ("DELETE", "/api/feedback/failed-cases/x"),
    ("GET", "/api/audit/events"),
])
def test_viewer_is_refused(monkeypatch, method, path):
    for k in ("RST_SSO_ENABLED", "RST_GATEWAY_SHARED_SECRET", "RST_ADMIN_TOKEN", "RST_LOGIN_ENABLED"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(auth, "effective_role", lambda _r: "viewer")
    r = TestClient(main.app).request(method, path)
    assert r.status_code == 403
