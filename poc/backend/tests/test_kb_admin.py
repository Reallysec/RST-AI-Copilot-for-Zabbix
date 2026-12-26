# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import rag_endpoints


def test_kb_upload_and_delete_require_admin(monkeypatch):
    """KB text reaches every prompt: writing it is admin-only (ops-token mode)."""
    for var in ("RST_GATEWAY_SHARED_SECRET", "RST_LOGIN_ENABLED", "RST_ADMIN_PASSWORD_HASH",
                "RST_SSO_ENABLED"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("RST_ADMIN_TOKEN", "tok")
    app = FastAPI()
    app.include_router(rag_endpoints.router)
    c = TestClient(app)
    assert c.post("/api/kb/upload", json={"title": "t", "content": "x"}).status_code == 403
    assert c.delete("/api/kb/doc1").status_code == 403
