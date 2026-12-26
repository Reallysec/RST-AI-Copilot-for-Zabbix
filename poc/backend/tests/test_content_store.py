# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Tests for signed content packs (online prompt delivery).

Mints REAL RSA-PSS packs with an ephemeral keypair (no license server / ES
needed) and runs them through the actual content_store verify/apply/rollback —
the security-critical path: signature, tamper-reject, wrong-app, min-app gate,
anti-rollback, and the embedded-defaults floor.
"""
from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

_APP = Path(__file__).resolve().parent.parent.parent  # .../app
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from backend import content_store  # noqa: E402
from backend.signed_token import SignedTokenError  # noqa: E402


def _sign(priv, pack: dict) -> str:
    payload_json = json.dumps(pack, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    payload_b64 = base64.b64encode(payload_json.encode("utf-8")).decode("ascii")
    sig = priv.sign(
        payload_b64.encode("ascii"),
        padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.MAX_LENGTH),
        hashes.SHA256(),
    )
    return payload_b64 + "." + base64.b64encode(sig).decode("ascii")


def _pack(version="2026-07-01.1", body="OVERRIDE", app_id="rst_zabbix_ai_copilot", min_app="1.1.0"):
    return {
        "app_id": app_id,
        "pack_version": version,
        "min_app_version": min_app,
        "created_at": "2026-07-01T00:00:00Z",
        "assets": {"prompt.nl2dsl.system": {"kind": "prompt", "body": body}},
    }


@pytest.fixture
def priv(tmp_path, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub = tmp_path / "content_pub.pem"
    pub.write_bytes(
        key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    monkeypatch.setenv("RST_CONTENT_PUBLIC_KEY_PATH", str(pub))
    monkeypatch.delenv("RST_CONTENT_PUBLIC_KEY", raising=False)
    monkeypatch.setenv("RST_CONTENT_DIR", str(tmp_path / "content"))
    content_store.reload()
    return key


def test_defaults_floor_when_no_pack(priv):
    assert content_store.active_version() is None
    assert content_store.get("prompt.nl2dsl.system", "DEFAULT") == "DEFAULT"


def test_apply_signed_pack_overrides(priv):
    st = content_store.apply(_sign(priv, _pack(body="HELLO")), actor="t")
    assert st["active_version"] == "2026-07-01.1"
    assert content_store.get("prompt.nl2dsl.system", "DEFAULT") == "HELLO"
    assert content_store.get("prompt.unknown", "DEFAULT") == "DEFAULT"  # missing asset → default


def test_tampered_pack_rejected(priv):
    token = _sign(priv, _pack())
    tampered = token[:-4] + ("AAAA" if token[-4:] != "AAAA" else "BBBB")
    with pytest.raises(SignedTokenError):
        content_store.verify_pack_token(tampered)


def test_unsigned_garbage_rejected(priv):
    with pytest.raises(SignedTokenError):
        content_store.verify_pack_token("not-a-token")


def test_wrong_app_rejected(priv):
    with pytest.raises(SignedTokenError):
        content_store.verify_pack_token(_sign(priv, _pack(app_id="other_app")))


def test_min_app_version_gate(priv):
    with pytest.raises(SignedTokenError):
        content_store.verify_pack_token(_sign(priv, _pack(min_app="99.0.0")))


@pytest.mark.parametrize("version", ["../../etc/x", "a/b", "2026..07", ".hidden", "v 1", "x\\y"])
def test_unsafe_pack_version_rejected(priv, version):
    # pack_version becomes a file name — a signed-but-sloppy value must not escape packs/.
    with pytest.raises(SignedTokenError, match="unsafe pack_version"):
        content_store.verify_pack_token(_sign(priv, _pack(version=version)))


def test_anti_rollback(priv):
    content_store.apply(_sign(priv, _pack(version="2026-07-02.1")), actor="t")
    with pytest.raises(SignedTokenError):
        content_store.apply(_sign(priv, _pack(version="2026-07-01.1")), actor="t")


def test_rollback_to_archived(priv):
    content_store.apply(_sign(priv, _pack(version="2026-07-01.1", body="V1")), actor="t")
    content_store.apply(_sign(priv, _pack(version="2026-07-02.1", body="V2")), actor="t")
    assert content_store.get("prompt.nl2dsl.system", "D") == "V2"
    content_store.rollback("2026-07-01.1", actor="t")
    assert content_store.active_version() == "2026-07-01.1"
    assert content_store.get("prompt.nl2dsl.system", "D") == "V1"


def test_rollback_rejects_path_like_version():
    import pytest
    from backend import content_store
    from backend.signed_token import SignedTokenError
    with pytest.raises(SignedTokenError):
        content_store.rollback(r"..\..\x", actor=None)


@pytest.mark.parametrize("auto, expected_active", [("1", "2026-07-02.1"), ("0", "2026-07-01.1")])
def test_update_check_honours_auto_apply_opt_out(priv, monkeypatch, auto, expected_active):
    import asyncio

    from backend import release_store

    content_store.apply(_sign(priv, _pack(version="2026-07-01.1")), actor="t")
    newer = _sign(priv, _pack(version="2026-07-02.1"))
    monkeypatch.setattr(release_store, "latest_content_token", lambda: newer)
    monkeypatch.setenv("RST_CONTENT_AUTO_APPLY", auto)
    asyncio.run(release_store._check_content_pack())
    assert content_store.active_version() == expected_active
    # Staged or applied, the new pack is archived, so an admin can activate it.
    assert "2026-07-02.1" in content_store.list_versions()
    content_store.rollback("2026-07-02.1", actor="admin")
    assert content_store.active_version() == "2026-07-02.1"


# ── trust anchor ──

def test_official_image_ignores_foreign_keys(monkeypatch, tmp_path):
    """signed_token is compiled there: neither the env nor a PEM file adds a signer."""
    from backend import signed_token
    evil = tmp_path / "evil.pem"
    evil.write_bytes(b"evil-file")
    monkeypatch.setenv("RST_CONTENT_PUBLIC_KEY", "-----BEGIN PUBLIC KEY-----swapped")
    monkeypatch.setenv("RST_CONTENT_PUBLIC_KEY_PATH", str(evil))
    assert b"evil-file" in content_store._public_pems()  # plain Python: overrides honoured
    monkeypatch.setattr(signed_token, "KEY_OVERRIDE_ALLOWED", False)
    assert content_store._public_pems() == [signed_token.RELEASE_PUBLIC_KEY]


def test_the_license_key_cannot_sign_a_pack(monkeypatch, tmp_path):
    """Releases and content packs have their own key; whoever signs licenses cannot
    sign an update."""
    license_pem = (_APP / "keys" / "license_public.pem").read_bytes()
    monkeypatch.delenv("RST_CONTENT_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("RST_CONTENT_PUBLIC_KEY_PATH", raising=False)
    monkeypatch.setenv("RST_LICENSE_PUBLIC_KEY_PATH", str(_APP / "keys" / "license_public.pem"))
    body = lambda pem: b"".join(pem.replace(b"\r", b"").split(b"\n"))  # noqa: E731
    assert body(license_pem) not in [body(p) for p in content_store._public_pems()]


def test_update_mirror_only_moves_bytes(monkeypatch):
    """RST_UPDATE_URL changes where files come from; the manifest is still verified
    against the trusted keys, so a mirror cannot ship its own build."""
    from backend import release_store
    monkeypatch.setenv("RST_UPDATE_URL", "https://mirror.example/")
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    token = _sign(other, {"app_id": "rst_zabbix_ai_copilot", "release_version": "9.9.9", "artifacts": []})
    with pytest.raises(release_store.ManifestVerifyError):
        release_store.verify_manifest(token)


def test_key_rotation_skips_an_unusable_key(priv):
    """Any trusted key may have signed; a broken one in the list blocks nothing."""
    from backend.signed_token import verify_token
    pub = priv.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    token = _sign(priv, _pack())
    assert verify_token(token, [b"not a key", pub])["pack_version"] == "2026-07-01.1"
    for bad in ("", "a", "a.b.c", "é.AAAA", token.split(".")[0] + ".!"):
        with pytest.raises(SignedTokenError):
            verify_token(bad, [pub])
