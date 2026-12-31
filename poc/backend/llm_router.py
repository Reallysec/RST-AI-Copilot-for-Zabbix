# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""LLM router over a list of OpenAI-compatible providers.

Loads provider list from `RST_LLM_CONFIG` YAML file (default
`<install_dir>/llm_providers.yml`). Falls back to single-provider env vars
(`LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL`) for v0.x compatibility.

Calls go to the first enabled provider. Moving on to the next one when it fails is
an Enterprise feature (``ee/llm_failover.py``).

Each provider is an OpenAI-compatible HTTP endpoint. The OpenAI Python SDK is
the underlying client. Health stats (last_ok_at / consec_failures / etc.) are
exposed via /api/llm/providers for ops dashboards.
"""

from __future__ import annotations

import asyncio
import logging
import os
import ssl
import time
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlparse

import yaml
from openai import AsyncOpenAI, DefaultAsyncHttpxClient

from . import llm_reasoning, output_lang
from .api_errors import ApiError

logger = logging.getLogger("rst.llm_router")

DEFAULT_CONFIG = Path(__file__).parent.parent / "llm_providers.yml"


@dataclass
class Provider:
    id: str
    base_url: str
    api_key: str
    model: str
    # Generous default — investigate / triage / report are long structured-
    # output calls that legitimately run 40–110s; 60s would intermittently
    # time them out.
    timeout_s: float = 180.0
    enabled: bool = True
    tags: list[str] = field(default_factory=list)
    # 推理强度覆盖：auto（按调用方意图）| off | low | high。见 llm_reasoning.py。
    reasoning: str = "auto"
    # TLS：自签名 / 私有 CA 的 https 网关（客户在 RST AI Fabric 前面套 nginx）。
    # ca_bundle 是网关机上的 PEM 路径（首选）；tls_verify=False 只给内网排障用。
    ca_bundle: str = ""
    tls_verify: bool = True
    # runtime stats
    last_ok_at: float = 0.0
    last_fail_at: float = 0.0
    last_error: str = ""
    consec_failures: int = 0
    total_calls: int = 0
    total_failures: int = 0


class AllProvidersFailed(RuntimeError):
    """Raised when no provider we may use answered."""


# ── OpenAI 兼容网关的错误码（RST AI Fabric 的契约；OpenAI 自己也用其中几个）──────
# 网关错误码 → (api_errors 码, 回给我们 UI 的 HTTP 状态, 是否换下一家 provider)。
# 换不换的依据：内容 / 请求本身的问题换一家也一样（还可能把被拦的内容发去别处），
# 配额 / 限流 / 上游挂了换一家正好。Key / 授权类错误换一家也有意义——别家有别家的 Key。
# 给 UI 的状态码故意不照抄网关的 401/403：前端把 401 当「登录过期」。
_GATEWAY_CODES: dict[str, tuple[str, int, bool]] = {
    "invalid_api_key": ("llm_gw_key_invalid", 502, True),
    "key_disabled": ("llm_gw_key_invalid", 502, True),
    "key_expired": ("llm_gw_key_invalid", 502, True),
    "model_not_allowed": ("llm_gw_model_not_allowed", 502, True),
    "ip_not_allowed": ("llm_gw_ip_not_allowed", 502, True),
    "license_required": ("llm_gw_license_required", 502, True),
    "model_not_found": ("llm_gw_model_not_found", 502, True),
    "rate_limit_rpm": ("llm_gw_rate_limited", 503, True),
    "rate_limit_tpm": ("llm_gw_rate_limited", 503, True),
    "rate_limit_concurrency": ("llm_gw_rate_limited", 503, True),
    "model_busy": ("llm_gw_rate_limited", 503, True),
    "insufficient_quota": ("llm_gw_quota_exhausted", 503, True),
    "budget_exceeded": ("llm_gw_quota_exhausted", 503, True),
    "insufficient_balance": ("llm_gw_insufficient_balance", 503, True),
    "invalid_json": ("llm_gw_invalid_request", 502, False),
    "content_blocked": ("llm_gw_content_blocked", 400, False),
    "pii_blocked": ("llm_gw_pii_blocked", 400, False),
    "body_too_large": ("llm_gw_body_too_large", 502, True),
    "upstream_unavailable": ("llm_gw_upstream_unavailable", 502, True),
    "upstream_error": ("llm_gw_upstream_unavailable", 502, True),
}
# 没带（认识的）code 时按 HTTP 状态兜底；400 / 500 不在表里——那是「请求有问题」或
# 「不知道什么问题」，保持原来的通用处理（含推理参数被拒后的重试）。
_STATUS_FALLBACK: dict[int, tuple[str, int, bool]] = {
    401: ("llm_gw_key_invalid", 502, True),
    402: ("llm_gw_insufficient_balance", 503, True),
    403: ("llm_gw_forbidden", 502, True),
    404: ("llm_gw_not_found", 502, True),
    413: ("llm_gw_body_too_large", 502, True),
    429: ("llm_gw_rate_limited", 503, True),
    502: ("llm_gw_upstream_unavailable", 502, True),
    503: ("llm_gw_upstream_unavailable", 502, True),
    504: ("llm_gw_upstream_unavailable", 502, True),
}
# 这几个码的文案要带上网关给的原因（被拦的理由 / 哪里格式不对 / 证书错在哪）。
_SHOW_REASON = {"llm_gw_content_blocked", "llm_gw_pii_blocked", "llm_gw_invalid_request",
                "llm_gw_tls_failed"}


class LLMGatewayError(AllProvidersFailed, ApiError):
    """一次模型调用失败，且失败原因认得出来（网关错误码 / TLS）。

    是 ApiError：`api_errors.llm_error()` 见到 ApiError 原样返回，于是界面拿到的是
    「额度已用完，请联系管理员」而不是笼统的「所有 provider 都未成功」。
    也是 AllProvidersFailed：原来按它分支的调用方行为不变。
    """

    def __init__(self, code: str, status_code: int, *, gateway_code: str = "",
                 request_id: str = "", **params: Any) -> None:
        ApiError.__init__(self, code, status_code, **params)
        self.gateway_code = gateway_code
        self.request_id = request_id

    def __str__(self) -> str:
        return str(self.detail)


@dataclass
class GatewayFailure:
    gateway_code: str      # 网关原始 code（或 "tls" / "http_<status>"）
    status: int | None     # 网关回的 HTTP 状态
    api_code: str          # api_errors.MESSAGES 里的码
    http_status: int       # 回给 UI 的状态
    failover: bool
    request_id: str = ""
    message: str = ""      # 网关 error.message（只进日志；_SHOW_REASON 的码才给界面）

    def to_error(self, p: "Provider") -> LLMGatewayError:
        params: dict[str, Any] = {"provider": p.id, "model": p.model}
        if self.api_code in _SHOW_REASON:
            params["reason"] = self.message[:200] or self.gateway_code
        return LLMGatewayError(self.api_code, self.http_status, gateway_code=self.gateway_code,
                               request_id=self.request_id, **params)


def _request_id(e: BaseException) -> str:
    rid = getattr(e, "request_id", None)
    if not rid:
        headers = getattr(getattr(e, "response", None), "headers", None)
        try:
            rid = headers.get("x-request-id") if headers is not None else None
        except Exception:  # noqa: BLE001
            rid = None
    return str(rid) if rid else ""


def _tls_reason(e: BaseException) -> str:
    """证书校验 / TLS 握手失败的原因；不是 TLS 问题返回空串。"""
    seen: set[int] = set()
    cur: BaseException | None = e
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        # SSLWantRead / WantWrite 只是「还在等数据」，读超时的异常链里就有，不算 TLS 失败。
        waiting = isinstance(cur, (ssl.SSLWantReadError, ssl.SSLWantWriteError))
        if (isinstance(cur, ssl.SSLError) and not waiting) or "CERTIFICATE_VERIFY_FAILED" in str(cur):
            return str(cur)[:200]
        cur = cur.__cause__ or cur.__context__
    return ""


def classify_gateway_error(e: BaseException) -> GatewayFailure | None:
    """把 SDK 抛的异常认成网关错误。认不出来（超时、500、裸 400…）返回 None，
    走原来的通用处理。"""
    status = getattr(e, "status_code", None)
    status = status if isinstance(status, int) else None
    code = getattr(e, "code", None)
    message = ""
    body = getattr(e, "body", None)
    if isinstance(body, dict):
        err = body.get("error") if isinstance(body.get("error"), dict) else body
        code = code or err.get("code")
        message = str(err.get("message") or "")
    code = str(code) if code not in (None, "") else ""
    rid = _request_id(e)
    if code in _GATEWAY_CODES:
        api_code, http_status, failover = _GATEWAY_CODES[code]
        return GatewayFailure(code, status, api_code, http_status, failover, rid, message)
    if status in _STATUS_FALLBACK:
        api_code, http_status, failover = _STATUS_FALLBACK[status]
        return GatewayFailure(code or f"http_{status}", status, api_code, http_status,
                              failover, rid, message)
    tls = _tls_reason(e) if status is None else ""
    if tls:
        return GatewayFailure("tls", None, "llm_gw_tls_failed", 502, True, "", tls)
    return None


def _tls_verify(p: "Provider") -> bool | ssl.SSLContext:
    if not p.tls_verify:
        return False
    if p.ca_bundle:
        # 只信这个 CA：私有 CA 的网关不该因为系统根证书多信了谁而放行。
        return ssl.create_default_context(cafile=p.ca_bundle)
    return True


def build_client(p: "Provider") -> AsyncOpenAI:
    """一家 provider 的 SDK 客户端。默认 TLS 设置时不传 http_client，跟原来一模一样。"""
    # SDK 默认 max_retries=2：一次超时会再原样重试两次，调用方要等 3 倍超时。
    # 失败换 provider 由路由层做（failover），SDK 层不重试。
    kwargs: dict[str, Any] = {"api_key": p.api_key, "base_url": p.base_url, "timeout": p.timeout_s,
                              "max_retries": 0}
    verify = _tls_verify(p)
    if verify is not True:
        kwargs["http_client"] = DefaultAsyncHttpxClient(verify=verify)
    return AsyncOpenAI(**kwargs)


def _split_inline_think(resp: Any) -> None:
    """非流式：content 里的 <think>…</think> 挪到 message.reasoning_content。"""
    for ch in getattr(resp, "choices", None) or []:
        msg = getattr(ch, "message", None)
        content = getattr(msg, "content", None)
        if not isinstance(content, str):
            continue
        think, rest = llm_reasoning.split_think(content)
        if not think and rest == content:
            continue
        msg.content = rest
        if think and not getattr(msg, "reasoning_content", None):
            setattr(msg, "reasoning_content", think)


def _split_stream_chunk(splitter: llm_reasoning.ThinkTagSplitter, chunk: Any) -> None:
    """流式：同上，按 chunk 改写 delta。finish_reason 那一帧把扣着的尾巴一起吐出来。"""
    choices = getattr(chunk, "choices", None)
    if not choices:
        return
    ch = choices[0]
    d = getattr(ch, "delta", None)
    if d is None:
        return
    text = getattr(d, "content", None)
    has_text = isinstance(text, str) and text != ""
    think, content = splitter.feed(text) if has_text else ("", "")
    if getattr(ch, "finish_reason", None):
        t2, c2 = splitter.flush()
        think, content = think + t2, content + c2
    if not has_text and not think and not content:
        return
    d.content = content or None
    if think:
        setattr(d, "reasoning_content", (getattr(d, "reasoning_content", None) or "") + think)


def _tail_chunk(think: str, content: str) -> Any:
    """流没带 finish_reason 就结束了、splitter 里还扣着字：补一帧。"""
    delta = SimpleNamespace(content=content or None, reasoning_content=think or None,
                            role=None, tool_calls=None)
    return SimpleNamespace(choices=[SimpleNamespace(index=0, delta=delta, finish_reason=None)],
                           usage=None)


class ProviderFailed(Exception):
    """One provider failed in a way another one may not. Never leaves the router."""

    def __init__(self, provider: Provider, failure: GatewayFailure | None, error: Exception) -> None:
        super().__init__(str(error))
        self.provider = provider
        self.failure = failure
        self.error = error


class LLMRouter:
    def __init__(self, providers: list[Provider], strategy: str = "failover") -> None:
        self._providers = providers
        self._strategy = strategy
        self._clients: dict[str, AsyncOpenAI] = {}

    @property
    def providers(self) -> list[Provider]:
        return list(self._providers)

    @property
    def strategy(self) -> str:
        return self._strategy

    def _get_client(self, p: Provider) -> AsyncOpenAI:
        if p.id not in self._clients:
            self._clients[p.id] = build_client(p)
        return self._clients[p.id]

    @staticmethod
    def _record_failure(p: Provider, e: Exception) -> GatewayFailure | None:
        failure = classify_gateway_error(e)
        p.last_fail_at = time.time()
        p.last_error = str(e)[:300]
        if failure and failure.request_id:
            # 管理员在 AI 配置页看到的最后一次错误带上 request id，好去网关调用日志里对。
            p.last_error = f"{p.last_error[:240]} (X-Request-Id: {failure.request_id})"
        p.consec_failures += 1
        p.total_calls += 1
        p.total_failures += 1
        return failure

    @staticmethod
    def _retry_without_reasoning(level: str | None, e: Exception) -> bool:
        """带推理参数被 400：去掉参数再试一次。网关明说是内容 / 格式问题的不试。"""
        if level is None or getattr(e, "status_code", None) != 400:
            return False
        failure = classify_gateway_error(e)
        return failure is None or failure.failover

    def schedule_close(self) -> None:
        """Best-effort async close of the cached HTTP clients after a router
        swap — closes the httpx connection pools instead of leaking them until
        GC. No-op (GC reclaims) when called outside a running event loop."""
        clients = list(self._clients.values())
        self._clients.clear()
        if not clients:
            return

        async def _close() -> None:
            for c in clients:
                try:
                    await c.close()
                except Exception:  # noqa: BLE001
                    pass

        try:
            asyncio.get_running_loop().create_task(_close())
        except RuntimeError:
            pass  # no running loop (sync / test context) — GC reclaims them

    @staticmethod
    def _with_reasoning(
        p: Provider, kwargs: dict[str, Any], hint: str | None,
    ) -> tuple[dict[str, Any], str | None]:
        """把调用方的推理意图翻成这家供应商的参数。返回 (kwargs, 实际档位或 None)。"""
        family = llm_reasoning.detect_family(p.base_url, p.model)
        kwargs = llm_reasoning.merge_params(kwargs, llm_reasoning.always_params(family))
        level = llm_reasoning.resolve(p.reasoning, hint)
        if level is None:
            return dict(kwargs), None
        extra = llm_reasoning.params_for(family, p.model, level)
        if not extra:
            return dict(kwargs), None
        out = llm_reasoning.merge_params(kwargs, extra)
        # 思考档单独一层超时：provider 的 timeout_s 是按普通调用定的。
        if level == "high" and "timeout" not in out:
            out["timeout"] = max(p.timeout_s, _thinking_timeout_s())
        return out, level

    @staticmethod
    def _failover(enabled: list[Provider]):
        """``ee/llm_failover.py`` when there is a second provider to try and the
        licence includes it, else None: only the first enabled provider is used,
        so its outage surfaces as an error instead of rolling over."""
        if len(enabled) <= 1:
            return None
        from . import ee_loader, license_state
        if not license_state.premium_entitled("llm_failover"):
            return None
        return ee_loader.load_ee("llm_failover")

    def _active_providers(self) -> list[Provider]:
        """Enabled providers this licence may use, in failover order."""
        enabled = [p for p in self._providers if p.enabled]
        # ponytail: silent truncation, no per-call log; status() exposes failover_locked.
        return enabled if self._failover(enabled) is not None else enabled[:1]

    def _prepare(self, kwargs: dict[str, Any]) -> list[Provider]:
        """Add the output-language directive; return the enabled providers."""
        if not self._providers:
            raise RuntimeError("No LLM providers configured (set llm_providers.yml or LLM_API_KEY/LLM_MODEL).")
        enabled = [p for p in self._providers if p.enabled]
        if not enabled:
            raise RuntimeError(
                "No enabled LLM providers. Check llm_providers.yml or env vars."
            )
        if "messages" in kwargs:
            kwargs["messages"] = output_lang.with_directive(kwargs["messages"])
        return enabled

    @staticmethod
    def _all_failed(failures: list[ProviderFailed]) -> Exception:
        """What the caller gets: the last reason a gateway named, else a generic error."""
        for f in reversed(failures):
            if f.failure is not None:
                return f.failure.to_error(f.provider)
        return AllProvidersFailed(
            f"All {len(failures)} enabled providers failed. Last error: {failures[-1].error}")

    async def chat_completion(
        self, *, timeout: float | None = None, reasoning: str | None = None, **kwargs: Any,
    ) -> tuple[Any, Provider]:
        """Return (response, provider_used).

        `timeout` overrides the provider's baked-in timeout for THIS request
        only — short-lived interactive calls (generate / repair) pass a small
        value so a hung primary fails fast instead of blocking for the
        full 180s configured for long structured calls (triage / investigate).

        `reasoning` is the caller's thinking intent (none / low / high / unset),
        translated per provider; a provider that 400s on those params is retried
        once without them (see llm_reasoning.py). The system prompt gets the
        output-language directive (see output_lang.py).
        """
        enabled = self._prepare(kwargs)
        failover = self._failover(enabled)
        if failover is not None:
            return await failover.complete(self, enabled, kwargs, timeout, reasoning)
        try:
            return await self._complete_one(enabled[0], kwargs, timeout, reasoning), enabled[0]
        except ProviderFailed as e:
            raise self._all_failed([e]) from e.error

    async def chat_completion_stream(
        self, *, timeout: float | None = None, reasoning: str | None = None, **kwargs: Any,
    ):
        """Streaming variant. Yields tuples (provider, chunk). `reasoning` as above."""
        enabled = self._prepare(kwargs)
        failover = self._failover(enabled)
        if failover is not None:
            async for item in failover.stream(self, enabled, kwargs, timeout, reasoning):
                yield item
            return
        try:
            async for item in self._stream_one(enabled[0], kwargs, timeout, reasoning):
                yield item
        except ProviderFailed as e:
            raise self._all_failed([e]) from e.error

    async def _complete_one(
        self, p: Provider, kwargs: dict[str, Any], timeout: float | None, reasoning: str | None,
    ) -> Any:
        """One provider, one answer. Raises ProviderFailed when another provider
        may be tried, LLMGatewayError when none should be (blocked content)."""
        base = {**kwargs, "model": p.model}
        if timeout is not None:
            base["timeout"] = timeout
        kwargs2, level = self._with_reasoning(p, base, reasoning)
        start = time.perf_counter()
        try:
            client = self._get_client(p)  # CA 文件坏了在这里炸：算这家失败
            try:
                resp = await client.chat.completions.create(**kwargs2)
            except Exception as create_err:  # noqa: BLE001
                if not self._retry_without_reasoning(level, create_err):
                    raise
                logger.warning(
                    "reasoning_params_rejected — retrying without them",
                    extra={"provider": p.id, "level": level, "error": str(create_err)[:200]},
                )
                resp = await client.chat.completions.create(**base)
        except Exception as e:  # noqa: BLE001
            duration_ms = int((time.perf_counter() - start) * 1000)
            failure = self._record_failure(p, e)
            logger.warning(
                "llm_provider_failed",
                extra={
                    "provider": p.id,
                    "model": p.model,
                    "duration_ms": duration_ms,
                    "error": str(e)[:300],
                    "consec_failures": p.consec_failures,
                    "gateway_code": failure.gateway_code if failure else None,
                    "request_id": failure.request_id if failure else None,
                },
            )
            if failure and not failure.failover:
                raise failure.to_error(p) from e
            raise ProviderFailed(p, failure, e) from e

        _split_inline_think(resp)
        self._record_ok(p, "llm_provider_ok", start)
        return resp

    async def _stream_one(
        self, p: Provider, kwargs: dict[str, Any], timeout: float | None, reasoning: str | None,
    ):
        """Same for a stream. Once the first chunk is out we COMMIT: a mid-stream
        failure surfaces as it is (no resume), never as ProviderFailed."""
        base = {**kwargs, "model": p.model, "stream": True}
        if timeout is not None:
            base["timeout"] = timeout
        kwargs2, level = self._with_reasoning(p, base, reasoning)
        start = time.perf_counter()
        yielded_any = False
        splitter = llm_reasoning.ThinkTagSplitter()
        try:
            client = self._get_client(p)
            try:
                stream = await client.chat.completions.create(**kwargs2)
            except Exception as create_err:  # noqa: BLE001
                if not self._retry_without_reasoning(level, create_err):
                    raise
                logger.warning(
                    "reasoning_params_rejected — retrying without them",
                    extra={"provider": p.id, "level": level, "error": str(create_err)[:200]},
                )
                stream = await client.chat.completions.create(**base)
            async for chunk in stream:
                yielded_any = True
                _split_stream_chunk(splitter, chunk)
                yield p, chunk
            think, content = splitter.flush()
            if think or content:
                yield p, _tail_chunk(think, content)
        except Exception as e:  # noqa: BLE001
            duration_ms = int((time.perf_counter() - start) * 1000)
            failure = self._record_failure(p, e)
            logger.warning(
                "llm_provider_stream_failed",
                extra={
                    "provider": p.id,
                    "model": p.model,
                    "duration_ms": duration_ms,
                    "yielded_any": yielded_any,
                    "error": str(e)[:300],
                    "gateway_code": failure.gateway_code if failure else None,
                    "request_id": failure.request_id if failure else None,
                },
            )
            if yielded_any:
                raise
            if failure and not failure.failover:
                raise failure.to_error(p) from e
            raise ProviderFailed(p, failure, e) from e

        self._record_ok(p, "llm_provider_stream_ok", start)

    @staticmethod
    def _record_ok(p: Provider, event: str, start: float) -> None:
        p.last_ok_at = time.time()
        p.consec_failures = 0
        p.total_calls += 1
        logger.info(
            event,
            extra={
                "provider": p.id,
                "model": p.model,
                "duration_ms": int((time.perf_counter() - start) * 1000),
                "tags": p.tags,
            },
        )

    def status(self) -> dict[str, Any]:
        active = {p.id for p in self._active_providers()}
        return {
            "strategy": self._strategy,
            # Enabled providers beyond the first sit idle without llm_failover; the UI locks them.
            "failover_locked": sum(1 for p in self._providers if p.enabled) > len(active),
            "providers": [
                {
                    "id": p.id,
                    "model": p.model,
                    "base_url": p.base_url,
                    "enabled": p.enabled,
                    "active": p.id in active,
                    "tags": p.tags,
                    # Masked key — last 4 chars only, for UI display.
                    # The real key NEVER leaves the gateway.
                    "api_key_last4": p.api_key[-4:] if p.api_key else "",
                    "timeout_s": p.timeout_s,
                    "reasoning": p.reasoning,
                    "ca_bundle": getattr(p, "ca_bundle", ""),
                    "tls_verify": getattr(p, "tls_verify", True),
                    "consec_failures": p.consec_failures,
                    "total_calls": p.total_calls,
                    "total_failures": p.total_failures,
                    "last_ok_at": p.last_ok_at or None,
                    "last_fail_at": p.last_fail_at or None,
                    "last_error": p.last_error[:200] if p.last_error else "",
                }
                for p in self._providers
            ],
        }


def _config_path() -> Path:
    raw = os.environ.get("RST_LLM_CONFIG", "").strip()
    return Path(raw) if raw else DEFAULT_CONFIG


def _thinking_timeout_s() -> float:
    """reasoning=high 调用的超时下限（秒）。RST_LLM_THINKING_TIMEOUT_S，默认 600。"""
    try:
        v = float(os.environ.get("RST_LLM_THINKING_TIMEOUT_S", "").strip() or 600)
        return v if v > 0 else 600.0
    except ValueError:
        return 600.0


def _as_bool(value: Any, default: bool) -> bool:
    """YAML 里手写的 `tls_verify: "false"` 不能被 bool() 读成 True。"""
    if value is None:
        return default
    if isinstance(value, str):
        v = value.strip().lower()
        if v in ("false", "0", "no", "off"):
            return False
        if v in ("true", "1", "yes", "on"):
            return True
        return default
    return bool(value)


def _check_ca_bundle(pid: str, path: str) -> None:
    if not Path(path).is_file():
        raise ValueError(f"provider '{pid}' 的 CA 证书文件不存在：{path}（填网关所在机器上的路径）")
    try:
        ssl.create_default_context(cafile=path)
    except (ssl.SSLError, OSError) as e:
        raise ValueError(f"provider '{pid}' 的 CA 证书文件无法读取（需要 PEM 格式）：{path}：{e}")


def config_path() -> Path:
    """Public name: embeddings.py keeps its `embedding:` section in the same file."""
    return _config_path()


def _from_yaml(path: Path) -> LLMRouter:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict) or "providers" not in raw:
        # A file with only an `embedding:` section (what saving the embedding
        # settings writes on a fresh install) is not "0 providers on purpose" —
        # fall back to env. An explicit `providers: []` still means none.
        logger.info("llm_providers_file_without_providers — falling back to env",
                    extra={"path": str(path)})
        return _from_env()
    raw_providers = raw.get("providers") or []
    routing = raw.get("routing") or {}
    strategy = (routing.get("strategy") or "failover").strip().lower()
    if strategy != "failover":
        logger.warning(
            f"strategy '{strategy}' not yet supported, defaulting to failover"
        )
        strategy = "failover"

    providers: list[Provider] = []
    for entry in raw_providers:
        pid = entry.get("id")
        if not pid:
            logger.warning("provider entry missing 'id', skipping")
            continue

        api_key_env = (entry.get("api_key_env") or "").strip()
        api_key = (entry.get("api_key") or "").strip()
        if api_key_env and not api_key:
            api_key = os.environ.get(api_key_env, "").strip()
        if not api_key:
            logger.warning(
                f"provider '{pid}' has no api_key (env '{api_key_env}' empty / missing). "
                "Skipping."
            )
            continue

        base_url = (entry.get("base_url") or "").strip()
        if not base_url:
            logger.warning(f"provider '{pid}' has no base_url, skipping")
            continue
        model = (entry.get("model") or "").strip()
        if not model:
            logger.warning(f"provider '{pid}' has no model, skipping")
            continue

        providers.append(Provider(
            id=pid,
            base_url=base_url,
            api_key=api_key,
            model=model,
            timeout_s=float(entry.get("timeout_s", 180.0)),
            enabled=bool(entry.get("enabled", True)),
            tags=list(entry.get("tags") or []),
            reasoning=llm_reasoning.normalize_mode(entry.get("reasoning")),
            ca_bundle=str(entry.get("ca_bundle") or "").strip(),
            tls_verify=_as_bool(entry.get("tls_verify"), True),
        ))

    logger.info(
        "llm_providers_loaded",
        extra={
            "source": "yaml",
            "path": str(path),
            "count": len(providers),
            "enabled": sum(1 for p in providers if p.enabled),
        },
    )
    return LLMRouter(providers, strategy=strategy)


def _from_env() -> LLMRouter:
    """Backward-compat: build a single-provider router from LLM_* env vars."""
    api_key = os.environ.get("LLM_API_KEY", "").strip()
    model = os.environ.get("LLM_MODEL", "").strip()
    base_url = os.environ.get(
        "LLM_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3"
    ).strip()

    if not api_key or not model:
        logger.warning(
            "llm_providers_unconfigured — No llm_providers.yml AND no LLM_API_KEY/LLM_MODEL env. "
            "Gateway has no LLM — /api/generate etc. will 500."
        )
        return LLMRouter([])

    timeout_s = float(os.environ.get("LLM_TIMEOUT_S", "180") or "180")
    p = Provider(
        id="default",
        base_url=base_url,
        api_key=api_key,
        model=model,
        timeout_s=timeout_s,
        tags=["env-default"],
        reasoning=llm_reasoning.normalize_mode(os.environ.get("LLM_REASONING")),
    )
    logger.info(
        "llm_providers_loaded",
        extra={"source": "env", "count": 1, "enabled": 1},
    )
    return LLMRouter([p])


def load_router() -> LLMRouter:
    cfg = _config_path()
    if cfg.exists():
        try:
            return _from_yaml(cfg)
        except Exception as e:  # noqa: BLE001
            logger.error(
                f"failed to load llm_providers.yml at {cfg}: {e}. "
                "Falling back to env vars."
            )
    return _from_env()


_router: LLMRouter | None = None


def get_router() -> LLMRouter:
    global _router
    if _router is None:
        _router = load_router()
    return _router


def reset() -> None:
    """Force reload (e.g., after editing llm_providers.yml). Used by /api/llm/reload."""
    global _router
    old = _router
    _router = None
    if old is not None:
        old.schedule_close()
    # The embedding client may have borrowed a chat provider's url/key.
    from . import embeddings

    embeddings.reset()


def save_providers(providers_payload: list[dict[str, Any]]) -> dict[str, Any]:
    """Persist a provider list to llm_providers.yml and reload the router.

    Each entry in `providers_payload` may set `api_key` directly. If `api_key`
    is empty AND a provider with the same `id` already exists in the current
    router, the existing key is preserved — this is how "edit but don't
    re-enter the key" works on the UI side.

    Returns the new `status()` after reload.
    """
    cfg = _config_path()
    cfg.parent.mkdir(parents=True, exist_ok=True)

    # Build id → existing key map for "leave blank to keep" UX.
    existing_keys: dict[str, tuple[str, str]] = {}  # id → (key, host it belongs to)
    try:
        for p in get_router()._providers:
            if p.api_key:
                existing_keys[p.id] = (p.api_key, (urlparse(p.base_url).hostname or "").lower())
    except Exception:  # noqa: BLE001
        # Brand-new install with no router yet — fine.
        pass

    cleaned: list[dict[str, Any]] = []
    for entry in providers_payload:
        pid = (entry.get("id") or "").strip()
        if not pid:
            raise ValueError("provider missing 'id'")
        base_url = (entry.get("base_url") or "").strip()
        if not base_url:
            raise ValueError(f"provider '{pid}' missing 'base_url'")
        # URL validation — previously a malformed base_url was silently
        # accepted and only blew up later inside httpx on the first /generate.
        _p = urlparse(base_url)
        if _p.scheme not in ("http", "https") or not _p.hostname:
            raise ValueError(
                f"provider '{pid}' base_url 不合法：{base_url!r}。"
                f"必须是 http:// 或 https:// 开头的完整 URL"
            )
        model = (entry.get("model") or "").strip()
        if not model:
            raise ValueError(f"provider '{pid}' missing 'model'")
        api_key = (entry.get("api_key") or "").strip()
        if not api_key:
            # Try to inherit from current router state.
            api_key, key_host = existing_keys.get(pid, ("", ""))
            if api_key and key_host != _p.hostname.lower():
                raise ApiError("secret_reentry_required")  # a stored key only goes to its own host
        if not api_key:
            raise ValueError(
                f"provider '{pid}' has no api_key (none provided and none on file)"
            )
        item: dict[str, Any] = {
            "id": pid,
            "enabled": bool(entry.get("enabled", True)),
            "base_url": base_url,
            "api_key": api_key,
            "model": model,
            "timeout_s": float(entry.get("timeout_s", 180.0)),
            "tags": list(entry.get("tags") or []),
            "reasoning": llm_reasoning.normalize_mode(entry.get("reasoning")),
        }
        # TLS 选项只在偏离默认时落盘：原有的 yaml 保存一遍不会多出两行。
        ca_bundle = str(entry.get("ca_bundle") or "").strip()
        if ca_bundle:
            _check_ca_bundle(pid, ca_bundle)
            item["ca_bundle"] = ca_bundle
        if not _as_bool(entry.get("tls_verify"), True):
            item["tls_verify"] = False
        cleaned.append(item)

    payload: dict[str, Any] = {"providers": cleaned, "routing": {"strategy": "failover"}}
    # The embedding settings live in the same file and must survive a providers save.
    if cfg.exists():
        try:
            prev = yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}
        except Exception:  # noqa: BLE001
            prev = {}
        if isinstance(prev, dict) and isinstance(prev.get("embedding"), dict):
            payload["embedding"] = prev["embedding"]
    cfg.write_text(yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8")
    logger.info(
        "llm_providers_saved",
        extra={"path": str(cfg), "count": len(cleaned)},
    )
    reset()
    return get_router().status()


async def probe_provider(entry: dict[str, Any]) -> dict[str, Any]:
    """AI 配置页的「测试连接」：用表单里（还没保存）的值 GET {base_url}/models。

    200 = 地址、Key、授权都对，顺带拿到这个 Key 能用的模型列表（RST AI Fabric 返回的是
    平台别名，正好就是 model 该填的值）。从不写盘。返回
    {ok, models, model_available} 或 {ok: False, error, code, params, request_id}。
    """
    pid = str(entry.get("id") or "").strip()
    base_url = str(entry.get("base_url") or "").strip()
    model = str(entry.get("model") or "").strip()
    api_key = str(entry.get("api_key") or "").strip()

    def fail(err: ApiError, request_id: str = "") -> dict[str, Any]:
        return {"ok": False, "error": err.detail, "code": err.code, "params": err.params,
                "request_id": request_id}

    parsed = urlparse(base_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return fail(ApiError("invalid_request", reason=f"base_url 不合法：{base_url!r}"))
    if not api_key and pid:
        stored = next((p for p in get_router().providers if p.id == pid and p.api_key), None)
        if stored is not None:
            # 已存的 Key 只发往原来的主机：改了地址又留空 Key，等于把客户的 Key 交给新地址。
            if (urlparse(stored.base_url).hostname or "").lower() != parsed.hostname.lower():
                return fail(ApiError("secret_reentry_required"))
            api_key = stored.api_key
    if not api_key:
        return fail(ApiError("llm_gw_key_missing"))

    try:
        timeout_s = float(entry.get("timeout_s") or 20.0)
    except (TypeError, ValueError):
        timeout_s = 20.0
    p = Provider(
        id=pid or "test", base_url=base_url, api_key=api_key, model=model,
        timeout_s=min(max(timeout_s, 1.0), 30.0),
        ca_bundle=str(entry.get("ca_bundle") or "").strip(),
        tls_verify=_as_bool(entry.get("tls_verify"), True),
    )
    if p.ca_bundle:
        try:
            _check_ca_bundle(p.id, p.ca_bundle)
        except ValueError as e:
            return fail(ApiError("connection_test_failed", reason=str(e)))
    client = build_client(p)
    try:
        page = await client.models.list()
        models = [m.id for m in (getattr(page, "data", None) or []) if getattr(m, "id", None)]
    except Exception as e:  # noqa: BLE001
        failure = classify_gateway_error(e)
        logger.warning(
            "llm_provider_test_failed",
            extra={"provider": p.id, "error": str(e)[:300],
                   "gateway_code": failure.gateway_code if failure else None,
                   "request_id": failure.request_id if failure else None},
        )
        if failure is not None:
            return fail(failure.to_error(p), failure.request_id)
        return fail(ApiError("connection_test_failed", reason=str(e)[:300]))
    finally:
        try:
            await client.close()
        except Exception:  # noqa: BLE001
            pass
    return {"ok": True, "models": models, "model_available": (model in models) if model else None}
