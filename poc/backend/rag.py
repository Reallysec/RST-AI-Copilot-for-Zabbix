# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""RAG knowledge base — local file-backed vector store.

The Elastic build kept KB chunks in an Elasticsearch `dense_vector` index. The
Zabbix gateway has no search/vector backend, so this is a self-contained store:
chunks (with their embedding vectors) live in a JSON file and similarity is a
plain cosine over the in-memory list. Fine for the Runbook/SOP-sized corpora
this feature targets; swap in a real vector DB later if it grows.

Embeddings still come from `embeddings.get_embedding_client()`. If no embedding
endpoint is configured (RST_EMBED_MODEL / RST_EMBED_BASE_URL), upload/search
raise RuntimeError → the API surfaces a clear 503, and `augment_prompt`
degrades to a no-op so the LLM workflows keep running without retrieval.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import os
import time
from pathlib import Path
from typing import Any

from .embeddings import get_embedding_client

logger = logging.getLogger("rst.rag")

_STORE_PATH = Path(
    os.environ.get(
        "RST_KB_STORE",
        str(Path(__file__).resolve().parent.parent / "state" / "kb_store.json"),
    )
)


# ─────────────────────────── chunking ───────────────────────────
def _chunk_text(text: str, target_chars: int = 1200, overlap: int = 150) -> list[str]:
    """Split text into chunks on paragraph boundaries."""
    text = (text or "").strip()
    if not text:
        return []
    paras = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks: list[str] = []
    buf = ""
    for p in paras:
        if len(buf) + len(p) + 2 <= target_chars:
            buf = f"{buf}\n\n{p}" if buf else p
        else:
            if buf:
                chunks.append(buf)
            if len(p) <= target_chars:
                buf = p
            else:
                for i in range(0, len(p), target_chars - overlap):
                    chunks.append(p[i : i + target_chars])
                buf = ""
    if buf:
        chunks.append(buf)
    return chunks


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


# ─────────────────────────── store ───────────────────────────
class KnowledgeBase:
    """File-backed vector KB. One JSON file holds every chunk + its vector."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._chunks: list[dict[str, Any]] | None = None

    def _load(self) -> list[dict[str, Any]]:
        if self._chunks is not None:
            return self._chunks
        try:
            if _STORE_PATH.exists():
                self._chunks = json.loads(_STORE_PATH.read_text("utf-8"))
            else:
                self._chunks = []
        except Exception as e:  # noqa: BLE001
            logger.warning("kb_store_load_failed", extra={"error": str(e)})
            self._chunks = []
        return self._chunks

    def _persist(self) -> None:
        try:
            _STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp = _STORE_PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._chunks or [], ensure_ascii=False), "utf-8")
            tmp.replace(_STORE_PATH)
        except Exception as e:  # noqa: BLE001
            logger.warning("kb_store_persist_failed", extra={"error": str(e)})

    async def ensure_index(self) -> None:
        # No external index to create — just make sure the store is loaded.
        self._load()

    async def index_dims(self) -> int | None:
        """Vector width the stored chunks were embedded with; None when empty."""
        for c in self._load():
            if c.get("dim") or c.get("vector"):
                return int(c.get("dim") or len(c["vector"]))
        return None

    async def add_document(
        self, *, title: str, content: str, metadata: dict[str, Any]
    ) -> dict[str, Any]:
        chunks = _chunk_text(content)
        if not chunks:
            raise ValueError("content produced no chunks")
        vectors = await get_embedding_client().embed_texts(chunks)
        if len(vectors) != len(chunks):
            raise RuntimeError(
                f"embedding count mismatch: {len(vectors)} vectors for {len(chunks)} chunks"
            )
        doc_id = hashlib.sha1(f"{title}:{time.time()}".encode("utf-8")).hexdigest()[:16]
        now = _now_iso()
        async with self._lock:
            store = self._load()
            for i, (chunk, vec) in enumerate(zip(chunks, vectors)):
                store.append({
                    "doc_id": doc_id,
                    "chunk_id": f"{doc_id}-{i}",
                    "title": title,
                    "content": chunk,
                    "vector": vec,
                    # Record the embedding dimension so a later model/dim change
                    # is detectable instead of silently scoring 0 forever.
                    "dim": len(vec),
                    "metadata": metadata or {},
                    "indexed_at": now,
                })
            self._persist()
        return {
            "doc_id": doc_id,
            "chunk_count": len(chunks),
            "total_chars": sum(len(c) for c in chunks),
        }

    async def list_documents(self) -> list[dict[str, Any]]:
        store = self._load()
        docs: dict[str, dict[str, Any]] = {}
        for c in store:
            d = docs.setdefault(c["doc_id"], {
                "doc_id": c["doc_id"],
                "title": c.get("title"),
                "chunk_count": 0,
                "first_indexed_at": c.get("indexed_at"),
                "metadata": c.get("metadata") or {},
            })
            d["chunk_count"] += 1
            if c.get("indexed_at") and (
                d["first_indexed_at"] is None or c["indexed_at"] < d["first_indexed_at"]
            ):
                d["first_indexed_at"] = c["indexed_at"]
        return sorted(
            docs.values(), key=lambda d: d.get("first_indexed_at") or "", reverse=True
        )

    async def retrieve(
        self, *, query: str, top_k: int = 5, filter_doc_ids: list[str] | None = None
    ) -> list[dict[str, Any]]:
        store = self._load()
        if not store:
            return []
        qvec = (await get_embedding_client().embed_texts([query]))[0]
        qdim = len(qvec)
        scored: list[tuple[float, dict[str, Any]]] = []
        mismatched = 0
        for c in store:
            if filter_doc_ids and c["doc_id"] not in filter_doc_ids:
                continue
            vec = c.get("vector") or []
            # A dimension change (different embed model) makes cosine meaningless
            # and would silently score 0 — skip + count so it's diagnosable.
            if vec and qdim and len(vec) != qdim:
                mismatched += 1
                continue
            scored.append((_cosine(qvec, vec), c))
        if mismatched:
            logger.warning(
                "kb_dim_mismatch",
                extra={
                    "query_dim": qdim,
                    "mismatched_chunks": mismatched,
                    "usable_chunks": len(scored),
                    "hint": "embedding model/dim changed — re-index the KB (delete + re-upload) to restore retrieval",
                },
            )
        scored.sort(key=lambda t: t[0], reverse=True)
        out = []
        for score, c in scored[:top_k]:
            out.append({
                "doc_id": c["doc_id"],
                "chunk_id": c["chunk_id"],
                "title": c.get("title"),
                "content": c.get("content"),
                "score": round(float(score), 4),
                "metadata": c.get("metadata") or {},
            })
        return out

    async def delete_document(self, doc_id: str) -> int:
        async with self._lock:
            store = self._load()
            before = len(store)
            self._chunks = [c for c in store if c.get("doc_id") != doc_id]
            removed = before - len(self._chunks)
            if removed:
                self._persist()
        return removed


_kb: KnowledgeBase | None = None


def get_kb() -> KnowledgeBase:
    global _kb
    if _kb is None:
        _kb = KnowledgeBase()
    return _kb


def reset() -> None:
    global _kb
    _kb = None


def _default_score_threshold() -> float:
    """RAG relevance floor. Cosine scale is embedding-model dependent, so this is
    operator-tunable via RST_RAG_SCORE_THRESHOLD — a normalized multilingual
    model may put relevant hits in the 0.4–0.7 band where the old hardcoded 0.75
    dropped everything (RAG silently became a no-op)."""
    raw = os.environ.get("RST_RAG_SCORE_THRESHOLD", "").strip()
    try:
        return float(raw) if raw else 0.75
    except ValueError:
        return 0.75


async def augment_prompt(
    user_prompt: str,
    top_k: int = 3,
    score_threshold: float | None = None,
    query: str | None = None,
) -> str:
    """Best-effort RAG augmentation. Prepends a 'Reference materials:' block of
    the top retrieved chunks. Any failure (no embeddings configured, empty KB)
    returns the prompt unchanged so the calling workflow never breaks.

    `query` lets a caller pass a focused retrieval query (salient incident terms)
    instead of the prompt prefix — which for triage/report is dominated by
    scaffolding text and retrieves poorly. `score_threshold` defaults to the
    env-tunable floor."""
    thr = score_threshold if score_threshold is not None else _default_score_threshold()
    try:
        kb = get_kb()
        await kb.ensure_index()
        q = (query or "").strip() or user_prompt.strip().split("\n\n")[0][:400]
        hits = await kb.retrieve(query=q, top_k=top_k)
    except Exception as e:  # noqa: BLE001
        logger.debug("augment_prompt skipped: %s", e)
        return user_prompt
    relevant = [h for h in hits if (h.get("score") or 0) >= thr]
    if not relevant:
        return user_prompt
    blocks = [f"[{h.get('title') or 'doc'}] {h.get('content', '')}" for h in relevant]
    refs = "\n\n".join(blocks)
    return f"Reference materials:\n{refs}\n\n---\n\n{user_prompt}"


def _now_iso() -> str:
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).isoformat()
