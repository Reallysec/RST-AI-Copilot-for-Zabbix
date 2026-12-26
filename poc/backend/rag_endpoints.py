# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""RAG knowledge-base endpoints.

This module exports a FastAPI `APIRouter`, mounted in `main.py` via
`app.include_router(rag_router)`.

Routes:
  POST   /api/kb/upload          — chunk + embed + index a document
  GET    /api/kb/documents       — list indexed documents
  POST   /api/kb/search          — kNN retrieve top-k chunks for a query
  DELETE /api/kb/{doc_id}        — delete all chunks for a document

Auth: the shared-secret middleware covers these routes via the `/api/*` prefix.

A missing embedding-model config (`RST_EMBED_MODEL`, or no enabled LLM
provider) surfaces as HTTP 503 — it is an operator config gap, not a server
fault, so it must not land in the 5xx-crash bucket as a 500.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from . import llm_cost
from .permissions import require
from .rag import get_kb

logger = logging.getLogger("rst.rag.api")

router = APIRouter(tags=["rag"])
llm_post = llm_cost.marker(router)


# ─────────────────────────── Models ───────────────────────────


class KBUploadRequest(BaseModel):
    title: str
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class KBUploadResponse(BaseModel):
    doc_id: str
    chunk_count: int
    total_chars: int


class KBSearchRequest(BaseModel):
    query: str
    top_k: int = 5
    doc_ids: list[str] | None = None


class KBSearchHit(BaseModel):
    doc_id: str | None
    chunk_id: str | None
    title: str | None
    content: str | None
    score: float | None
    metadata: dict[str, Any] = Field(default_factory=dict)


class KBDocument(BaseModel):
    doc_id: str | None
    title: str | None
    chunk_count: int
    first_indexed_at: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class KBDeleteResponse(BaseModel):
    deleted: int


# ─────────────────────────── Routes ───────────────────────────


@router.post("/api/kb/upload", dependencies=[require("kb.manage")], response_model=KBUploadResponse)
async def kb_upload(req: KBUploadRequest, request: Request) -> KBUploadResponse:
    # KB text is injected into every prompt — configuration-level power.
    if not req.content or not req.content.strip():
        raise HTTPException(status_code=400, detail="content is empty")
    if not req.title or not req.title.strip():
        raise HTTPException(status_code=400, detail="title is empty")

    kb = get_kb()
    try:
        await kb.ensure_index()
        result = await kb.add_document(
            title=req.title.strip(),
            content=req.content,
            metadata=req.metadata or {},
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        # Missing embedding config (RST_EMBED_MODEL unset / no enabled LLM
        # provider) — an operator config gap, not a server fault. 503 keeps it
        # semantically distinct from a 500 crash and carries the clear message.
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:  # noqa: BLE001
        logger.exception("kb_upload_failed", extra={"title": req.title[:120]})
        raise HTTPException(status_code=500, detail=f"KB upload failed: {e}")

    logger.info(
        "kb_upload",
        extra={
            "doc_id": result["doc_id"],
            "chunk_count": result["chunk_count"],
            "total_chars": result["total_chars"],
        },
    )
    return KBUploadResponse(**result)


@router.get("/api/kb/documents", dependencies=[require("view")], response_model=list[KBDocument])
async def kb_documents() -> list[KBDocument]:
    kb = get_kb()
    try:
        await kb.ensure_index()
        rows = await kb.list_documents()
    except Exception as e:  # noqa: BLE001
        logger.exception("kb_list_failed")
        raise HTTPException(status_code=500, detail=f"KB list failed: {e}")
    return [KBDocument(**r) for r in rows]


@llm_post("/api/kb/search", dependencies=[require("view")], rpm_env="RST_RATELIMIT_KB_SEARCH", rpm=60.0,
          response_model=list[KBSearchHit])
async def kb_search(req: KBSearchRequest) -> list[KBSearchHit]:
    if not req.query or not req.query.strip():
        raise HTTPException(status_code=400, detail="query is empty")
    if req.top_k <= 0 or req.top_k > 50:
        raise HTTPException(status_code=400, detail="top_k must be in 1..50")

    kb = get_kb()
    try:
        await kb.ensure_index()
        hits = await kb.retrieve(
            query=req.query,
            top_k=req.top_k,
            filter_doc_ids=req.doc_ids,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        # Missing embedding config — operator config gap, not a server fault.
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:  # noqa: BLE001
        logger.exception("kb_search_failed", extra={"query_len": len(req.query)})
        raise HTTPException(status_code=500, detail=f"KB search failed: {e}")

    logger.info(
        "kb_search",
        extra={"query_len": len(req.query), "top_k": req.top_k, "hits": len(hits)},
    )
    return [KBSearchHit(**h) for h in hits]


@router.delete("/api/kb/{doc_id}", dependencies=[require("kb.manage")], response_model=KBDeleteResponse)
async def kb_delete(doc_id: str, request: Request) -> KBDeleteResponse:
    if not doc_id or not doc_id.strip():
        raise HTTPException(status_code=400, detail="doc_id is required")
    kb = get_kb()
    try:
        await kb.ensure_index()
        deleted = await kb.delete_document(doc_id.strip())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:  # noqa: BLE001
        logger.exception("kb_delete_failed", extra={"doc_id": doc_id})
        raise HTTPException(status_code=500, detail=f"KB delete failed: {e}")
    return KBDeleteResponse(deleted=deleted)
