# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Signature check for what the gateway downloads: release manifests and content
packs.

Wire format: ``base64(json) "." base64(RSA-PSS / SHA-256 over the first part)``.
License tokens use the same format but another key; ``ee/`` verifies those with its
own code.
"""
from __future__ import annotations

import base64
import json
import logging
from typing import Any, Iterable

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

logger = logging.getLogger("rst.signed_token")

# Public half of the release signing key; also in scripts/install.sh and
# deploy/rst-update.sh. Not the license key, which signed releases up to 2.2.3. In
# the official image this module is compiled, so an env var can't add a signer.
RELEASE_PUBLIC_KEY = b"""-----BEGIN PUBLIC KEY-----
MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEApZCUOTtDZemmKIcftnwn
fsmzI0TGfqCIONASymx0xxsT6vNWkxG6e8aJnyP0FUU08BHTdd7Kw+y+ZPpDdiOD
tT2Qc0QWjgeyak0sh0jWcXTvi/fdK53N7p5WR6aawrJZlXneGs4vmcbP1bsi25vX
I/KI05skRfyAxQ61Etx89lqtsDLd0BNQWvTuLSKMvnQDlZC4Mprn9HtSSgx8klXF
4sHqL05qsJAWBEDcM1vV3YhNIEMTcTFfgL6Mn1OMva04eeA3eK3wCef/ek30XJjl
7Jk0Jpakq1xPXZEqyqKP9Q+PDr6X4mlnKzbdeAJjSa5mv/xst+8NC61PJz8HRYqT
NyButVr6BhyMk1BuH6eCGijBrxd/oRAMWEXJt78Hz85yn4gJz/rsP+Yxx6p7vi0I
038nOr0sRcV3mn/jDNRqNxbSvf31RrF1WbIs0hZMTSdww+3L7ScE+fS17A3f0KUa
bmGm3HwJ/DZvIOdB16uHjWPADTQJYhF8XJwS4BmQepgpAgMBAAE=
-----END PUBLIC KEY-----
"""
# Plain-Python builds (tests, dev images, the open source build) may use another
# key; the compiled module never reads one.
KEY_OVERRIDE_ALLOWED = __file__.endswith(".py")


class SignedTokenError(Exception):
    """The token is malformed, or no trusted key signed it."""


def verify_token(token: str, public_pems: Iterable[bytes]) -> Any:
    """The decoded payload, once any one of the keys verifies the signature."""
    payload_b64, dot, sig_b64 = (token or "").strip().partition(".")
    if not dot or "." in sig_b64:
        raise SignedTokenError("token must be 'base64.base64'")
    try:
        message = payload_b64.encode("ascii")
        sig = base64.b64decode(sig_b64)
    except ValueError as e:
        raise SignedTokenError(f"token is not base64: {e}") from e
    for pem in public_pems:
        # One bad key in a rotation list must not block the others.
        try:
            key = serialization.load_pem_public_key(pem)
        except (ValueError, UnsupportedAlgorithm):
            key = None
        if not isinstance(key, rsa.RSAPublicKey):
            logger.warning("skipping unusable public key")
            continue
        try:
            # AUTO: signers differ in salt length (local files use the maximum,
            # KMS backends the hash length).
            key.verify(sig, message,
                       padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.AUTO),
                       hashes.SHA256())
        except InvalidSignature:
            continue
        try:
            return json.loads(base64.b64decode(payload_b64))
        except ValueError as e:
            raise SignedTokenError(f"payload is not valid JSON: {e}") from e
    raise SignedTokenError("RSA-PSS signature verification failed")
