# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""The one role → permission table (docs/rbac.md §3).

Routes declare what they need with `dependencies=[require("perm")]`; the SPA
gets the caller's list from `/api/me` and never re-derives it from the role.

Data scope (host-group whitelist) is orthogonal and handled elsewhere.
"""

from __future__ import annotations

import os

from fastapi import Depends, Request

from . import ee_loader

ROLES = ("viewer", "analyst", "admin", "auditor")

_VIEWER = frozenset({"view", "conversation.own", "ai.use"})
_ANALYST = _VIEWER | {
    "problem.ack", "notify.push", "trigger.create", "maintenance.apply",
    "script.execute", "job.run", "library.write",
}
_ADMIN = _ANALYST | {
    "kb.manage", "config.manage", "user.manage", "license.manage", "audit.view",
}

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "viewer": _VIEWER,
    "analyst": frozenset(_ANALYST),
    "admin": frozenset(_ADMIN),
    "auditor": frozenset({"audit.view"}),
}
ALL_PERMISSIONS = frozenset().union(*ROLE_PERMISSIONS.values())

# What role_overrides may take away (rbac.md ¹ ²). Never adds anything.
REMOVABLE: dict[str, frozenset[str]] = {
    "analyst": frozenset({"problem.ack", "trigger.create", "maintenance.apply", "script.execute"}),
    "viewer": frozenset({"ai.use"}),
}

OVERRIDES_ENV = "RST_ROLE_OVERRIDES"


def parse_overrides(raw: str, *, strict: bool = False) -> dict[str, set[str]]:
    """`"analyst:problem.ack,viewer:ai.use"` → {role: {removed perms}}.

    strict=True (saving) rejects anything not in REMOVABLE; at runtime an
    invalid entry is ignored — it can only ever remove, so ignoring is safe.
    """
    out: dict[str, set[str]] = {}
    for item in (raw or "").split(","):
        item = item.strip()
        if not item:
            continue
        role, _, perm = item.partition(":")
        role, perm = role.strip(), perm.strip()
        if perm not in REMOVABLE.get(role, ()):
            if strict:
                raise ValueError(f"role_overrides 只能收紧：{item!r} 不可配置")
            continue
        out.setdefault(role, set()).add(perm)
    return out


def enterprise_rbac_entitled() -> bool:
    """Separation of duties and the auditor role ride on `sso_oidc` (EDITIONS.md:
    no feature id of their own). Community doesn't get them."""
    from . import license_state

    return license_state.premium_entitled("sso_oidc")


def require_auditor_entitled(role: str | None) -> None:
    """Assigning the auditor role is Enterprise (gated with sso_oidc)."""
    if role == "auditor" and not enterprise_rbac_entitled():
        from .api_errors import ApiError

        raise ApiError("feature_needs_enterprise", 403, feature="sso_oidc")


def permissions_for_role(role: str | None) -> frozenset[str]:
    """None (no role opinion: SSO user in no mapped group, admin-token-only
    deployment without the token) gets viewer — least privilege that still
    lets the product be used read-only."""
    role = role if role in ROLE_PERMISSIONS else "viewer"
    perms = set(ROLE_PERMISSIONS[role])
    perms -= parse_overrides(os.environ.get(OVERRIDES_ENV, "")).get(role, set())
    # Separation of duties is Enterprise. Unentitled, admins keep audit.view: a switch
    # the license doesn't cover must not lock the only admin out of the audit log.
    ee = ee_loader.load_ee("separation_of_duties")
    if ee is not None and enterprise_rbac_entitled():
        perms = ee.restrict(role, perms)
    return frozenset(perms)


def role_of(request: Request) -> str | None:
    from .auth import effective_role

    return effective_role(request)


def permissions_of(request: Request) -> frozenset[str]:
    return permissions_for_role(role_of(request))


def can(request: Request, perm: str) -> bool:
    return perm in permissions_of(request)


def require(perm: str):
    """Route dependency: `@router.post(path, dependencies=[require("job.run")])`."""
    if perm not in ALL_PERMISSIONS:
        raise ValueError(f"unknown permission {perm!r}")

    async def _check(request: Request) -> None:
        role = role_of(request)
        from . import audit

        audit.set_request_role(role or "viewer")
        if perm in permissions_for_role(role):
            return
        from .api_errors import ApiError
        from .auth import admin_token_only

        if role is None and admin_token_only():
            # Admin-token deployment: the SPA prompts for the token on this code.
            raise ApiError("admin_session_or_token_required", 403)
        raise ApiError("permission_denied", 403, role=role or "viewer", permission=perm)

    _check.rst_permission = perm  # type: ignore[attr-defined]  # read by the route-matrix test
    return Depends(_check)
