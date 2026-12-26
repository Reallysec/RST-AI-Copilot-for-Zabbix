# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Runtime settings overlay.

Acts as a thin layer on top of `os.environ`. The flow is:

  1. .env loaded by dotenv (handled in main.py)
  2. settings.apply_overlay() reads `settings.yml` (if present) and copies
     each key into os.environ — overriding anything dotenv set
  3. Existing modules keep reading from os.environ as before

When the user edits a setting via /api/settings, we:
  - patch os.environ in-place
  - write settings.yml so the change survives gateway restart
  - reset the affected module singletons (index_whitelist, audit sinks,
     llm_router, field_masking)

We deliberately do NOT touch llm_providers.yml or .env — those have their
own ownership story. Settings here is for the small set of operational
config the customer admin should be able to flip from the web UI.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from urllib.parse import urlparse
from typing import Any

import yaml

logger = logging.getLogger("rst.settings")

DEFAULT_PATH = Path(__file__).parent.parent / "settings.yml"

# Maps the JSON-friendly key the UI sends to the env var existing modules read.
# Keys are flat with `.` separators on the JSON side, env vars are SCREAMING.
ENV_MAPPING: dict[str, str] = {
    "engine": "RST_ENGINE",
    "index_whitelist": "RST_INDEX_WHITELIST",
    "masking_mode": "RST_MASKING_MODE",
    "audit.enabled": "RST_AUDIT_ENABLED",
    "audit.index": "RST_AUDIT_INDEX",
    "audit.syslog_url": "RST_AUDIT_SYSLOG_URL",
    "audit.webhook_url": "RST_AUDIT_WEBHOOK_URL",
    "audit.webhook_headers": "RST_AUDIT_WEBHOOK_HEADERS",
    "audit.tls_verify": "RST_AUDIT_TLS_VERIFY",
    # RBAC (docs/rbac.md): "analyst:problem.ack,viewer:ai.use" — removals only.
    "rbac.role_overrides": "RST_ROLE_OVERRIDES",
    "rbac.separation_of_duties": "RST_SEPARATION_OF_DUTIES",
}

# Keys an operator can pin in the process environment (compose / systemd / op
# run). Pinned, the env wins over settings.yml and the UI cannot change it —
# a separation-of-duties policy set by the deployment must not be switchable
# off by the admin it constrains. Captured at import, i.e. before
# apply_overlay() copies settings.yml into os.environ.
ENV_LOCKABLE = ("rbac.separation_of_duties",)
_ENV_LOCKED: dict[str, str] = {
    k: os.environ[ENV_MAPPING[k]] for k in ENV_LOCKABLE if os.environ.get(ENV_MAPPING[k], "").strip()
}


def env_locked() -> dict[str, str]:
    """UI key → env var name, for the keys pinned by the process environment."""
    return {k: ENV_MAPPING[k] for k in _ENV_LOCKED}


# Keys whose values should be masked when serving GET /api/settings.
SENSITIVE_KEYS = {"audit.webhook_headers"}


def _yaml_path() -> Path:
    raw = os.environ.get("RST_SETTINGS_FILE", "").strip()
    return Path(raw) if raw else DEFAULT_PATH


def _flatten(d: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in d.items():
        path = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            out.update(_flatten(v, path))
        else:
            out[path] = v
    return out


def _unflatten(d: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in d.items():
        cur = out
        parts = k.split(".")
        for p in parts[:-1]:
            if p not in cur or not isinstance(cur[p], dict):
                cur[p] = {}
            cur = cur[p]
        cur[parts[-1]] = v
    return out


def _load_yaml() -> dict[str, Any]:
    p = _yaml_path()
    if not p.exists():
        return {}
    try:
        return yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except Exception as e:  # noqa: BLE001
        logger.warning(f"failed to read {p}: {e}")
        return {}


def apply_overlay() -> None:
    """Load settings.yml and copy into os.environ. Call once at startup."""
    raw = _flatten(_load_yaml())
    applied = 0
    for key, value in raw.items():
        env_var = ENV_MAPPING.get(key)
        if not env_var or key in _ENV_LOCKED:
            continue
        if value is None or (isinstance(value, str) and not value.strip()):
            os.environ.pop(env_var, None)
        else:
            os.environ[env_var] = _serialize(value)
        applied += 1
    if applied:
        logger.info(f"settings overlay applied — {applied} keys from {_yaml_path()}")
    # The Zabbix connection lives under `zabbix:` with encrypted secrets.
    try:
        from . import zabbix_settings
        zabbix_settings.apply_overlay()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"zabbix connection overlay failed: {e}")


def _serialize(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def snapshot(mask_sensitive: bool = True) -> dict[str, Any]:
    """Current effective values keyed by the UI's flat keys."""
    out: dict[str, Any] = {}
    for key, env_var in ENV_MAPPING.items():
        v = os.environ.get(env_var, "")
        if mask_sensitive and key in SENSITIVE_KEYS and v:
            # Show "set, N chars" so user knows it exists without leaking content.
            out[key] = f"<set · {len(v)} chars>"
        else:
            out[key] = v
    return out


def save(updates: dict[str, Any]) -> dict[str, Any]:
    """Apply updates to env + persist to settings.yml + reload modules.

    `updates` may use either flat keys (`audit.enabled`) or nested
    (`{audit: {enabled: true}}`); both work.

    Sensitive sentinel values like `<set · N chars>` are ignored — that
    means "leave this key untouched", same UX as the LLM provider editor.
    """
    flat = _flatten(updates) if any(isinstance(v, dict) for v in updates.values()) else updates

    # Validate keys
    unknown = [k for k in flat if k not in ENV_MAPPING]
    if unknown:
        raise ValueError(f"unknown settings keys: {unknown}")

    # Drop sentinels — UI sends the masked placeholder back when user
    # didn't touch the field.
    cleaned: dict[str, Any] = {}
    for k, v in flat.items():
        if isinstance(v, str) and v.startswith("<set ·") and v.endswith("chars>"):
            continue
        cleaned[k] = v

    # URL validation for audit sinks — empty/blank is fine (means "disabled"),
    # but a misformed URL silently broke every audit emit at runtime and
    # spammed the gateway log on each API call.
    for key in [k for k in cleaned if k in _ENV_LOCKED]:
        if _serialize(cleaned[key]) == _serialize(_ENV_LOCKED[key]) or (
            str(cleaned[key]).strip().lower() in ("1", "true", "yes")
            and _ENV_LOCKED[key].strip().lower() in ("1", "true", "yes")
        ):
            del cleaned[key]  # unchanged — the UI sends the whole form back
            continue
        from .api_errors import ApiError

        raise ApiError("setting_locked_by_env", 409, key=key, env=ENV_MAPPING[key])

    _validate_sink_urls(cleaned)
    # The stored webhook headers carry a credential for the stored host only.
    new_url, old_url = str(cleaned.get("audit.webhook_url") or ""), os.environ.get(ENV_MAPPING["audit.webhook_url"], "")
    if (new_url.strip() and "audit.webhook_headers" not in cleaned
            and os.environ.get(ENV_MAPPING["audit.webhook_headers"], "").strip()
            and urlparse(new_url).hostname != urlparse(old_url).hostname):
        from .api_errors import ApiError

        raise ApiError("secret_reentry_required")
    if isinstance(cleaned.get("rbac.role_overrides"), str):
        from .permissions import parse_overrides

        parse_overrides(cleaned["rbac.role_overrides"], strict=True)

    # Apply to os.environ (and remove keys that come back empty)
    for key, value in cleaned.items():
        env_var = ENV_MAPPING[key]
        if value is None or (isinstance(value, str) and not value.strip()):
            os.environ.pop(env_var, None)
        else:
            os.environ[env_var] = _serialize(value)

    # Persist to yaml — merge with existing file so we don't drop other keys
    p = _yaml_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    on_disk = _flatten(_load_yaml())
    for key, value in cleaned.items():
        if value is None or (isinstance(value, str) and not value.strip()):
            on_disk.pop(key, None)
        else:
            on_disk[key] = value
    p.write_text(
        yaml.safe_dump(_unflatten(on_disk), sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    logger.info(f"settings saved — {len(cleaned)} key(s) → {p}")

    _reset_dependents()
    return snapshot()


_SYSLOG_SCHEMES = ("udp", "tcp", "tls")
_WEBHOOK_SCHEMES = ("http", "https")


def _validate_sink_urls(cleaned: dict[str, Any]) -> None:
    """Reject malformed audit sink URLs at save time.

    Blank/missing/None is fine — that means "disable this sink".
    """

    syslog = cleaned.get("audit.syslog_url")
    if isinstance(syslog, str) and syslog.strip():
        u = urlparse(syslog.strip())
        if u.scheme not in _SYSLOG_SCHEMES or not u.hostname:
            raise ValueError(
                f"audit.syslog_url 不合法：{syslog!r}。"
                f"支持的 scheme: {', '.join(_SYSLOG_SCHEMES)}://host:port"
            )

    webhook = cleaned.get("audit.webhook_url")
    if isinstance(webhook, str) and webhook.strip():
        u = urlparse(webhook.strip())
        if u.scheme not in _WEBHOOK_SCHEMES or not u.hostname:
            raise ValueError(
                f"audit.webhook_url 不合法：{webhook!r}。"
                f"必须是 http:// 或 https:// 开头的完整 URL"
            )


def _reset_dependents() -> None:
    """Force singletons to re-read from os.environ on next access."""
    try:
        from . import index_whitelist
        index_whitelist._singleton = None  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import audit
        audit.reset_sinks()
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import field_masking
        if hasattr(field_masking, "reset"):
            field_masking.reset()
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import backend_adapter
        backend_adapter.reset()
    except Exception:  # noqa: BLE001
        pass
