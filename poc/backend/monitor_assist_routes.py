# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""/api/monitor-assist/* — monitoring-config assistant (see detection_rule_assist)."""

from __future__ import annotations

import json
import logging
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from . import audit
from .permissions import require
from . import llm_cost
from . import detection_rule_assist as assist
from . import zabbix_client as zc
from .api_errors import llm_error, zabbix_error
from .auth import current_user
from .route_guards import check_index

logger = logging.getLogger("rst.monitor_assist")
router = APIRouter(prefix="/api/monitor-assist", tags=["monitor-assist"])
llm_post = llm_cost.marker(router)
_RPM = {"rpm_env": "RST_RATELIMIT_MONITOR_ASSIST", "rpm": 30.0}

_SSE_HEADERS = {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive"}


class ItemKeyRequest(BaseModel):
    question: str
    vendor: str | None = None


class TemplateRequest(BaseModel):
    index: str
    host: str


class UnsupportedRequest(BaseModel):
    index: str
    host: str | None = None
    itemids: list[str] | None = None
    limit: int = 20


def _question(q: str) -> str:
    q = (q or "").strip()
    if not q:
        raise HTTPException(status_code=400, detail="question is empty")
    return q[:2000]


def _sse(payload: dict[str, Any]) -> bytes:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8")


def _stream(system: str, user: str, normalize) -> StreamingResponse:
    from .llm import stream_structured

    async def gen():
        yield _sse({"type": "meta"})
        async for ev in stream_structured(system, user):
            if ev["type"] == "done":
                try:
                    ev = {"type": "done", "result": normalize(ev["payload"])}
                except Exception as e:  # noqa: BLE001
                    ev = {"type": "error", "message": f"normalize failed: {e}"}
            yield _sse(ev)

    return StreamingResponse(gen(), media_type="text/event-stream", headers=_SSE_HEADERS)


def _audit(action: str, request: Request, start: float, index: str | None = None, **extra: Any) -> None:
    audit.fire_and_forget(audit.write_event(
        action, index=index, user=current_user(request),
        duration_ms=int((time.perf_counter() - start) * 1000), extra=extra,
    ))


async def _llm(coro):
    try:
        return await coro
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        raise llm_error(e, context="monitor_assist") from e


# ── NL → item key / OID ──
@llm_post("/item-key", dependencies=[require("ai.use")], **_RPM)
async def item_key(req: ItemKeyRequest, request: Request):
    start = time.perf_counter()
    result = await _llm(assist.suggest_item_key(_question(req.question), req.vendor))
    _audit("monitor_assist_item_key", request, start, suggestions=len(result["suggestions"]))
    return result


@llm_post("/item-key/stream", dependencies=[require("ai.use")])  # bucket shared with the non-stream route
async def item_key_stream(req: ItemKeyRequest, request: Request):
    return _stream(*assist.build_item_key_prompt(_question(req.question), req.vendor), assist.normalize_item_key)


# ── LLD rule draft ──
@llm_post("/lld-draft", dependencies=[require("ai.use")], **_RPM)
async def lld_draft(req: ItemKeyRequest, request: Request):
    start = time.perf_counter()
    result = await _llm(assist.draft_lld(_question(req.question), req.vendor))
    _audit("monitor_assist_lld_draft", request, start, refused=result["rule"] is None)
    return result


@llm_post("/lld-draft/stream", dependencies=[require("ai.use")])  # bucket shared with the non-stream route
async def lld_draft_stream(req: ItemKeyRequest, request: Request):
    return _stream(*assist.build_lld_prompt(_question(req.question), req.vendor), assist.normalize_lld)


# ── template recommendation ──
@llm_post("/template-recommend", dependencies=[require("ai.use")], **_RPM)
async def template_recommend(req: TemplateRequest, request: Request):
    check_index(req.index)
    start = time.perf_counter()
    try:
        h = await zc.resolve_host_in_group(req.index, req.host)
        profile = await zc.get_host_profile(h["hostid"])
        templates = await zc.list_templates()
    except zc.ScopeResolutionError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:  # noqa: BLE001
        raise zabbix_error(e, context="monitor_assist") from e
    if not templates:
        raise HTTPException(status_code=404, detail="Zabbix 中没有可用模板")
    result = await _llm(assist.recommend_templates(profile, templates))
    _audit("monitor_assist_template", request, start, index=req.index, host=h["name"],
           recommendations=len(result["recommendations"]))
    return result


# ── unsupported item diagnosis ──
@llm_post("/unsupported", dependencies=[require("ai.use")], **_RPM)
async def unsupported(req: UnsupportedRequest, request: Request):
    check_index(req.index)
    start = time.perf_counter()
    try:
        hostid = (await zc.resolve_host_in_group(req.index, req.host))["hostid"] if req.host else None
        items = await zc.get_unsupported_items(
            req.index, hostid=hostid, itemids=req.itemids, limit=min(max(req.limit, 1), 50),
        )
    except zc.ScopeResolutionError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:  # noqa: BLE001
        raise zabbix_error(e, context="monitor_assist") from e
    result = await assist.diagnose_unsupported(items)
    _audit("monitor_assist_unsupported", request, start, index=req.index,
           items=len(result["items"]), degraded=result.get("degraded"))
    return result
