# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Cross-cutting routes ported from the Elastic build.

  POST /api/suggest-angles      — vague question → a few concrete angles (SSE)
  POST /api/explain-result      — interpret a whole Zabbix API result set
  GET  /api/embedding/config    — embedding settings + KB status (key masked)
  POST /api/embedding/test      — probe unsaved embedding settings (never writes)
  POST /api/embedding/save      — dimension guard → write llm_providers.yml
  POST /api/llm/providers/test  — probe unsaved provider settings via GET /models (never writes)
  GET  /api/license/host-fingerprint — what an offline license binds to
  POST /api/license/deactivate  — drop this host's activation record

Kept out of main.py so parallel work on main.py doesn't collide; main.py only
includes `router`.
"""

from __future__ import annotations

import json
import logging
import time
from urllib.parse import urlparse

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import analysis_store, audit, embeddings, index_whitelist, llm_cost, llm_router
from .permissions import require
from . import license_state as ls
from . import suggest_angles
from .api_errors import ApiError, llm_error, llm_error_event
from .auth import current_user
from .explain import explain_result

logger = logging.getLogger("rst.crosscut")

router = APIRouter()
llm_post = llm_cost.marker(router)

_SHARED_OWNER = "__local__"


def _owner(request: Request) -> str:
    """Same owner bucket main.py uses for conversations / analysis records."""
    user = current_user(request)
    name = user.get("username") if isinstance(user, dict) else None
    return str(name) if name else _SHARED_OWNER


def _check_group(index: str) -> None:
    wl = index_whitelist.get()
    if not wl.is_allowed(index):
        raise ApiError("index_not_whitelisted", 403, index=index, patterns=wl.patterns())


def _sse(payload: dict) -> bytes:
    return ("data: " + json.dumps(payload, ensure_ascii=False) + "\n\n").encode("utf-8")


# ─────────────────────── /api/suggest-angles ───────────────────────


class SuggestAnglesRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)
    # Host groups the UI got from /api/indices (already whitelist-filtered).
    indices: list[str] = Field(default_factory=list, max_length=60)
    existing: list[str] = Field(default_factory=list, max_length=20)
    lang: str = Field(default="zh", max_length=5)


@llm_post("/api/suggest-angles", dependencies=[require("ai.use")], rpm_env="RST_RATELIMIT_SUGGEST_ANGLES", rpm=30.0)
async def suggest_angles_endpoint(req: SuggestAnglesRequest):
    """Frames: {type:"angle", text} × N, then {type:"done"}; a model failure is
    {type:"error", message} (the stream is already open, it can't become a 500)."""

    async def event_stream():
        yield b": connected\n\n"
        try:
            async for text in suggest_angles.suggest(
                req.question, req.indices, req.existing, req.lang,
            ):
                yield _sse({"type": "angle", "text": text})
            yield _sse({"type": "done"})
        except Exception as e:  # noqa: BLE001
            yield _sse(llm_error_event(e, context="suggest_angles"))

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


# ─────────────────────── /api/explain-result ───────────────────────


class ExplainResultRequest(BaseModel):
    index: str | None = Field(default=None, max_length=256)
    question: str = Field(default="", max_length=2000)
    dsl: dict  # the executed {"method", "params"} call
    # Result rows (`hits.hits[]._source`); the client sends a sample, capped here too.
    rows: list[dict] = Field(default_factory=list, max_length=200)
    total: int | None = None


@llm_post("/api/explain-result", dependencies=[require("ai.use")], rpm_env="RST_RATELIMIT_EXPLAIN_RESULT", rpm=30.0)
async def explain_result_endpoint(req: ExplainResultRequest, request: Request):
    """结论 / 可信度 / 下一步下钻 for a query's result set. Same output shape as
    /api/explain-log so the frontend reuses one dialog."""
    if not req.dsl:
        raise ApiError("dsl_empty")
    if not req.rows:
        raise ApiError("nothing_to_explain")
    if req.index:
        _check_group(req.index)
    user = current_user(request)
    start = time.perf_counter()
    try:
        result = await explain_result(
            question=req.question, call=req.dsl, rows=req.rows, total=req.total, index=req.index,
        )
    except Exception as e:  # noqa: BLE001
        raise llm_error(e, context="explain_result")
    license_status = ls.get_state()["status"]
    duration_ms = int((time.perf_counter() - start) * 1000)
    # Archive it like investigations: otherwise re-reading costs another call.
    audit.fire_and_forget(analysis_store.record(
        "result_explain", {**result, "question": req.question}, owner=_owner(request),
    ))
    audit.fire_and_forget(audit.write_event(
        "explain_result",
        index=req.index,
        user=user,
        license_status=license_status,
        duration_ms=duration_ms,
        extra={"severity": result.get("severity"), "confidence": result.get("confidence"),
               "rows": len(req.rows), "degraded": result.get("degraded")},
    ))
    return result


# ─────────────────────── /api/embedding/* ───────────────────────


class EmbeddingTestRequest(BaseModel):
    model: str
    base_url: str = ""
    api_key: str = ""
    dims: int = 0


class EmbeddingSaveRequest(EmbeddingTestRequest):
    enabled: bool = True


def _embedding_status(cfg: dict | None) -> str:
    if cfg is not None:
        if not cfg["enabled"]:
            return "disabled"
        if not cfg["model"] or cfg["dims"] <= 0:
            return "misconfigured"
        return "enabled"
    return "enabled" if embeddings.embedding_configured() else "disabled"


async def _kb_index_dims() -> int | None:
    from .rag import get_kb

    try:
        return await get_kb().index_dims()
    except Exception:  # noqa: BLE001
        return None


def _same_host(a: str, b: str) -> bool:
    """Blank typed URL means "keep the stored one" → same host."""
    if not a:
        return True
    return (urlparse(a).hostname or "").lower() == (urlparse(b).hostname or "").lower()


def _effective_form(body: EmbeddingTestRequest) -> tuple[str, str, str]:
    """(model, base_url, api_key); blank base_url / api_key inherit the stored config."""
    stored = embeddings.load_embedding_config() or {}
    model = (body.model or "").strip()
    typed_url = (body.base_url or "").strip()
    base_url = typed_url or stored.get("base_url", "")
    api_key = (body.api_key or "").strip()
    if not api_key and stored.get("api_key"):
        # A stored key only ever goes to the stored host: a new URL with a blank
        # key would hand the customer's key to whatever host was typed in.
        if not _same_host(typed_url, stored.get("base_url", "")):
            raise ApiError("secret_reentry_required")
        api_key = stored["api_key"]
    return model, base_url, api_key


@router.get("/api/embedding/config", dependencies=[require("config.manage")])
async def embedding_config():
    """Embedding settings + KB status. api_key is masked (last 4 only)."""
    cfg = embeddings.load_embedding_config()
    key = (cfg or {}).get("api_key") or ""
    return {
        "model": (cfg or {}).get("model", ""),
        "base_url": (cfg or {}).get("base_url", ""),
        "api_key_set": bool(key),
        "api_key_last4": key[-4:] if key else "",
        "dims": (cfg or {}).get("dims", 0),
        "enabled": (cfg or {}).get("enabled", False),
        "status": _embedding_status(cfg),
        "kb_index_dims": await _kb_index_dims(),
    }


@router.post("/api/embedding/test", dependencies=[require("config.manage")])
async def embedding_test(req: EmbeddingTestRequest, request: Request):
    """Probe the unsaved form values. Never writes. Returns {ok, dims|error}."""
    model, base_url, api_key = _effective_form(req)
    if not model:
        return {"ok": False, "error": ApiError("model_required").detail}
    try:
        dims = await embeddings.probe_embedding(model, base_url, api_key)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)[:300]}
    return {"ok": True, "dims": dims}


@router.post("/api/embedding/save", dependencies=[require("config.manage")])
async def embedding_save(req: EmbeddingSaveRequest, request: Request):
    """Probe for the real width → refuse a KB-width change → write → reset client."""
    if not req.enabled:
        # Turning embeddings off must work while the endpoint is down — that is
        # usually why someone turns it off. Nothing will call it, so no probe and
        # no KB-width guard; keep the last known width for when it is re-enabled.
        # Blank fields keep the stored values: a config saved with an empty model
        # is dropped on load and the env default (possibly enabled) takes over.
        stored = embeddings.load_embedding_config() or {}
        model = (req.model or "").strip() or str(stored.get("model") or "")
        if not model:
            raise ApiError("model_required")
        typed_url = (req.base_url or "").strip()
        base_url = typed_url or str(stored.get("base_url") or "")
        api_key = (req.api_key or "").strip()
        if not api_key and _same_host(typed_url, stored.get("base_url", "")):
            api_key = str(stored.get("api_key") or "")
        dims = int(req.dims or stored.get("dims") or 0)
        embeddings.save_embedding_config({
            "model": model, "base_url": base_url, "api_key": api_key,
            "dims": dims, "enabled": False,
        })
        embeddings.reset()
        audit.fire_and_forget(audit.write_event(
            "embedding_save", user=current_user(request),
            extra={"model": model, "dims": dims, "enabled": False},
        ))
        return {"ok": True, "dims": dims, "status": "disabled"}
    model, base_url, api_key = _effective_form(req)
    if not model:
        raise ApiError("model_required")
    try:
        real_dims = await embeddings.probe_embedding(model, base_url, api_key)
    except Exception as e:  # noqa: BLE001
        raise ApiError("connection_test_failed", reason=str(e)[:300])
    if req.dims and req.dims != real_dims:
        logger.warning("embedding_dims_autocorrected",
                       extra={"submitted": req.dims, "real": real_dims})
    index_dims = await _kb_index_dims()
    if index_dims is not None and index_dims != real_dims:
        raise ApiError("kb_dim_mismatch", 409, index_dims=index_dims, real_dims=real_dims)
    embeddings.save_embedding_config({
        "model": model,
        # The effective URL, i.e. the one just probed. Saving the raw blank form
        # value would drop the stored URL and pair the stored key with the chat
        # provider's host, which _effective_form exists to prevent.
        "base_url": base_url,
        "api_key": api_key,
        "dims": real_dims,
        "enabled": bool(req.enabled),
    })
    embeddings.reset()
    audit.fire_and_forget(audit.write_event(
        "embedding_save", user=current_user(request), extra={"model": model, "dims": real_dims},
    ))
    return {"ok": True, "dims": real_dims, "status": "enabled" if req.enabled else "disabled"}


# ─────────────────────── /api/llm/providers/test ───────────────────────


class LLMProviderTestRequest(BaseModel):
    id: str = ""
    base_url: str = ""
    api_key: str = ""  # 空 = 用同 id、同主机的已存 Key
    model: str = ""
    ca_bundle: str = ""
    tls_verify: bool = True
    timeout_s: float = 20.0


@router.post("/api/llm/providers/test", dependencies=[require("config.manage")])
async def llm_provider_test(req: LLMProviderTestRequest):
    """AI 配置页「测试连接」：GET {base_url}/models，返回这个 Key 能用的模型列表。从不写盘。"""
    return await llm_router.probe_provider(req.model_dump())
