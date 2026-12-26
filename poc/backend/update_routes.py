# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Admin API for online updates: signed content packs + signed gateway releases.

  /api/admin/content/*   prompt / template packs (content_store) — import, rollback
  /api/admin/release/*   gateway releases (release_store) — check, download + stage

All admin-only, verified fail-closed, audited. Staging a release does not
install it; installing is the host-side update script's job.
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Request

from . import audit, content_store, release_store
from . import license_state as ls
from .permissions import require
from .auth import current_user
from .api_errors import ApiError
from .signed_token import SignedTokenError

router = APIRouter(tags=["admin-update"])


def _actor(request: Request) -> tuple[dict | None, str]:
    user = current_user(request)
    return user, ((user or {}).get("username") if user else None) or "admin"


@router.get("/api/admin/content/status", dependencies=[require("config.manage")])
async def content_status(request: Request) -> dict[str, Any]:
    return content_store.status()


@router.post("/api/admin/content/import", dependencies=[require("config.manage")])
async def content_import(req: dict, request: Request) -> dict[str, Any]:
    token = str(req.get("token") or "").strip()
    if not token:
        raise ApiError("content_token_required")
    user, actor = _actor(request)
    try:
        st = content_store.apply(token, actor=actor, source="offline")
    except SignedTokenError as e:
        # Verification / version / compatibility rejection — a client problem.
        raise ApiError("content_pack_rejected", reason=e)
    except Exception as e:  # noqa: BLE001 — e.g. disk write; not the pack's fault
        raise ApiError("content_pack_apply_failed", 500, reason=e)
    audit.fire_and_forget(audit.write_event(
        "content_apply", user=user, extra={"version": st.get("active_version"), "source": "offline"}))
    return st


@router.post("/api/admin/content/rollback/{version}", dependencies=[require("config.manage")])
async def content_rollback(version: str, request: Request) -> dict[str, Any]:
    user, actor = _actor(request)
    try:
        st = content_store.rollback(version, actor=actor)
    except SignedTokenError as e:
        raise ApiError("rollback_failed", reason=e)
    except Exception as e:  # noqa: BLE001
        raise ApiError("rollback_server_error", 500, reason=e)
    audit.fire_and_forget(audit.write_event("content_rollback", user=user, extra={"version": version}))
    return st


@router.get("/api/admin/release/status", dependencies=[require("config.manage")])
async def release_status(request: Request) -> dict[str, Any]:
    st = release_store.status()
    st["available"] = release_store.get_available_release()
    # 「已是最新」只有在真的问过更新源之后才成立 —— 冷装机第一天别显示「已是最新」。
    st["checked"] = release_store.release_checked_at() is not None
    st["checked_at"] = release_store.release_checked_at()
    st["check_disabled"] = not release_store.update_check_enabled()
    return st


@router.post("/api/admin/release/check", dependencies=[require("config.manage")])
async def release_check(request: Request) -> dict[str, Any]:
    """Ask the update source now; never downloads."""
    if not release_store.update_check_enabled():
        raise ApiError("update_check_disabled", 409)
    before = release_store.release_checked_at()
    await release_store.check_for_update()
    st = await release_status(request)
    # False = the update source didn't answer this time; any offer shown is older.
    st["check_ok"] = release_store.release_checked_at() != before
    return st


@router.post("/api/admin/release/download", dependencies=[require("config.manage")])
async def release_download(request: Request) -> dict[str, Any]:
    if not release_store.update_check_enabled():
        raise ApiError("update_check_disabled", 409)
    release = await release_store.check_for_update()
    if not release:
        raise ApiError("no_release_to_download")
    user, _ = _actor(request)
    try:
        st = await asyncio.to_thread(
            lambda: release_store.download_and_stage(
                release, on_verify_failed=ls.report_release_verify_failed))
    except release_store.ReleaseError as e:
        # Manifest rejected / sha mismatch / disk / updater too old — nothing installed.
        raise ApiError("release_download_failed", reason=e)
    except Exception as e:  # noqa: BLE001
        raise ApiError("release_download_server_error", 500, reason=e)
    audit.fire_and_forget(audit.write_event(
        "release_staged", user=user, extra={"version": st.get("staged_version")}))
    return st
