# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Embedding client for RAG.

By default reuses the FIRST enabled provider's `base_url` + `api_key` from
`llm_router.get_router()` — fine when the chat endpoint also serves
`/v1/embeddings` (OpenAI, DashScope, …). When the embedding model lives on a
DIFFERENT endpoint than chat (e.g. Volcengine Ark's `coding/v3` serves chat
only, no embeddings), set RST_EMBED_BASE_URL to point embeddings elsewhere.

Env vars:
  RST_EMBED_MODEL     — embedding model id (provider-specific). REQUIRED.
                        e.g. "text-embedding-3-small" / "doubao-embedding" /
                        "nomic-embed-text".
  RST_EMBED_BASE_URL  — optional: embedding endpoint URL, when different from
                        the chat provider's base_url.
  RST_EMBED_API_KEY   — optional: api key for RST_EMBED_BASE_URL (defaults to a
                        placeholder — local servers like Ollama need none).
  RST_EMBED_DIM       — embedding vector dimension. Default 1536. Used by
                        `rag.py` for the ES `dense_vector` mapping; must match
                        what the model returns (e.g. nomic-embed-text → 768).

Singleton model: `get_embedding_client()` caches a single `EmbeddingClient`.
`reset()` clears the cache (used by tests / config-reload paths).
"""

from __future__ import annotations

import logging
import os
from typing import Any

import yaml
from openai import AsyncOpenAI

from .llm_router import config_path, get_router
from .output_lang import t

logger = logging.getLogger("rst.embeddings")

DEFAULT_EMBED_DIM = 1536
EMBED_PROBE_TEXT = "connectivity probe"


def load_embedding_config() -> dict | None:
    """Read the `embedding:` section of llm_providers.yml (written by the AI
    settings page). None when the file / section / model is missing — the env
    vars above then apply, exactly as before this section existed."""
    cfg = config_path()
    if not cfg.exists():
        return None
    try:
        raw = yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}
    except Exception as e:  # noqa: BLE001
        logger.warning("embedding_config_read_failed", extra={"error": str(e)[:200]})
        return None
    emb = raw.get("embedding") if isinstance(raw, dict) else None
    if not isinstance(emb, dict):
        return None
    model = (emb.get("model") or "").strip()
    if not model:
        return None
    try:
        dims = int(emb.get("dims") or 0)
    except (TypeError, ValueError):
        dims = 0
    return {
        "model": model,
        "base_url": (emb.get("base_url") or "").strip(),
        "api_key": (emb.get("api_key") or "").strip(),
        "dims": dims,
        "enabled": bool(emb.get("enabled", True)),
    }


def save_embedding_config(cfg_dict: dict) -> None:
    """Write the `embedding:` section, keeping `providers:` / `routing:` intact."""
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    raw: dict = {}
    if path.exists():
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except Exception as e:  # noqa: BLE001
            logger.warning("embedding_config_merge_read_failed", extra={"error": str(e)[:200]})
            raw = {}
        if not isinstance(raw, dict):
            raw = {}
    raw["embedding"] = {
        "model": (cfg_dict.get("model") or "").strip(),
        "base_url": (cfg_dict.get("base_url") or "").strip(),
        "api_key": (cfg_dict.get("api_key") or "").strip(),
        "dims": int(cfg_dict.get("dims") or 0),
        "enabled": bool(cfg_dict.get("enabled", True)),
    }
    path.write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    try:
        os.chmod(path, 0o600)  # holds API keys
    except OSError:
        pass
    logger.info("embedding_config_saved", extra={"path": str(path), "model": raw["embedding"]["model"]})


def embedding_configured() -> bool:
    """True when the KB should count as ON: an enabled yml config, or the env."""
    cfg = load_embedding_config()
    if cfg is not None and cfg["enabled"]:
        return True
    return bool(os.environ.get("RST_EMBED_MODEL", "").strip())


def resolve_endpoint(base_url: str, api_key: str) -> tuple[str, str]:
    """Blank base_url / api_key → borrow them from the first enabled chat provider."""
    base = (base_url or "").strip()
    key = (api_key or "").strip()
    if base and key:
        return base, key
    first = next((p for p in get_router().providers if p.enabled), None)
    if not base:
        if first is None:
            raise RuntimeError(t(
                "embedding base_url 为空且没有可复用的 enabled chat provider。"
                "请填写 Base URL 或先配置聊天模型。",
                "The embedding base_url is empty and there is no enabled chat provider to "
                "reuse. Fill in the Base URL or configure a chat model first.",
            ))
        base = first.base_url
    if not key:
        key = first.api_key if first is not None else "not-needed"
    return base, key


async def probe_embedding(model: str, base_url: str, api_key: str) -> int:
    """Embed a probe string with a throwaway client and return the vector length.
    Never cached, never persisted. Raises on endpoint / auth / model errors."""
    model = (model or "").strip()
    if not model:
        raise RuntimeError(t("model 必填", "model is required"))
    base, key = resolve_endpoint(base_url, api_key)
    client = AsyncOpenAI(api_key=key, base_url=base, timeout=30.0)
    try:
        resp: Any = await client.embeddings.create(model=model, input=[EMBED_PROBE_TEXT])
    finally:
        await client.close()
    return len(list(resp.data[0].embedding))


def _embed_model() -> str:
    cfg = load_embedding_config()
    if cfg is not None and cfg["enabled"]:
        return cfg["model"]
    raw = os.environ.get("RST_EMBED_MODEL", "").strip()
    if not raw:
        raise RuntimeError(
            "RST_EMBED_MODEL is not set. Embedding model id is provider-specific "
            "(e.g. 'text-embedding-3-small', 'doubao-embedding', 'text-embedding-v2'); "
            "set it in the gateway env / .env file."
        )
    return raw


def embed_dim() -> int:
    cfg = load_embedding_config()
    if cfg is not None and cfg["enabled"] and cfg["dims"] > 0:
        return cfg["dims"]
    raw = os.environ.get("RST_EMBED_DIM", "").strip()
    if not raw:
        return DEFAULT_EMBED_DIM
    try:
        v = int(raw)
        if v <= 0:
            raise ValueError
        return v
    except ValueError:
        logger.warning(
            "invalid_embed_dim",
            extra={"value": raw, "fallback": DEFAULT_EMBED_DIM},
        )
        return DEFAULT_EMBED_DIM


def _embed_endpoint() -> tuple[str, str] | None:
    """Explicit embedding endpoint override. Returns (base_url, api_key) when
    RST_EMBED_BASE_URL is set, else None → reuse the chat provider's endpoint."""
    base = os.environ.get("RST_EMBED_BASE_URL", "").strip()
    if not base:
        return None
    api_key = os.environ.get("RST_EMBED_API_KEY", "").strip() or "not-needed"
    return base, api_key


class EmbeddingClient:
    """Async embedding client backed by an OpenAI-compatible /v1/embeddings endpoint.

    Picks the first ENABLED provider from the LLM router and reuses its
    base_url + api_key. The actual OpenAI SDK client is cached so we don't pay
    connection-setup cost on every call.
    """

    def __init__(self) -> None:
        self._client: AsyncOpenAI | None = None
        self._provider_id: str | None = None

    def _get_client(self) -> AsyncOpenAI:
        if self._client is not None:
            return self._client
        cfg = load_embedding_config()
        if cfg is not None and cfg["enabled"]:
            base_url, api_key = resolve_endpoint(cfg["base_url"], cfg["api_key"])
            self._client = AsyncOpenAI(api_key=api_key, base_url=base_url, timeout=60.0)
            self._provider_id = "yml:embedding"
            logger.info(
                "embedding_client_initialized",
                extra={"provider": "yml-config", "base_url": base_url},
            )
            return self._client
        override = _embed_endpoint()
        if override is not None:
            base_url, api_key = override
            self._client = AsyncOpenAI(api_key=api_key, base_url=base_url, timeout=60.0)
            self._provider_id = "env:RST_EMBED_BASE_URL"
            logger.info(
                "embedding_client_initialized",
                extra={"provider": "env-override", "base_url": base_url},
            )
            return self._client
        router = get_router()
        first = next((p for p in router.providers if p.enabled), None)
        if first is None:
            raise RuntimeError(
                "No enabled LLM provider configured — embedding client cannot derive "
                "base_url / api_key. Set RST_EMBED_BASE_URL, or configure "
                "llm_providers.yml / LLM_API_KEY."
            )
        self._client = AsyncOpenAI(
            api_key=first.api_key,
            base_url=first.base_url,
            timeout=first.timeout_s,
        )
        self._provider_id = first.id
        logger.info(
            "embedding_client_initialized",
            extra={"provider": first.id, "base_url": first.base_url},
        )
        return self._client

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed a list of texts; returns a list of vectors in the same order."""
        if not texts:
            return []
        # Guard against empty / whitespace-only chunks — many providers 400 on those.
        cleaned = [t if (t and t.strip()) else " " for t in texts]
        client = self._get_client()
        model = _embed_model()
        resp: Any = await client.embeddings.create(model=model, input=cleaned)
        # OpenAI SDK returns objects in deterministic order; sort defensively in case.
        data = sorted(resp.data, key=lambda d: getattr(d, "index", 0))
        return [list(d.embedding) for d in data]


_client: EmbeddingClient | None = None


def get_embedding_client() -> EmbeddingClient:
    global _client
    if _client is None:
        _client = EmbeddingClient()
    return _client


def reset() -> None:
    """Clear the cached embedding client. Used by tests / config-reload paths."""
    global _client
    _client = None
