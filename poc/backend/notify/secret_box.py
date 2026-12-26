# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Symmetric encryption for stored secrets (webhook URLs, bot signing secrets, SMTP password).

Fernet (AES-128-CBC + HMAC) with a key resolved once, in priority order:
  1. env ``RST_SECRET_KEY``      — a urlsafe-base64 32-byte Fernet key
  2. key file ``RST_SECRET_KEY_FILE`` (default ``<state>/.rst_secret_key``) — auto-created

The default lives in the state dir (the ``gateway_state`` volume in compose), so
an image upgrade keeps the key; a key in the image layer would be replaced on
every upgrade and turn every stored secret into undecryptable ciphertext.
Rotating the key invalidates existing ciphertext (operators must re-enter
secrets) — an acceptable, documented ceiling for a single-key scheme.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

logger = logging.getLogger("rst.notify.secret_box")

_DEFAULT_KEY_FILE = str(Path(__file__).resolve().parent.parent.parent / "state" / ".rst_secret_key")
_fernet: Fernet | None = None


def _load_or_create_key() -> bytes:
    env_key = (os.environ.get("RST_SECRET_KEY") or "").strip()
    if env_key:
        return env_key.encode()
    path = Path(os.environ.get("RST_SECRET_KEY_FILE", _DEFAULT_KEY_FILE))
    if path.exists():
        return path.read_bytes().strip()
    key = Fernet.generate_key()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(key)
        try:  # best-effort tighten perms (no-op on Windows)
            path.chmod(0o600)
        except OSError:
            pass
        logger.warning("secret_key_generated", extra={"path": str(path)})
    except OSError as e:
        logger.warning("secret_key_persist_failed", extra={"error": str(e)})
    return key


def _box() -> Fernet:
    global _fernet
    if _fernet is None:
        _fernet = Fernet(_load_or_create_key())
    return _fernet


def reset_cache() -> None:
    """Drop the cached Fernet (after RST_SECRET_KEY changes at runtime)."""
    global _fernet
    _fernet = None


def encrypt(plaintext: str) -> str:
    if not plaintext:
        return ""
    return _box().encrypt(plaintext.encode()).decode()


def decrypt(token: str) -> str:
    """Decrypt; return "" on empty/garbled input rather than raising, so a
    rotated key degrades to "secret missing" (delivery unsigned) not a crash."""
    if not token:
        return ""
    try:
        return _box().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError) as e:
        logger.warning("secret_decrypt_failed", extra={"error": str(e)})
        return ""


def is_stale(token: str) -> bool:
    """A ciphertext exists but this gateway's key can't open it — the state
    volume's .rst_secret_key was replaced while notify.db survived.
    Reported to the UI so the operator re-enters the value instead of
    discovering it from a failed delivery."""
    if not token:
        return False
    try:
        _box().decrypt(token.encode())
        return False
    except (InvalidToken, ValueError):
        return True
