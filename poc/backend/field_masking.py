# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Field masking — redact sensitive values before sending to LLM.

Three modes (driven by license features):
  cloud      Strong redaction. For Cloud LLM (OpenAI / Volcengine via internet).
             IPs → /24, emails → ***@domain, auth/cookies/secrets → REDACTED,
             JWT/long hex tokens → REDACTED, phones → REDACTED.
  private    Moderate redaction. For self-hosted LLM (Ollama / vLLM / on-prem).
             IPs → /16, partial email mask (preserve first/last char),
             secrets/auth still REDACTED, hex tokens still REDACTED.
  airgapped  No redaction. For fully air-gapped deployment with on-prem LLM.

Mode selection priority:
  1. RST_MASKING_MODE env override (if valid)
  2. license features: airgapped > private > cloud
  3. default: cloud (safest)
"""

import os
import re
from copy import deepcopy
from typing import Any


MODE_CLOUD = "cloud"
MODE_PRIVATE = "private"
MODE_AIRGAPPED = "airgapped"
_VALID_MODES = (MODE_CLOUD, MODE_PRIVATE, MODE_AIRGAPPED)

# Field-name patterns: match a dotted path's last segment(s) to a category.
#
# Boundary token `_B` accepts dot OR underscore so snake_case fields like
# `auth_token`, `user_password`, `customer_credit_card` are caught alongside
# the dotted counterparts (`user.email`, `client.ip`). Previously only `.` was
# accepted, which let snake_case secret/PII fields pass through unmasked.
_B = r"(?:^|[._])"
_FIELD_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(_B + r"(?:client|source|destination|host|server)\.?ip$", re.I), "ip"),
    (re.compile(_B + r"(?:src_?ip|dst_?ip|remote_?addr)$", re.I), "ip"),
    (re.compile(_B + r"ip(?:_address)?$", re.I), "ip"),
    (re.compile(_B + r"(?:user\.email|email|mail|from|to|cc|bcc|sender|recipient)$", re.I), "email"),
    (re.compile(_B + r"(?:user\.?name|username|user|login|account|owner)$", re.I), "user"),
    (re.compile(_B + r"authorization$", re.I), "auth"),
    (re.compile(_B + r"cookie$", re.I), "cookie"),
    (re.compile(
        _B + r"(?:password|passwd|pwd|secret|api_?key|token|access_?token|refresh_?token|"
        r"bearer_?token|id_?token|csrf_?token|session_?id|client_?secret|private_?key)$",
        re.I,
    ), "secret"),
    (re.compile(_B + r"(?:phone|mobile|tel|cellphone)$", re.I), "phone"),
    (re.compile(_B + r"(?:credit_?card|card_?number|ccn|iban|swift)$", re.I), "card"),
    (re.compile(
        _B + r"(?:id_?card|ssn|national_?id|passport|driver_?license|drivers_?license|"
        r"tax_?id|vat_?(?:number|id)|身份证|护照|驾照)$",
        re.I,
    ), "national_id"),
]

# Value-pattern based detection (for unstructured fields like message, request).
#
# `saas_key` covers common provider key prefixes that previously slipped through
# free-text fields: Stripe (sk_live/sk_test, pk_*), AWS access-key (AKIA*),
# GitHub tokens (ghp_/gho_/ghs_/ghu_/ghr_), GitLab PAT (glpat-), Google API
# (AIza...), Slack (xox?-...). 16+ chars body to avoid over-matching.
_VALUE_PATTERNS = {
    "ipv4": re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
    # Every repeat below is bounded: this runs on client-supplied text, and an open
    # `+` made one long string take quadratic time and stall the whole gateway.
    "email": re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,255}\.[A-Za-z]{2,63}\b"),
    "jwt": re.compile(r"\beyJ[A-Za-z0-9_-]{10,1024}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    "long_hex": re.compile(r"\b[a-fA-F0-9]{32,}\b"),
    "auth_header": re.compile(r"(?i)\b(?:bearer|basic)\s+[A-Za-z0-9+/=._-]{8,}"),
    "cn_phone": re.compile(r"\b1[3-9]\d{9}\b"),
    "saas_key": re.compile(
        r"\b(?:"
        r"sk[_-](?:live|test)[_-][A-Za-z0-9]{8,}"          # Stripe live/test secret keys
        r"|pk[_-](?:live|test)[_-][A-Za-z0-9]{8,}"         # Stripe publishable
        r"|sk-[A-Za-z0-9_-]{16,}"                          # OpenAI / Anthropic / Stripe rest-key
        r"|AKIA[0-9A-Z]{16}"                               # AWS access-key ID
        r"|ASIA[0-9A-Z]{16}"                               # AWS session token id
        r"|ghp_[A-Za-z0-9]{20,}"                           # GitHub PAT
        r"|gho_[A-Za-z0-9]{20,}"
        r"|ghs_[A-Za-z0-9]{20,}"
        r"|ghu_[A-Za-z0-9]{20,}"
        r"|ghr_[A-Za-z0-9]{20,}"
        r"|glpat-[A-Za-z0-9_-]{20,}"                       # GitLab PAT
        r"|AIza[0-9A-Za-z_-]{20,}"                         # Google API key
        r"|xox[abprs]-[A-Za-z0-9-]{10,}"                   # Slack token
        r")\b"
    ),
}

# Field categories hard-redacted regardless of value type — these can
# legitimately hold a NUMERIC value (ID-card / bank-card / phone stored as int),
# which would otherwise slip past the string-only masking path below.
_NUMERIC_REDACT_CATEGORIES = ("auth", "cookie", "secret", "card", "national_id", "phone")


def current_mode() -> str:
    """Resolve the current masking mode.

    Masking is a safety policy, not a paid feature: every tier, licensed or
    not, may pick any of the three modes. Charging a customer to be *more*
    careful with their own data does not sell, and `airgapped` is exactly what
    the regulated accounts we want are buying. (The sibling Elastic, QRadar and
    Splunk copilots retired the same gate; this line was the last one holding
    field_masking_* as a licence feature.)
    """
    # settings.apply_overlay() projects the persisted `masking_mode` setting
    # onto RST_MASKING_MODE, so this one lookup covers both the operator's
    # choice and an explicit env override.
    mode = os.environ.get("RST_MASKING_MODE", "").strip().lower()
    return mode if mode in _VALID_MODES else MODE_CLOUD


def available_modes() -> list[str]:
    """Modes the operator may switch among — all of them, on every tier."""
    return [MODE_CLOUD, MODE_PRIVATE, MODE_AIRGAPPED]


def mask_doc(doc: Any, mode: str | None = None) -> Any:
    """Return a deep-copied doc with sensitive values masked per mode."""
    if mode is None:
        mode = current_mode()
    if mode == MODE_AIRGAPPED:
        return doc
    if not isinstance(doc, dict):
        return doc
    out = deepcopy(doc)
    _walk(out, prefix="", mode=mode)
    return out


def _walk(node: Any, prefix: str, mode: str) -> None:
    if isinstance(node, dict):
        for key in list(node.keys()):
            path = f"{prefix}.{key}" if prefix else key
            v = node[key]
            if isinstance(v, dict):
                _walk(v, path, mode)
            elif isinstance(v, list):
                node[key] = [_mask_in_list(path, item, mode) for item in v]
            else:
                node[key] = _mask_value(path, v, mode)


def _mask_in_list(path: str, item: Any, mode: str) -> Any:
    if isinstance(item, dict):
        _walk(item, path, mode)
        return item
    return _mask_value(path, item, mode)


def _mask_value(path: str, value: Any, mode: str) -> Any:
    if value is None or isinstance(value, bool):
        return value
    if not isinstance(value, str):
        # int / float — a number can still be an ID-card / bank-card / phone /
        # secret value. The string-mask helpers below assume str input, so for
        # non-strings we apply only the hard-redact categories.
        for pattern, category in _FIELD_PATTERNS:
            if category in _NUMERIC_REDACT_CATEGORIES and pattern.search(path):
                return "[REDACTED]"
        return value

    # 1) Field-name driven (more deterministic than content sniffing)
    for pattern, category in _FIELD_PATTERNS:
        if pattern.search(path):
            return _mask_by_category(category, value, mode)

    # 2) Value-pattern driven (catches sensitive content in free-form fields)
    return _mask_by_content(value, mode)


def _mask_by_category(category: str, value: str, mode: str) -> str:
    if category == "ip":
        return _mask_ip(value, mode)
    if category == "email":
        return _mask_email(value, mode)
    if category == "user":
        return _mask_user(value, mode)
    if category in ("auth", "cookie", "secret", "card", "national_id"):
        return "[REDACTED]"
    if category == "phone":
        return _mask_phone(value, mode)
    return value


def _mask_by_content(value: str, mode: str) -> str:
    out = value
    # SaaS keys first — they have specific prefixes and would otherwise survive
    # under long_hex (e.g. AKIA0123456789ABCDEF is alpha+digits but not 32 hex).
    out = _VALUE_PATTERNS["saas_key"].sub("[KEY_REDACTED]", out)
    out = _VALUE_PATTERNS["jwt"].sub("[JWT_REDACTED]", out)
    out = _VALUE_PATTERNS["auth_header"].sub("[AUTH_REDACTED]", out)
    out = _VALUE_PATTERNS["long_hex"].sub("[HEX_REDACTED]", out)
    out = _VALUE_PATTERNS["email"].sub(lambda m: _mask_email(m.group(0), mode), out)
    if mode == MODE_CLOUD:
        out = _VALUE_PATTERNS["ipv4"].sub(lambda m: _mask_ip(m.group(0), mode), out)
        out = _VALUE_PATTERNS["cn_phone"].sub("[PHONE_REDACTED]", out)
    return out


def _mask_ip(ip: str, mode: str) -> str:
    parts = ip.split(".")
    if len(parts) != 4 or not all(p.isdigit() for p in parts):
        return ip
    if mode == MODE_CLOUD:
        return f"{parts[0]}.{parts[1]}.{parts[2]}.x"
    if mode == MODE_PRIVATE:
        return f"{parts[0]}.{parts[1]}.x.x"
    return ip


def _mask_email(email: str, mode: str) -> str:
    if "@" not in email:
        return email
    local, domain = email.rsplit("@", 1)
    if mode == MODE_CLOUD:
        return f"***@{domain}"
    if mode == MODE_PRIVATE:
        if not local:
            return f"*@{domain}"
        if len(local) <= 2:
            return f"{local[0]}*@{domain}"
        return f"{local[0]}***{local[-1]}@{domain}"
    return email


def _mask_user(value: str, mode: str) -> str:
    if not value:  # empty username field (e.g. a system action in Zabbix)
        return value
    if mode == MODE_CLOUD:
        if len(value) <= 2:
            return value[0] + "*"
        return value[0] + "***" + value[-1]
    if mode == MODE_PRIVATE:
        if len(value) <= 4:
            return value
        return value[:2] + "***" + value[-1]
    return value


def _mask_phone(value: str, mode: str) -> str:
    if mode == MODE_AIRGAPPED:
        return value
    if len(value) >= 7:
        return value[:3] + "****" + value[-4:]
    return "[PHONE_REDACTED]"
