# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""/api/maintenance — maintenance-window assistant (draft → confirm → apply).

The list is Zabbix's own maintenances, read-only.
"""

from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from . import audit, index_whitelist, llm_cost
from .permissions import require
from .api_errors import ApiError, llm_error, zabbix_error
from . import maintenance_assist as ma
from . import zabbix_client as zc
from .auth import current_user
from .route_guards import check_index

router = APIRouter(prefix="/api/maintenance", tags=["maintenance"])
llm_post = llm_cost.marker(router)



class DraftRequest(BaseModel):
    index: str
    question: str


class ApplyRequest(BaseModel):
    confirm_token: str


def _owner(request: Request) -> str | None:
    u = current_user(request)
    return str(u.get("username")) if isinstance(u, dict) and u.get("username") else None


@llm_post("/draft", dependencies=[require("ai.use")], rpm_env="RST_RATELIMIT_MAINTENANCE_DRAFT", rpm=30.0)
async def draft(req: DraftRequest, request: Request):
    """Preview only: nothing is written to Zabbix here."""
    q = (req.question or "").strip()
    if not q:
        raise HTTPException(status_code=400, detail="question is empty")
    check_index(req.index)
    start = time.perf_counter()
    try:
        result = await ma.draft(q[:2000], req.index, _owner(request))
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        raise llm_error(e, context="maintenance_draft") from e
    audit.fire_and_forget(audit.write_event(
        "maintenance_draft", index=req.index, user=current_user(request),
        duration_ms=int((time.perf_counter() - start) * 1000),
        extra={"hosts": len(result["preview"]["hosts"]), "groups": len(result["preview"]["groups"]),
               "confirmable": bool(result.get("confirm_token"))},
    ))
    return result


@router.post("/apply", dependencies=[require("maintenance.apply")])
async def apply(req: ApplyRequest, request: Request):
    """Create the maintenance previewed by /draft. Requires admin/analyst and
    the single-use confirm token; the params are the stored ones, not the client's."""
    d = ma.take_draft(req.confirm_token, _owner(request))
    if d is None:
        raise HTTPException(status_code=409, detail="确认令牌无效、已使用或已过期，请重新生成维护草稿。")
    user = current_user(request)
    try:
        res = await zc.create_maintenance(d["params"])
    except Exception as e:  # noqa: BLE001
        # Nothing was written: hand the token back so the user can retry the
        # same reviewed draft instead of regenerating it.
        ma.restore_draft(req.confirm_token, d)
        audit.fire_and_forget(audit.write_event(
            "maintenance_apply", index=d["index"], user=user, outcome="failure", error=str(e)[:300],
            extra={"name": d["params"]["name"]},
        ))
        raise HTTPException(status_code=400, detail=f"创建维护失败：{e}")
    audit.fire_and_forget(audit.write_event(
        "maintenance_apply", index=d["index"], user=user,
        extra={"maintenanceids": res["maintenanceids"], "name": d["params"]["name"],
               "hosts": d["preview"]["hosts"], "groups": d["preview"]["groups"],
               "start": d["preview"]["start"], "end": d["preview"]["end"],
               "data_collection": d["preview"]["data_collection"]},
    ))
    return {**res, "preview": d["preview"]}


@router.get("", dependencies=[require("view")])
async def list_active(request: Request, index: str | None = None):
    """Active and upcoming maintenances (optionally for one host group)."""
    group_ids = None
    if not index and index_whitelist.get().is_active():
        raise ApiError("group_required_by_whitelist")
    if index:
        check_index(index)
        group_ids = await zc.resolve_group_ids(index)
        if not group_ids:
            return {"total": 0, "maintenances": []}
    try:
        rows = await zc.list_maintenances(group_ids)
        wl = index_whitelist.get()
        if wl.is_active():
            # A maintenance in an allowed group can also cover other groups' hosts.
            ok = set(await index_whitelist.allowed_hostids(
                sorted({str(h["hostid"]) for m in rows for h in m.get("hosts") or []})))
            for m in rows:
                m["hosts"] = [h for h in m.get("hosts") or [] if str(h["hostid"]) in ok]
                for k in ("hostgroups", "groups"):
                    if k in m:
                        m[k] = [g for g in m[k] or [] if wl.is_allowed(g.get("name") or "")]
    except Exception as e:  # noqa: BLE001
        raise zabbix_error(e, context="maintenance_list") from e
    items = sorted((ma.summarize(m) for m in rows), key=lambda m: (m["status"] != "active", m["active_since"]))
    return {"total": len(items), "maintenances": items}


@router.delete("/{maintenanceid}", dependencies=[require("maintenance.apply")])
async def cancel(maintenanceid: str, request: Request):
    """Cancel (delete) a maintenance THIS product created. Others are refused:
    the assistant must never remove a window an operator set up in Zabbix."""
    if not maintenanceid.isdigit():
        raise ApiError("maintenance_not_found", 404, id=maintenanceid[:32])
    try:
        m = await zc.get_maintenance(maintenanceid)
    except Exception as e:  # noqa: BLE001
        raise zabbix_error(e, context="maintenance_get") from e
    if m is None:
        raise ApiError("maintenance_not_found", 404, id=maintenanceid)
    if not ma.is_managed(m):
        raise ApiError("maintenance_not_managed", 403, name=m.get("name") or maintenanceid)
    wl = index_whitelist.get()
    if wl.is_active():
        # Deleting it touches every target, so every target must be in scope.
        groups = m.get("hostgroups") or m.get("groups") or []
        hostids = sorted({str(h["hostid"]) for h in m.get("hosts") or []})
        if (any(not wl.is_allowed(g.get("name") or "") for g in groups)
                or set(hostids) - set(await index_whitelist.allowed_hostids(hostids))):
            raise ApiError("maintenance_out_of_scope", 403, name=m.get("name") or maintenanceid)
    user = current_user(request)
    extra = {"maintenanceid": maintenanceid, "name": m.get("name"),
             "hosts": [h.get("name") for h in m.get("hosts") or []],
             "groups": [g.get("name") for g in m.get("hostgroups") or m.get("groups") or []]}
    try:
        await zc.delete_maintenance(maintenanceid)
    except Exception as e:  # noqa: BLE001
        audit.fire_and_forget(audit.write_event(
            "maintenance_cancel", user=user, outcome="failure", error=str(e)[:300], extra=extra))
        raise zabbix_error(e, context="maintenance_delete") from e
    audit.fire_and_forget(audit.write_event("maintenance_cancel", user=user, extra=extra))
    return {"maintenanceids": [maintenanceid]}
