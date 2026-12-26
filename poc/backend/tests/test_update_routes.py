# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Admin update routes: content pack import/rollback + release check state."""
from __future__ import annotations

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import content_store, release_store
from backend import update_routes
from backend.tests.test_content_store import _pack, _sign


@pytest.fixture
def env(tmp_path, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub = tmp_path / "pub.pem"
    pub.write_bytes(key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    monkeypatch.setenv("RST_CONTENT_PUBLIC_KEY_PATH", str(pub))
    monkeypatch.delenv("RST_CONTENT_PUBLIC_KEY", raising=False)
    monkeypatch.setenv("RST_CONTENT_DIR", str(tmp_path / "content"))
    monkeypatch.setenv("RST_RELEASE_DIR", str(tmp_path / "release"))
    monkeypatch.setattr(release_store, "_available_release", None)
    monkeypatch.setattr(release_store, "_release_checked_at", None)
    monkeypatch.setattr(release_store, "_offline_install", lambda: False)
    monkeypatch.setattr(update_routes.audit, "fire_and_forget", lambda coro: coro.close())
    content_store.reload()
    app = FastAPI()
    app.include_router(update_routes.router)
    yield key, TestClient(app)
    content_store.reload()


def test_content_import_rollback_and_prompt_override(env):
    key, c = env
    assert c.get("/api/admin/content/status").json()["active_version"] is None
    r = c.post("/api/admin/content/import", json={"token": _sign(key, _pack("2026-10-01.1", body="P1"))})
    assert r.status_code == 200 and r.json()["active_version"] == "2026-10-01.1"
    c.post("/api/admin/content/import", json={"token": _sign(key, _pack("2026-10-02.1", body="P2"))})
    assert content_store.get("prompt.nl2dsl.system", "D") == "P2"
    # older pack can't be imported (anti-rollback) but can be explicitly rolled back to
    assert c.post("/api/admin/content/import",
                  json={"token": _sign(key, _pack("2026-10-01.1"))}).status_code == 400
    assert c.post("/api/admin/content/rollback/2026-10-01.1").json()["active_version"] == "2026-10-01.1"
    assert content_store.get("prompt.nl2dsl.system", "D") == "P1"
    assert c.post("/api/admin/content/rollback/nope").status_code == 400
    assert c.post("/api/admin/content/import", json={}).status_code == 400


def test_release_check_states(env, monkeypatch):
    _, c = env
    st = c.get("/api/admin/release/status").json()
    assert st["checked"] is False and st["available"] is None

    def offline():
        raise OSError("no route to host")

    monkeypatch.setattr(release_store, "latest_offer", offline)
    monkeypatch.setattr(release_store, "latest_content_token", lambda: None)
    st = c.post("/api/admin/release/check").json()
    assert st["check_ok"] is False and st["checked"] is False
    assert c.post("/api/admin/release/download").status_code == 400  # nothing offered

    offer = {"version": "9.0.0", "manifest_url": "M://m", "artifacts": []}
    monkeypatch.setattr(release_store, "latest_offer", lambda: offer)
    st = c.post("/api/admin/release/check").json()
    assert st["check_ok"] is True and st["available"]["version"] == "9.0.0"


def test_offline_install_never_phones_out(env, monkeypatch):
    _, c = env
    monkeypatch.setattr(release_store, "_offline_install", lambda: True)
    monkeypatch.setattr(release_store, "latest_offer", lambda: pytest.fail("phoned out"))
    assert c.post("/api/admin/release/check").json()["check_ok"] is False


def test_release_routes_need_admin(env, monkeypatch):
    _, c = env
    monkeypatch.setenv("RST_ADMIN_TOKEN", "tok")
    monkeypatch.delenv("RST_GATEWAY_SHARED_SECRET", raising=False)
    monkeypatch.delenv("RST_SSO_ENABLED", raising=False)
    assert c.get("/api/admin/release/status").status_code == 403
    assert c.post("/api/admin/content/import", json={"token": "x"}).status_code == 403


def test_download_reports_verification_failure(env, monkeypatch):
    """A signature / sha failure is handed to the license module to report (§11),
    then the download fails cleanly; a policy refusal is not reported."""
    from backend import license_state as ls

    _, c = env
    offer = {"version": "9.0.0", "manifest_url": "M://m", "artifacts": []}
    monkeypatch.setattr(release_store, "check_for_update", _async(offer))
    reported = []
    monkeypatch.setattr(ls, "report_release_verify_failed", lambda reason, version=None: reported.append(reason))

    def forged(*a, **k):
        raise release_store.ManifestVerifyError("sha256 mismatch for upd")
    monkeypatch.setattr(release_store, "_download_and_stage", forged)
    r = c.post("/api/admin/release/download")
    assert r.status_code == 400 and "sha256 mismatch" in r.json()["detail"]
    assert len(reported) == 1 and "sha256 mismatch" in reported[0]

    def too_old(*a, **k):
        raise release_store.ReleaseError("updater too old")
    monkeypatch.setattr(release_store, "_download_and_stage", too_old)
    assert c.post("/api/admin/release/download").status_code == 400
    assert len(reported) == 1  # not an intrusion signal


def _async(value):
    async def f(*a, **k):
        return value
    return f


def test_forged_content_pack_is_reported(env, monkeypatch):
    import asyncio

    from backend import content_store, license_state as ls

    reported = []
    monkeypatch.setattr(release_store, "latest_content_token", lambda: "forged")

    def bad(_t):
        raise content_store.PackSignatureError("content pack signature/verify failed: x")
    monkeypatch.setattr(content_store, "verify_pack_token", bad)
    monkeypatch.setattr(ls, "report_release_verify_failed", reported.append)
    asyncio.run(release_store._check_content_pack())
    assert reported and reported[0].startswith("content pack:")
