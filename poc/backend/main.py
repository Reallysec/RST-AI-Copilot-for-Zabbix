# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import asyncio
import hashlib
import json
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

import yaml
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from . import audit
from .permissions import can, require
from . import api_errors
from . import corrections
from . import crosscut_routes
from . import llm_cost
from . import output_lang
from . import solutions
from . import time_window
from . import backend_adapter
from . import metrics
from . import route_guards
from . import analysis_store
from . import conversation
from . import user_state
from . import dashboards as gw_dashboards
from . import field_masking
from . import ee_loader
from . import heartbeat
from . import index_whitelist
from . import license_state as ls
from . import llm_router
from . import reports as gw_reports
from . import settings as gw_settings

# Overlay settings.yml onto os.environ before any module reads from env.
gw_settings.apply_overlay()
from .rag_endpoints import router as rag_router
from . import inspection_endpoints
from . import auth_routes
from .inspection import store as inspection_store, scheduler as inspection_scheduler
from .auth import (
    SharedSecretMiddleware,
    log_posture as log_auth_posture,
    client_ip_from_request,
    current_user,
)
from .api_errors import ApiError, llm_error, llm_error_event, zabbix_error
from .es_client import close_es, execute_search, get_mapping
from .zabbix_client import ScopeResolutionError
from .zabbix_client import ping as zabbix_ping, server_info as zabbix_server_info
from .explain import explain_log
from .field_dict import get_field_dictionary
from .detection_rule import generate_detection_rule
from .investigate import investigate_alert
from .zabbix_link import HostGroupNotFound, build_zabbix_link
from .csrf import OriginCheckMiddleware
from .viewer_tz import ViewerTimezoneMiddleware
from .llm import generate_dsl, generate_dsl_stream
from .logging_config import configure_logging
from .prompts import PROMPT_VERSION
from . import response_cache
from .rate_limit import RateLimitMiddleware
from .schemas import (
    DetectionRuleRequest,
    ExecuteRequest,
    ExplainLogRequest,
    FeedbackRequest,
    FieldDictRequest,
    GenerateRequest,
    GenerateResponse,
    IncidentReportRequest,
    InvestigateRequest,
    KibanaLinkRequest,
    LLMProvidersSaveRequest,
    AckRequest,
    ReportRequest,
    TriageBatchRequest,
    TriggerCreateRequest,
)
from .triage import triage_alerts
from .validator import validate_dsl
from .body_limit import BodyLimitMiddleware
from fastapi import Request


configure_logging()
logger = logging.getLogger("rst.api")

_FAILED_CASES_PATH = Path(__file__).parent.parent / "eval" / "failed_cases.yaml"
_FAILED_CASES_LOCK = asyncio.Lock()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await ls.initial_load()
    log_auth_posture()
    from . import audit_store
    await audit_store.init()
    await conversation.init()
    await analysis_store.init()
    await user_state.init()
    await inspection_store.init()
    await inspection_scheduler.start()
    # Scheduled operational reports reuse inspection's now-running scheduler.
    from . import report_store
    await report_store.init()
    report_scheduler = ee_loader.load_ee("report_scheduler")
    if report_scheduler is not None:
        report_scheduler.reload()
    elif os.environ.get("RST_REPORT_SCHEDULE", "").strip():
        logger.warning("RST_REPORT_SCHEDULE is set but scheduled reports are an "
                       "Enterprise feature, not included in this build; ignored")
    heartbeat.start()
    from .alerts import ingest as alerts_ingest, store as alerts_store
    await alerts_store.init()
    alerts_ingest.start()
    from . import upgrade
    upgrade.start()
    yield
    await upgrade.stop()
    await alerts_ingest.stop()
    await heartbeat.stop()
    await inspection_scheduler.shutdown()
    await close_es()


app = FastAPI(title="RST AI Copilot for Zabbix — PoC", lifespan=lifespan)

# Routes that spend an LLM call use @llm_post instead of @app.post: the
# rate-limit buckets read this registry (see llm_cost.py).
llm_post = llm_cost.marker(app)
api_errors.install(app)

# Middleware execution order (CORS outermost → handler):
#   request → CORS → OriginCheck → RateLimit → SharedSecret → handler
# add_middleware inserts at position 0, so add inner-first.
app.add_middleware(SharedSecretMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(OriginCheckMiddleware)
app.add_middleware(ViewerTimezoneMiddleware)
app.add_middleware(BodyLimitMiddleware)

# CORS — the SPA is served by this gateway (same origin), so no cross-origin
# access is needed by default and none is granted. Set RST_CORS_ORIGINS to a
# comma-separated allowlist ONLY when hosting the UI on a separate origin
# (e.g. "https://copilot.corp.local"). A literal "*" is honoured but strongly
# discouraged in production. Empty (default) → no CORS middleware at all.
_cors_origins = [o.strip() for o in os.environ.get("RST_CORS_ORIGINS", "").split(",") if o.strip()]
if _cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins,
        # Credentials can't be combined with a "*" origin per the CORS spec;
        # only enable them for an explicit allowlist.
        allow_credentials="*" not in _cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )


# ─────────────────────────── Metrics (P1-A) ───────────────────────────
# Prometheus scrape target. The middleware records request count + latency
# keyed on the matched route TEMPLATE (not the raw path) so id-bearing URLs
# like /api/conversations/{id} don't blow up label cardinality.


@app.middleware("http")
async def _record_metrics(request: Request, call_next):
    start = time.perf_counter()
    # Stash the client IP so audit events — written as fire-and-forget tasks
    # that inherit this context — can record who/where.
    audit.set_request_ip(client_ip_from_request(request))
    # Same mechanism for the model's output language (see output_lang).
    output_lang.set_for_request(request.cookies.get(output_lang.COOKIE))
    response = await call_next(request)
    route = request.scope.get("route")
    path = getattr(route, "path", None) or "<unmatched>"
    if path != "/metrics":  # don't self-instrument the scrape
        metrics.http_requests.labels(
            request.method, path, str(response.status_code)
        ).inc()
        metrics.http_latency.labels(request.method, path).observe(
            time.perf_counter() - start
        )
    return response


@app.get("/metrics")
def metrics_endpoint():
    """Prometheus scrape endpoint. Not under /api/* so it needs no shared
    secret — the customer's Prometheus scrapes it on the internal network."""
    status = ls.get_state().get("status")
    metrics.license_usable.set(
        1.0 if status in (ls.STATUS_VALID, ls.STATUS_EXPIRING, ls.STATUS_GRACE)
        else 0.0
    )
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


# ─────────────────────────── Helpers ───────────────────────────


def _check_index(index: str) -> None:
    """Reject requests targeting an index outside the configured whitelist."""
    wl = index_whitelist.get()
    if not wl.is_allowed(index):
        raise HTTPException(
            status_code=403,
            detail=(
                f"Index '{index}' is not in the configured whitelist "
                f"(RST_INDEX_WHITELIST = {wl.patterns()}). "
                "Contact the gateway admin to add the pattern if appropriate."
            ),
        )


def _llm_http_error(e: Exception, *, context: str = "llm") -> HTTPException:
    """Map an LLM-call exception to a coded, classified error (timeout / no
    provider / unparseable) — shared by every LLM endpoint. The provider's raw
    text stays in the server log (api_errors.llm_error)."""
    return llm_error(e, context=context)


# ─────────────────────────── /api/generate ───────────────────────────


_SHARED_OWNER = "__local__"


def _conv_owner(request: Request) -> str:
    """Owner bucket for a conversation: the SSO user, or a shared default in
    demo/single-user mode (no SSO). Conversations are personal state; the owner
    is taken from the server-side auth context and is NEVER trusted from the
    client — a client cannot spoof another user's history."""
    user = current_user(request)
    username = user.get("username") if isinstance(user, dict) else None
    return str(username) if username else _SHARED_OWNER


# A re-ask within this window that is this similar (bigram Dice) means the
# previous answer didn't help — retire it as a few-shot example.
_REPEAT_WINDOW_S = 300
_REPEAT_SIMILARITY = 0.35


async def _solution_examples(question: str, index: str, owner: str) -> list[dict]:
    """Validated examples for this question, plus the repeat-ask failure
    signal. Best effort: the solutions store is an accelerator only."""
    try:
        await _flag_repeat_ask(question, index, owner)
    except Exception as e:  # noqa: BLE001
        logger.warning("repeat_ask_check_failed", extra={"error": str(e)[:200]})
    return await solutions.find_similar(question, index, top_k=3, owner=owner)


# owner → recent asks {question, index, ts, ok, thumbs_down}. A rephrased re-ask
# only means "that answer didn't help" when the earlier answer never executed
# successfully or got a thumbs-down; a follow-up after a working answer is not
# a failure signal.
# ponytail: per-process memory; with several workers a worker only sees its
# own asks, so retirement gets rarer, never wrong.
_recent_asks: dict[str, list[dict]] = {}


def _note_ask(question: str, index: str, owner: str, now: float | None = None) -> None:
    now = time.time() if now is None else now
    asks = [a for a in _recent_asks.get(owner, []) if now - a["ts"] <= _REPEAT_WINDOW_S][-9:]
    asks.append({"question": question, "index": index, "ts": now, "ok": False, "thumbs_down": False})
    _recent_asks[owner] = asks


def _note_outcome(question: str, index: str, owner: str, **flags: bool) -> None:
    for a in reversed(_recent_asks.get(owner, [])):
        if a["question"] == question and a["index"] == index:
            a.update(flags)
            return


async def _flag_repeat_ask(question: str, index: str, owner: str, now: float | None = None) -> None:
    now = time.time() if now is None else now
    try:
        for prior in reversed(_recent_asks.get(owner, [])):
            pq = prior["question"]
            if now - prior["ts"] > _REPEAT_WINDOW_S or prior["index"] != index or not pq or pq == question:
                continue
            if solutions.cheap_similarity(question, pq) < _REPEAT_SIMILARITY:
                continue
            if prior["ok"] and not prior["thumbs_down"]:
                continue  # the earlier answer worked: this is a follow-up
            n = await solutions.reject_by_question(pq, index, owner, "repeat_ask")
            logger.info("solution_repeat_ask", extra={"index": index, "retired": n})
            return  # one retirement per ask is enough
    finally:
        _note_ask(question, index, owner, now)


def _capture_correction(question: str, index: str, prior_turns: list[dict], request: Request) -> None:
    """Turn "不对，错包要看 net.if.in.errors" said mid-conversation into a KB
    entry (corrections.py). Admin-only like /api/kb/upload: KB text reaches
    every prompt, so writing it is configuration-level power."""
    if not prior_turns or not can(request, "kb.manage"):
        return
    if not corrections.looks_like_correction(question):
        return  # free lexical gate — no LLM call for an ordinary question
    prior = prior_turns[-1]
    audit.fire_and_forget(corrections.capture(
        correction=question, owner=_conv_owner(request),
        question=prior.get("question"), index=index, dsl=prior.get("dsl"),
    ))


@llm_post("/api/generate", dependencies=[require("ai.use")], rpm_env="RST_RATELIMIT_GENERATE", rpm=30.0,
          response_model=GenerateResponse)
async def generate(req: GenerateRequest, request: Request, response: Response):
    start = time.perf_counter()
    _check_index(req.index)
    user = current_user(request)
    conv_owner = _conv_owner(request)

    prior_turns: list[dict] = []
    in_conv_id = req.conversation_id
    if in_conv_id:
        existing = await conversation.get(in_conv_id, owner=conv_owner)
        if existing:
            prior_turns = existing["turns"]
        else:
            in_conv_id = None  # stale — start fresh

    try:
        mapping = await get_mapping(req.index)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to get mapping for '{req.index}': {e}")

    # Response cache — single-turn only (prior context would change output). Keyed
    # on question+index+mapping fingerprint+prompt version+masking mode+time_range,
    # so a mapping change / prompt-pack swap / masking-mode switch invalidates. The
    # masking mode is folded in defensively: different modes must never share an
    # entry even if the current prompt happens not to vary by it.
    cache_key: str | None = None
    cached = None
    if not prior_turns:
        cache_key = response_cache.make_key(
            "generate", req.question.strip(), req.index,
            response_cache.fingerprint(mapping), PROMPT_VERSION,
            field_masking.current_mode(), req.time_range or "",
        )
        cached = response_cache.get(cache_key)

    _capture_correction(req.question, req.index, prior_turns, request)

    if cached is not None:
        dsl, explanation, confidence, confidence_reason = cached
        response.headers["X-Cache"] = "hit"
    else:
        examples = await _solution_examples(req.question, req.index, conv_owner)
        try:
            dsl, explanation, confidence, confidence_reason = await generate_dsl(
                req.question, req.index, mapping, prior_turns=prior_turns, time_range=req.time_range,
                examples=examples,
            )
        except Exception as e:
            raise _llm_http_error(e, context="LLM 生成")
        response.headers["X-Cache"] = "miss"
        if cache_key is not None and dsl is not None:
            response_cache.set(cache_key, (dsl, explanation, confidence, confidence_reason))

    if dsl is not None:
        try:
            validate_dsl(dsl)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"DSL validation failed: {e}")

    out_conv_id, _ = await conversation.get_or_create(in_conv_id, owner=conv_owner)
    await conversation.append_turn(out_conv_id, {
        "question": req.question,
        "index": req.index,
        "dsl": dsl,
        "explanation": explanation,
    }, owner=conv_owner)

    duration_ms = int((time.perf_counter() - start) * 1000)
    license_status = ls.get_state()["status"]
    logger.info(
        "generate",
        extra={
            "prompt_version": PROMPT_VERSION,
            "index": req.index,
            "question_len": len(req.question),
            "confidence": confidence,
            "dsl_is_null": dsl is None,
            "duration_ms": duration_ms,
            "license_status": license_status,
            "conversation_id": out_conv_id,
            "prior_turns_count": len(prior_turns),
            "user": user,
        },
    )
    audit.fire_and_forget(audit.write_event(
        "generate",
        index=req.index,
        user=user,
        license_status=license_status,
        prompt_version=PROMPT_VERSION,
        duration_ms=duration_ms,
        extra={
            "confidence": confidence,
            "dsl_is_null": dsl is None,
            "conversation_id": out_conv_id,
            "prior_turns_count": len(prior_turns),
        },
    ))
    return GenerateResponse(
        dsl=dsl,
        explanation=explanation,
        confidence=confidence,
        confidence_reason=confidence_reason,
        prompt_version=PROMPT_VERSION,
        conversation_id=out_conv_id,
    )


# ─────────────────────────── /api/generate/stream (Round 7) ───────────────────────────


@llm_post("/api/generate/stream", dependencies=[require("ai.use")])
async def generate_stream(req: GenerateRequest, request: Request):
    """Streaming version of /api/generate — emits SSE frames.

    Frame types (each is one `data: <json>\\n\\n` block):
      {"type": "meta",  "conversation_id": "...", "prompt_version": "v3-..."}
      {"type": "chunk", "text": "<delta>", "provider": "ark-primary"}
      {"type": "done",  "dsl": {...}|null, "explanation": "...",
                        "confidence": "low|medium|high",
                        "confidence_reason": "..."|null,
                        "validation_error": "..."|null,
                        "duration_ms": 1234}
      {"type": "error", "message": "..."}

    The DSL is only validated AFTER the full response is parsed; clients
    should wait for "done" before treating the JSON as authoritative.
    """
    start = time.perf_counter()
    _check_index(req.index)
    user = current_user(request)
    conv_owner = _conv_owner(request)

    prior_turns: list[dict] = []
    in_conv_id = req.conversation_id
    if in_conv_id:
        existing = await conversation.get(in_conv_id, owner=conv_owner)
        if existing:
            prior_turns = existing["turns"]
        else:
            in_conv_id = None

    try:
        mapping = await get_mapping(req.index)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to get mapping for '{req.index}': {e}")

    out_conv_id, _ = await conversation.get_or_create(in_conv_id, owner=conv_owner)

    _capture_correction(req.question, req.index, prior_turns, request)
    examples = await _solution_examples(req.question, req.index, conv_owner)

    async def event_stream():
        # Emit meta frame first so the client can show conversation/prompt-version
        # info even while the LLM is still warming up.
        yield _sse({
            "type": "meta",
            "conversation_id": out_conv_id,
            "prompt_version": PROMPT_VERSION,
        })

        final_dsl: dict | None = None
        final_explanation = ""
        final_confidence = "medium"
        final_confidence_reason: str | None = None
        validation_error: str | None = None
        try:
            async for ev in generate_dsl_stream(
                req.question, req.index, mapping, prior_turns=prior_turns, time_range=req.time_range,
                examples=examples, reasoning=req.reasoning,
            ):
                if ev["type"] == "done":
                    final_dsl = ev.get("dsl")
                    final_explanation = ev.get("explanation", "")
                    final_confidence = ev.get("confidence", "medium")
                    final_confidence_reason = ev.get("confidence_reason")
                    if final_dsl is not None:
                        try:
                            validate_dsl(final_dsl)
                        except Exception as ve:  # noqa: BLE001
                            validation_error = str(ve)
                    duration_ms = int((time.perf_counter() - start) * 1000)
                    if final_dsl is not None:
                        await conversation.append_turn(out_conv_id, {
                            "question": req.question,
                            "index": req.index,
                            "dsl": final_dsl,
                            "explanation": final_explanation,
                        }, owner=conv_owner)
                    license_status = ls.get_state()["status"]
                    yield _sse({
                        "type": "done",
                        "dsl": final_dsl,
                        "explanation": final_explanation,
                        "confidence": final_confidence,
                        "confidence_reason": final_confidence_reason,
                        "validation_error": validation_error,
                        "duration_ms": duration_ms,
                        "conversation_id": out_conv_id,
                    })
                    audit.fire_and_forget(audit.write_event(
                        "generate",
                        index=req.index,
                        user=user,
                        license_status=license_status,
                        prompt_version=PROMPT_VERSION,
                        duration_ms=duration_ms,
                        outcome="success" if validation_error is None else "fail",
                        error=validation_error,
                        extra={
                            "confidence": final_confidence,
                            "dsl_is_null": final_dsl is None,
                            "conversation_id": out_conv_id,
                            "prior_turns_count": len(prior_turns),
                            "stream": True,
                        },
                    ))
                else:
                    yield _sse(ev)
        except Exception as e:  # noqa: BLE001
            yield _sse(llm_error_event(e, context="generate_stream"))

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",  # disable nginx buffering if reverse-proxied
            "Connection": "keep-alive",
        },
    )


def _sse(payload: dict) -> bytes:
    """Format a payload dict as an SSE `data:` frame (UTF-8 bytes)."""
    return ("data: " + json.dumps(payload, ensure_ascii=False) + "\n\n").encode("utf-8")


# ─────────────────────────── /api/execute ───────────────────────────


@llm_post("/api/execute", dependencies=[require("view")], rpm_env="RST_RATELIMIT_EXECUTE", rpm=30.0)
async def execute(req: ExecuteRequest, request: Request):
    start = time.perf_counter()
    _check_index(req.index)
    user = current_user(request)
    try:
        validate_dsl(req.dsl)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"DSL validation failed: {e}")
    # A malformed since/until is the user's input, not a bad Zabbix call: reject
    # it here (400 invalid_time) instead of inside execute_search, where it would
    # trigger an LLM auto-repair round-trip and be reported as a Zabbix error.
    time_window.resolve_bounds(req.time_range, req.since, req.until)
    repaired_dsl: dict | None = None
    result: dict | None = None
    try:
        result = await execute_search(req.index, req.dsl, time_range=req.time_range, host=req.host, tag=req.tag, since=req.since, until=req.until)
    except ScopeResolutionError as e:
        # Host/group couldn't be resolved — a user-input error, not a bad call.
        # Return it directly; auto-repair (an LLM round-trip) can't fix a typo.
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        # Self-repair: feed the failed call + Zabbix error back to the LLM once.
        orig_err = str(e)
        from .llm import repair_zabbix_call
        try:  # an LLM call: only for those who may use AI
            fixed = await repair_zabbix_call(req.dsl, orig_err) if can(request, "ai.use") else None
        except Exception:
            fixed = None
        repair_err: str | None = None
        if fixed and fixed != req.dsl:
            try:
                validate_dsl(fixed)
                result = await execute_search(req.index, fixed, time_range=req.time_range, host=req.host, tag=req.tag, since=req.since, until=req.until)
                repaired_dsl = fixed
            except Exception as e2:
                repair_err = str(e2)
        if result is None:
            # Both the original and the auto-repair (if any) failed. Surface
            # BOTH errors so the user understands what was tried, and audit the
            # failed attempt instead of silently dropping it.
            audit.fire_and_forget(audit.write_event(
                "execute",
                index=req.index,
                user=user,
                outcome="fail",
                error=orig_err,
                extra={"method": req.dsl.get("method"), "repair_attempted": fixed is not None,
                       "repair_error": repair_err},
            ))
            # Zabbix's own text (item keys, SQL fragments, host names) stays in
            # the server log and the audit event above, never in the response.
            logger.warning("execute_rejected: %s | repair: %s", orig_err[:500], (repair_err or "")[:500])
            raise ApiError("zabbix_call_rejected_repair_failed" if fixed is not None
                           else "zabbix_call_rejected", 400)
    if repaired_dsl is not None and isinstance(result, dict):
        result["_repaired"] = True
        result["_repaired_dsl"] = repaired_dsl
    duration_ms = int((time.perf_counter() - start) * 1000)
    hits = 0
    if isinstance(result, dict):
        total = (result.get("hits") or {}).get("total") or {}
        hits = total.get("value", 0) if isinstance(total, dict) else 0
    try:
        dsl_size = len(json.dumps(req.dsl, ensure_ascii=False))
    except Exception:
        dsl_size = -1
    logger.info(
        "execute",
        extra={
            "index": req.index,
            "dsl_size_bytes": dsl_size,
            "hits": hits,
            "duration_ms": duration_ms,
            "user": user,
        },
    )
    audit.fire_and_forget(audit.write_event(
        "execute",
        index=req.index,
        user=user,
        duration_ms=duration_ms,
        extra={"method": (repaired_dsl or req.dsl).get("method"), "dsl_size_bytes": dsl_size, "hits": hits},
    ))
    # A call that returned rows used item keys / params that work on THIS
    # Zabbix — remember it as a few-shot example (solutions.py). Off the
    # response path; `question` is only sent on an answer's first execution.
    if req.question and hits > 0:
        _note_outcome(req.question, req.index, _conv_owner(request), ok=True)
        audit.fire_and_forget(solutions.record_success(
            question=req.question, index=req.index, dsl=repaired_dsl or req.dsl,
            hits=hits, owner=_conv_owner(request),
        ))
    return result


# ─────────────────────────── /api/kibana-link ───────────────────────────


@app.post("/api/zabbix-link", dependencies=[require("view")])
async def zabbix_link(req: KibanaLinkRequest, request: Request):
    _check_index(req.index)
    user = current_user(request)
    # Origin/Referer let us derive a browser-reachable Zabbix host when
    # ZABBIX_PUBLIC_URL isn't set — otherwise the link inherits the internal
    # docker hostname and the user's browser can't resolve it.
    origin = request.headers.get("origin") or request.headers.get("referer")
    try:
        result = await build_zabbix_link(req.index, req.dsl, request_origin=origin)
    except HostGroupNotFound as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise zabbix_error(e, context="zabbix_link") from e
    audit.fire_and_forget(audit.write_event(
        "zabbix_link", index=req.index, user=user,
    ))
    return result


# ─────────────────────────── /api/explain-log ───────────────────────────


@llm_post("/api/explain-log", dependencies=[require("ai.use")], rpm_env="RST_RATELIMIT_EXPLAIN_LOG", rpm=30.0)
async def explain_log_endpoint(req: ExplainLogRequest, request: Request):
    if not req.doc:
        raise HTTPException(status_code=400, detail="doc is empty")
    if req.index:
        _check_index(req.index)
    user = current_user(request)
    start = time.perf_counter()
    try:
        result = await explain_log(req.doc, req.index)
    except Exception as e:
        raise _llm_http_error(e, context="日志解释")
    duration_ms = int((time.perf_counter() - start) * 1000)
    try:
        doc_size = len(json.dumps(req.doc, ensure_ascii=False))
    except Exception:
        doc_size = -1
    license_status = ls.get_state()["status"]
    logger.info(
        "explain_log",
        extra={
            "index": req.index,
            "doc_size_bytes": doc_size,
            "log_type": result.get("log_type"),
            "severity": result.get("severity"),
            "confidence": result.get("confidence"),
            "duration_ms": duration_ms,
            "license_status": license_status,
            "user": user,
        },
    )
    audit.fire_and_forget(audit.write_event(
        "explain_log",
        index=req.index,
        user=user,
        license_status=license_status,
        duration_ms=duration_ms,
        extra={
            "log_type": result.get("log_type"),
            "severity": result.get("severity"),
            "confidence": result.get("confidence"),
        },
    ))
    return result


# ─────────────────────────── /api/investigate-alert ───────────────────────────


def _agentic_module():
    """The multi-round investigation (Enterprise), or None: the same endpoint then
    answers with the free single-pass investigation, never a 403."""
    ee = ee_loader.load_ee("agentic_investigate")
    if ee is None or not ls.premium_entitled("agentic_investigation") or not ee.agentic_enabled():
        return None
    return ee


@llm_post("/api/investigate-alert", dependencies=[require("ai.use")], rpm_env="RST_RATELIMIT_INVESTIGATE", rpm=30.0)
async def investigate_alert_endpoint(req: InvestigateRequest, request: Request):
    if not req.alert:
        raise HTTPException(status_code=400, detail="alert is empty")
    _check_index(req.index)
    user = current_user(request)
    start = time.perf_counter()
    agentic = _agentic_module()
    try:
        if agentic is not None:
            result = await agentic.agentic_investigate_alert(
                req.alert, req.index, window_minutes=req.window_minutes
            )
        else:
            result = await investigate_alert(req.alert, req.index, window_minutes=req.window_minutes)
    except Exception as e:
        raise _llm_http_error(e, context="问题调查")
    duration_ms = int((time.perf_counter() - start) * 1000)
    license_status = ls.get_state()["status"]
    logger.info(
        "investigate_alert",
        extra={
            "index": req.index,
            "agentic": agentic is not None,
            "agentic_steps": result.get("agentic_steps"),
            "alert_type": result.get("alert_type"),
            "severity": result.get("severity"),
            "is_likely_fp": result.get("is_likely_false_positive"),
            "context_count": result.get("context_count"),
            "duration_ms": duration_ms,
            "license_status": license_status,
            "user": user,
        },
    )
    audit.fire_and_forget(audit.write_event(
        "investigate_alert",
        index=req.index,
        user=user,
        license_status=license_status,
        duration_ms=duration_ms,
        extra={
            "alert_type": result.get("alert_type"),
            "severity": result.get("severity"),
            "is_likely_fp": result.get("is_likely_false_positive"),
            "context_count": result.get("context_count"),
        },
    ))
    # Persist for the analysis-records history (best-effort, owner-scoped).
    result["analysis_id"] = await analysis_store.record(
        "investigation", result, owner=_conv_owner(request)
    )
    return result


# ─────────────────────────── /api/field-dict ───────────────────────────


@app.post("/api/field-dict", dependencies=[require("view")])
async def field_dict_endpoint(req: FieldDictRequest, request: Request):
    if not req.index:
        raise HTTPException(status_code=400, detail="index is required")
    _check_index(req.index)
    user = current_user(request)
    start = time.perf_counter()
    try:
        result = await get_field_dictionary(req.index, q=req.q)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Field dictionary failed: {e}")
    duration_ms = int((time.perf_counter() - start) * 1000)
    logger.info(
        "field_dict",
        extra={
            "index": req.index,
            "doc_count": result.get("doc_count"),
            "fields_count": len(result.get("fields") or []),
            "truncated": result.get("truncated"),
            "duration_ms": duration_ms,
            "user": user,
        },
    )
    audit.fire_and_forget(audit.write_event(
        "field_dict",
        index=req.index,
        user=user,
        duration_ms=duration_ms,
        extra={
            "doc_count": result.get("doc_count"),
            "fields_count": len(result.get("fields") or []),
        },
    ))
    return result


# ─────────────────────────── /api/detection-rule/generate (v1.0.4) ───────────────────────────


@llm_post("/api/detection-rule/generate", dependencies=[require("ai.use")], rpm_env="RST_RATELIMIT_DETECTION_RULE", rpm=30.0)
async def detection_rule_generate(req: DetectionRuleRequest, request: Request):
    if not req.question or not req.question.strip():
        raise HTTPException(status_code=400, detail="question is empty")
    _check_index(req.index)
    user = current_user(request)
    start = time.perf_counter()
    try:
        mapping = await get_mapping(req.index)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"get_mapping failed: {e}")
    try:
        result = await generate_detection_rule(
            req.question, req.index, mapping, req.rule_type_hint,
        )
    except ApiError:
        raise  # 带码的错误（含 LLM 网关错误）原样透传，别降成无码的 422/400
    except ValueError as e:
        raise HTTPException(status_code=422, detail=f"Detection rule generation rejected: {e}")
    except Exception as e:
        raise _llm_http_error(e, context="检测规则生成")
    duration_ms = int((time.perf_counter() - start) * 1000)
    license_status = ls.get_state()["status"]
    logger.info(
        "detection_rule_generate",
        extra={
            "index": req.index,
            "rule_type": result.get("rule_type"),
            "confidence": result.get("confidence"),
            "refused": result.get("rule") is None,
            "duration_ms": duration_ms,
            "license_status": license_status,
            "user": user,
        },
    )
    audit.fire_and_forget(audit.write_event(
        "detection_rule_generate",
        index=req.index,
        user=user,
        license_status=license_status,
        duration_ms=duration_ms,
        extra={
            "rule_type": result.get("rule_type"),
            "confidence": result.get("confidence"),
            "refused": result.get("rule") is None,
        },
    ))
    return result


# ─────────────────────────── /api/trigger/create (write) ───────────────────────────


@app.post("/api/trigger/create", dependencies=[require("trigger.create")])
async def trigger_create_endpoint(req: TriggerCreateRequest, request: Request):
    """Create a generated trigger in Zabbix, forced to DISABLED status.

    The one deliberate write path. The trigger is created disabled so an
    operator reviews before enabling.
    """
    if not isinstance(req.rule, dict) or not req.rule.get("expression"):
        raise HTTPException(status_code=400, detail="rule.expression is required")
    _check_index(req.index)
    user = current_user(request)
    from .zabbix_client import create_trigger
    try:
        result = await create_trigger(req.index, req.rule, hosts=req.hosts)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"创建触发器失败: {e}")

    # Build a deep link to the host's trigger list in the Zabbix frontend.
    from .zabbix_link import public_zabbix_url
    origin = request.headers.get("origin") or request.headers.get("referer")
    base = public_zabbix_url(origin)
    hostid = result.get("hostid")
    result["url"] = (
        f"{base}/triggers.php?context=host&filter_set=1&filter_hostids%5B0%5D={hostid}"
        if hostid else f"{base}/zabbix.php?action=problem.view"
    )

    audit.fire_and_forget(audit.write_event(
        "trigger_create", index=req.index, user=user,
        extra={"triggerid": result.get("triggerid"), "host": result.get("host")},
    ))
    return result


# ─────────────────────────── /api/hosts (host drill-down) ───────────────────────────


@app.get("/api/hosts", dependencies=[require("view")])
async def list_hosts_endpoint(index: str):
    """List hosts in a host group — feeds the trigger host-picker and the
    query-page host drill-down filter."""
    if not index or not index.strip():
        raise HTTPException(status_code=400, detail="index (host group) is required")
    _check_index(index)
    from .zabbix_client import list_hosts
    try:
        hosts = await list_hosts(index.strip())
    except Exception as e:
        raise zabbix_error(e, context="hosts") from e
    return {"total": len(hosts), "hosts": hosts}


# ─────────────────────────── /api/problem/ack (write) ───────────────────────────


async def _require_visible_events(eventids: list[str]) -> None:
    """Every event must belong to a host inside RST_INDEX_WHITELIST; otherwise
    404, the same answer as an unknown event id."""
    from .zabbix_client import get_client
    try:
        rows = await get_client().call("event.get", {
            "output": ["eventid"], "eventids": list(eventids), "selectHosts": ["hostid"]}) or []
        hosts = {str(h["hostid"]) for r in rows for h in r.get("hosts") or []}
        ok_hosts = set(await index_whitelist.allowed_hostids(sorted(hosts)))
    except Exception as e:  # noqa: BLE001 — fail closed
        raise zabbix_error(e, context="problem_ack_scope") from e
    ok = {str(r["eventid"]) for r in rows
          if r.get("hosts") and all(str(h["hostid"]) in ok_hosts for h in r["hosts"])}
    if any(str(e) not in ok for e in eventids):
        raise HTTPException(status_code=404, detail="事件不存在")


@app.post("/api/problem/ack", dependencies=[require("problem.ack")])
async def problem_ack_endpoint(req: AckRequest, request: Request):
    """Acknowledge (and optionally close) Zabbix problem events."""
    if not req.eventids:
        raise HTTPException(status_code=400, detail="eventids is required")
    user = current_user(request)
    if index_whitelist.get().is_active():
        await _require_visible_events(req.eventids)
    from .zabbix_client import acknowledge_events
    try:
        result = await acknowledge_events(req.eventids, close=req.close, message=req.message)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"确认问题失败: {e}")
    try:
        # The alerts list is a copy of these events. Without this write the
        # toast says "acknowledged" and a refresh still shows them as open work.
        from .alerts.ingest import note_acknowledged
        done = result.get("eventids")
        await note_acknowledged(req.eventids if done is None else done)
    except Exception as e:  # noqa: BLE001 — Zabbix already accepted the ack
        logger.warning("alert_ack_mirror_failed: %s", e)
    audit.fire_and_forget(audit.write_event(
        "problem_ack", user=user,
        extra={"eventids": req.eventids, "close": req.close},
    ))
    return result


# ─────────────────────────── Streaming variants (trigger / investigate / triage) ───────────────────────────

_SSE_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "X-Accel-Buffering": "no",
    "Connection": "keep-alive",
}


# Stream twins spend the same LLM call as their non-stream route, so their
# rate-limit bucket is shared (rate_limit._BUCKET_ALIAS).
@llm_post("/api/detection-rule/generate/stream", dependencies=[require("ai.use")])
async def detection_rule_stream(req: DetectionRuleRequest, request: Request):
    if not req.question or not req.question.strip():
        raise HTTPException(status_code=400, detail="question is empty")
    _check_index(req.index)
    try:
        mapping = await get_mapping(req.index)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"get_mapping failed: {e}")
    from .detection_rule import build_messages, normalize as _dr_normalize
    from .llm import stream_structured
    system, user_prompt = await build_messages(req.question, req.index, mapping, req.rule_type_hint)

    async def gen():
        yield _sse({"type": "meta"})
        async for ev in stream_structured(system, user_prompt):
            if ev["type"] == "done":
                try:
                    result = _dr_normalize(ev["payload"], req.index)
                except Exception as e:  # noqa: BLE001
                    yield _sse({"type": "error", "message": f"normalize failed: {e}"})
                    return
                yield _sse({"type": "done", "result": result})
            else:
                yield _sse(ev)

    return StreamingResponse(gen(), media_type="text/event-stream", headers=_SSE_HEADERS)


@llm_post("/api/investigate-alert/stream", dependencies=[require("ai.use")])
async def investigate_stream(req: InvestigateRequest, request: Request):
    if not req.alert:
        raise HTTPException(status_code=400, detail="alert is empty")
    _check_index(req.index)
    from .investigate import build_messages, normalize as _inv_normalize
    from .llm import stream_structured
    system, user_prompt, ctx_count = await build_messages(
        req.alert, req.index, req.window_minutes or 30,
    )

    async def gen():
        yield _sse({"type": "meta"})
        async for ev in stream_structured(system, user_prompt):
            if ev["type"] == "done":
                try:
                    result = _inv_normalize(ev["payload"], ctx_count)
                except Exception as e:  # noqa: BLE001
                    yield _sse({"type": "error", "message": f"normalize failed: {e}"})
                    return
                yield _sse({"type": "done", "result": result})
            else:
                yield _sse(ev)

    return StreamingResponse(gen(), media_type="text/event-stream", headers=_SSE_HEADERS)


def _triage_scope(req: TriageBatchRequest) -> str | None:
    """The `index` triage fetches from: one whitelisted group, or every allowed
    group (`all_groups`) — whitelist-scoped inside triage._fetch_alerts."""
    if req.alerts is None and not req.index and not req.all_groups:
        raise HTTPException(status_code=400, detail="either 'alerts', 'index' or 'all_groups' is required")
    if req.index and not req.all_groups:
        _check_index(req.index)
    if req.all_groups and req.alerts is None:
        from .triage import ALL_GROUPS
        return ALL_GROUPS
    return req.index


@llm_post("/api/triage/batch/stream", dependencies=[require("ai.use")])
async def triage_stream(req: TriageBatchRequest, request: Request):
    index = _triage_scope(req)
    from .triage import degraded as _triage_degraded, finalize as _triage_finalize, prepare as _triage_prepare
    from .llm import stream_structured
    prepared = await _triage_prepare(
        req.alerts, index=index, query=req.query,
        window_minutes=req.window_minutes, max_alerts=req.max_alerts,
        max_clusters_to_llm=req.max_clusters_to_llm,
    )

    async def gen():
        yield _sse({"type": "meta"})
        if "short" in prepared:
            yield _sse({"type": "done", "result": prepared["short"]})
            return
        async for ev in stream_structured(prepared["system"], prepared["user"]):
            if ev["type"] in ("done", "error"):
                if ev["type"] == "error":
                    # Model down / unparseable: still show the correlated incidents, unscored.
                    logger.warning("triage stream degraded: %s", ev.get("message"))
                    result = _triage_degraded(prepared["ctx"])
                else:
                    try:
                        result = _triage_finalize(ev["payload"], prepared["ctx"])
                    except Exception as e:  # noqa: BLE001
                        logger.warning("triage finalize failed: %s", e)
                        result = _triage_degraded(prepared["ctx"])
                # Same archive as the non-stream route, so streamed runs show up in 分析记录.
                result["analysis_id"] = await analysis_store.record(
                    "triage", result, owner=_conv_owner(request)
                )
                yield _sse({"type": "done", "result": result})
            else:
                yield _sse(ev)

    return StreamingResponse(gen(), media_type="text/event-stream", headers=_SSE_HEADERS)


# ─────────────────────────── /api/triage/batch (v1.0.5) ───────────────────────────


@llm_post("/api/triage/batch", dependencies=[require("ai.use")], rpm_env="RST_RATELIMIT_TRIAGE_BATCH", rpm=6.0)
async def triage_batch_endpoint(req: TriageBatchRequest, request: Request):
    index = _triage_scope(req)
    user = current_user(request)
    start = time.perf_counter()
    try:
        result = await triage_alerts(
            req.alerts,
            index=index,
            query=req.query,
            window_minutes=req.window_minutes,
            max_alerts=req.max_alerts,
            max_clusters_to_llm=req.max_clusters_to_llm,
        )
    except HTTPException:
        raise
    except Exception as e:
        raise _llm_http_error(e, context="分诊")
    duration_ms = int((time.perf_counter() - start) * 1000)
    license_status = ls.get_state()["status"]
    logger.info(
        "triage_batch",
        extra={
            "index": req.index,
            "total_alerts": result.get("total_alerts"),
            "total_clusters": result.get("total_clusters"),
            "scored_clusters": result.get("scored_clusters"),
            "truncated": result.get("truncated"),
            "duration_ms": duration_ms,
            "license_status": license_status,
            "user": user,
        },
    )
    audit.fire_and_forget(audit.write_event(
        "triage_batch",
        index=req.index,
        user=user,
        license_status=license_status,
        duration_ms=duration_ms,
        extra={
            "total_alerts": result.get("total_alerts"),
            "total_clusters": result.get("total_clusters"),
            "scored_clusters": result.get("scored_clusters"),
            "truncated": result.get("truncated"),
        },
    ))
    result["analysis_id"] = await analysis_store.record(
        "triage", result, owner=_conv_owner(request)
    )
    return result


@app.get("/api/analysis", dependencies=[require("view")])
async def analysis_list_endpoint(
    request: Request, kind: str | None = None, limit: int = 30, before: float | None = None,
    q: str | None = None,
):
    limit = max(1, min(limit, 100))
    if kind is not None and kind not in ("investigation", "triage"):
        raise HTTPException(status_code=400, detail="kind must be investigation or triage")
    return await analysis_store.list_records(kind, limit, before, owner=_conv_owner(request), q=q)


@app.get("/api/analysis/{rec_id}", dependencies=[require("view")])
async def analysis_detail_endpoint(rec_id: str, request: Request):
    rec = await analysis_store.get_record(rec_id, owner=_conv_owner(request))
    if not rec:
        raise HTTPException(status_code=404, detail="analysis record not found or expired")
    return rec


# ─────────────────────────── /api/state (per-owner state) ───────────────────────────
#
# Durable cross-device UI state (prefs / history / saved queries / triage
# disposition). Owner is resolved server-side from the SSO identity — never
# trusted from the client (see user_state.owner_for).


def _check_state_write(kind: str, request: Request) -> None:
    """Personal kinds are the caller's own; team-shared ones need library.write."""
    if kind in user_state.SHARED_KINDS and not can(request, "library.write"):
        raise HTTPException(status_code=403, detail="当前角色没有权限：library.write")


def _check_state_kind(kind: str) -> None:
    if kind not in user_state.ALLOWED_KINDS:
        raise HTTPException(
            status_code=400,
            detail=f"unknown state kind '{kind}'. allowed: {sorted(user_state.ALLOWED_KINDS)}",
        )


@app.get("/api/state/{kind}", dependencies=[require("view")])
async def list_state(kind: str, request: Request):
    _check_state_kind(kind)
    owner = user_state.owner_for(kind, current_user(request))
    try:
        items = await user_state.list_items(owner, kind)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"state list failed: {e}")
    return {"items": items}


@app.get("/api/state/{kind}/{key}", dependencies=[require("view")])
async def get_state(kind: str, key: str, request: Request):
    _check_state_kind(kind)
    owner = user_state.owner_for(kind, current_user(request))
    try:
        value = await user_state.get(owner, kind, key)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"state get failed: {e}")
    return {"key": key, "value": value}


@app.put("/api/state/{kind}/{key}", dependencies=[require("view")])
async def put_state(kind: str, key: str, request: Request):
    _check_state_kind(kind)
    _check_state_write(kind, request)
    user = current_user(request)
    owner = user_state.owner_for(kind, user)
    updated_by = (user or {}).get("username") if user else None
    try:
        value = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="body must be valid JSON")
    try:
        await user_state.put(owner, kind, key, value, updated_by)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"state put failed: {e}")
    return {"ok": True}


@app.delete("/api/state/{kind}/{key}", dependencies=[require("view")])
async def delete_state(kind: str, key: str, request: Request):
    _check_state_kind(kind)
    _check_state_write(kind, request)
    owner = user_state.owner_for(kind, current_user(request))
    try:
        ok = await user_state.delete(owner, kind, key)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"state delete failed: {e}")
    return {"ok": ok}


# ─────────────────────────── /api/report/incident (v1.0.3) ───────────────────────────


@llm_post("/api/report/incident", dependencies=[require("ai.use")], rpm_env="RST_RATELIMIT_REPORT_INCIDENT", rpm=6.0)
async def incident_report_endpoint(req: IncidentReportRequest, request: Request):
    if req.alert is None and not req.alert_id and req.investigation is None:
        raise HTTPException(
            status_code=400,
            detail="must provide one of: alert, alert_id, investigation",
        )
    _check_index(req.index)
    route_guards.require_feature("incident_report")
    ee = ee_loader.load_ee("incident_report")
    user = current_user(request)
    start = time.perf_counter()
    try:
        result = await ee.generate_incident_report(
            index=req.index,
            alert=req.alert,
            alert_id=req.alert_id,
            investigation=req.investigation,
            window_minutes=req.window_minutes,
            include_evidence=req.include_evidence,
            evidence_limit=req.evidence_limit,
        )
    except ApiError:
        raise  # 带码的错误（含 LLM 网关错误）原样透传，别降成无码的 422/400
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise _llm_http_error(e, context="事件报告")
    duration_ms = int((time.perf_counter() - start) * 1000)
    license_status = ls.get_state()["status"]
    inv = result.get("investigation") or {}
    logger.info(
        "incident_report",
        extra={
            "index": req.index,
            "alert_id": req.alert_id,
            "alert_type": inv.get("alert_type"),
            "severity": inv.get("severity"),
            "evidence_count": result.get("evidence_count"),
            "markdown_chars": len(result.get("markdown") or ""),
            "duration_ms": duration_ms,
            "license_status": license_status,
            "user": user,
        },
    )
    audit.fire_and_forget(audit.write_event(
        "incident_report",
        index=req.index,
        user=user,
        license_status=license_status,
        duration_ms=duration_ms,
        extra={
            "alert_id": req.alert_id,
            "alert_type": inv.get("alert_type"),
            "severity": inv.get("severity"),
            "evidence_count": result.get("evidence_count"),
            "markdown_chars": len(result.get("markdown") or ""),
        },
    ))
    return result


# ─────────────────────────── Conversations ───────────────────────────


@app.get("/api/conversations/{conv_id}", dependencies=[require("view")])
async def get_conversation_endpoint(conv_id: str, request: Request):
    entry = await conversation.get(conv_id, owner=_conv_owner(request))
    if not entry:
        raise HTTPException(status_code=404, detail="conversation not found or expired")
    return entry


@app.delete("/api/conversations/{conv_id}", dependencies=[require("conversation.own")])
async def delete_conversation_endpoint(conv_id: str, request: Request):
    deleted = await conversation.delete(conv_id, owner=_conv_owner(request))
    return {"ok": deleted}


# ─────────────────────────── /api/feedback ───────────────────────────


@app.post("/api/feedback", dependencies=[require("view")])
async def feedback(req: FeedbackRequest, request: Request):
    if not req.correct:
        _note_outcome(req.question, req.index, _conv_owner(request), thumbs_down=True)
        # A thumbs-down retires the worked example this answer would have
        # become — by question, since the call sent here is the generated one
        # and the store holds the executed (possibly auto-repaired) one.
        audit.fire_and_forget(solutions.reject_by_question(
            req.question, req.index, _conv_owner(request), "thumbs_down",
        ))
        # The comment box next to 👎 is where a correction gets typed in full;
        # skip the lexical gate (the user was asked what was wrong) — distill
        # still decides whether it is worth keeping.
        if req.comment and req.comment.strip() and can(request, "kb.manage"):
            audit.fire_and_forget(corrections.capture(
                correction=req.comment, owner=_conv_owner(request),
                question=req.question, index=req.index, dsl=req.dsl, gated=False,
            ))
    record = {
        "id": uuid.uuid4().hex,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "question": req.question,
        "index": req.index,
        "dsl": req.dsl,
        "correct": req.correct,
        "comment": req.comment,
        "suggested_dsl": req.suggested_dsl,
        "prompt_version": req.prompt_version,
        "dsl_was_edited": req.dsl_was_edited,
    }
    if req.correct and not req.comment and req.suggested_dsl is None:
        logger.info(
            "feedback_positive",
            extra={"index": req.index, "prompt_version": req.prompt_version},
        )
        return {"status": "logged"}

    async with _FAILED_CASES_LOCK:
        try:
            await asyncio.to_thread(_append_failed_case, record)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to persist feedback: {e}")

    logger.info(
        "feedback_correction" if req.correct else "feedback_negative",
        extra={
            "index": req.index,
            "prompt_version": req.prompt_version,
            "has_comment": bool(req.comment),
            "has_suggested": req.suggested_dsl is not None,
            "dsl_was_edited": bool(req.dsl_was_edited),
        },
    )
    return {"status": "saved"}


# The safe loader/dumper, in C where libyaml is there (about ten times faster).
_YamlLoader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
_YamlDumper = getattr(yaml, "CSafeDumper", yaml.SafeDumper)


def _stable_case_id(case: dict) -> str:
    """Deterministic id for a legacy case that predates stored ids — derived
    from its content so it's the same across loads (no persistence needed).
    New cases get a uuid at write time; this only backfills old ones."""
    basis = "|".join([
        str(case.get("timestamp") or ""),
        str(case.get("question") or ""),
        json.dumps(case.get("dsl"), ensure_ascii=False, sort_keys=True),
    ])
    return "c" + hashlib.sha1(basis.encode("utf-8")).hexdigest()[:15]


# Each write rewrites the whole file, so it has to stay small; oldest go first.
_MAX_FAILED_CASES = 1000


def _append_failed_case(record: dict) -> None:
    data = _load_failed_cases()
    data["cases"] = [*data["cases"], record][-_MAX_FAILED_CASES:]
    _atomic_write_yaml(data)


def _load_failed_cases() -> dict:
    if not _FAILED_CASES_PATH.exists():
        return {"cases": []}
    try:
        with open(_FAILED_CASES_PATH, encoding="utf-8") as f:
            data = yaml.load(f, Loader=_YamlLoader) or {}
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}
    if "cases" not in data or not isinstance(data["cases"], list):
        data["cases"] = []
    # Ensure every case carries a stable id so the UI can delete by id (not by
    # a positional index that shifts when the list changes under it).
    for c in data["cases"]:
        if isinstance(c, dict) and not c.get("id"):
            c["id"] = _stable_case_id(c)
    return data


def _atomic_write_yaml(data: dict) -> None:
    _FAILED_CASES_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = _FAILED_CASES_PATH.with_suffix(_FAILED_CASES_PATH.suffix + ".tmp")
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as f:
        yaml.dump(data, f, Dumper=_YamlDumper, allow_unicode=True, sort_keys=False)
    os.replace(tmp_path, _FAILED_CASES_PATH)


# ─────────────────────────── Health ───────────────────────────


@app.get("/healthz")
@app.get("/api/health")
async def healthz():
    """Liveness probe — most LB / ingress controllers default to /api/health
    or /health, so we accept both paths for the same payload.

    The version header is how the host updater (one-click upgrade) tells the new
    container from the old one during its health gate (upgrade.VERSION_HEADER)."""
    from .upgrade import VERSION_HEADER

    return JSONResponse({"status": "ok"}, headers={VERSION_HEADER: str(ls.APP_VERSION or "")})


@app.get("/readyz")
async def readyz():
    # Unauthenticated probe: reports the Zabbix major only; the full version and
    # capabilities are on GET /api/settings/zabbix.
    from .zabbix_client import configured as zabbix_configured

    if not zabbix_configured():  # fresh install: the UI shows "set up Zabbix"
        raise HTTPException(status_code=503, detail={"status": "not_ready", "zabbix": "not configured",
                                                     "code": "zabbix_not_configured"})
    try:
        # The version is cached for the process, so it alone would report
        # "ready" forever after the first success: ping live every time.
        if not await zabbix_ping():
            raise HTTPException(status_code=503, detail={"status": "not_ready", "zabbix": "ping returned False"})
        info = await zabbix_server_info()
        return {"status": "ready", "zabbix": "ok", "zabbix_major": info["major"]}
    except HTTPException:
        raise
    except ApiError as e:  # e.g. zabbix_version_unsupported
        raise HTTPException(status_code=503, detail={"status": "not_ready", "zabbix": e.detail, "code": e.code})
    except Exception as e:
        raise HTTPException(status_code=503, detail={"status": "not_ready", "zabbix": str(e)})


# ─────────────────────────── License ───────────────────────────


@app.get("/api/license/status")
async def license_status():
    # edition / entitled are what the UI locks on; it reads them, never derives them.
    entitled = {f: ls.premium_entitled(f) for f in ls.ENTERPRISE_FEATURES}
    return {**ls.get_state(), "edition": ls.edition(), "entitled": entitled,
            # The open source build has nothing to activate; the page offers no form.
            "can_activate": ee_loader.EE_INSTALLED}


# Activation, deactivation and the host identity; absent in the open source build.
if (_license_routes := ee_loader.load_ee("license_routes")) is not None:
    app.include_router(_license_routes.router)


# ─────────────────────────── LLM Providers (v1.0) ───────────────────────────


@app.get("/api/llm/providers", dependencies=[require("config.manage")])
async def llm_providers_status():
    """Returns the configured LLM providers + per-provider health stats."""
    return llm_router.get_router().status()


@app.post("/api/llm/reload", dependencies=[require("config.manage")])
async def llm_providers_reload(request: Request):
    """Re-read llm_providers.yml from disk. Useful after editing config in place."""
    llm_router.reset()
    return llm_router.get_router().status()


@app.post("/api/llm/providers/save", dependencies=[require("config.manage")])
async def llm_providers_save(req: LLMProvidersSaveRequest, request: Request):
    """Write llm_providers.yml from UI input and reload the router.

    Empty api_key means "keep existing"; pass a non-empty value to rotate.
    Requires admin auth (RST_ADMIN_TOKEN or localhost in dev mode).
    """
    if not req.providers:
        raise HTTPException(status_code=400, detail="providers list is empty")
    try:
        return llm_router.save_providers(req.providers)
    except ApiError:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"save failed: {e}")


# ─────────────────────────── /api/audit/events (Round 6) ───────────────────────────


@app.get("/api/audit/events", dependencies=[require("audit.view")])
async def audit_events(
    request: Request,
    from_ts: str | None = None,
    to_ts: str | None = None,
    action: str | None = None,
    user: str | None = None,
    target_index: str | None = None,
    outcome: str | None = None,
    size: int = 50,
    offset: int = 0,
):
    """Read the gateway audit store. Each filter is optional.

    Audit persistence is an opt-in search-backend feature; the Zabbix gateway
    ships with it disabled by default (no ES/store wired). When disabled we
    short-circuit to an empty result so the UI shows the "audit off" state.
    """
    if size <= 0 or size > 500:
        raise HTTPException(status_code=400, detail="size must be in 1..500")
    audit_enabled = audit.is_enabled()
    if not audit_enabled:
        return {"total": 0, "events": [], "audit_index": audit.index_name(), "audit_enabled": False}

    # Default to the last 24h when no explicit window is given. A relative
    # "now-..." value (legacy ES syntax) is treated as no lower bound.
    if not from_ts or from_ts.startswith("now"):
        from_ts = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    if to_ts and to_ts.startswith("now"):
        to_ts = None

    from . import audit_store
    filters = dict(from_ts=from_ts, to_ts=to_ts, action=action, user=user,
                   target_index=target_index, outcome=outcome)
    try:
        total, events = await audit_store.query(**filters, size=size, offset=offset)
        summary = await audit_store.summary(**filters)
    except Exception:
        return {"total": 0, "events": [], "audit_index": audit.index_name(), "audit_enabled": audit_enabled}

    return {
        "total": total,
        "events": events,
        "summary": summary,
        "audit_index": audit.index_name(),
        "audit_enabled": audit_enabled,
    }


# ─────────────────────────── /api/conversations list (Round 6) ───────────────────────────


@app.get("/api/conversations", dependencies=[require("view")])
async def list_conversations_endpoint(request: Request, limit: int = 30, offset: int = 0):
    if limit <= 0 or limit > 200:
        raise HTTPException(status_code=400, detail="limit must be in 1..200")
    return await conversation.list_all(limit=limit, offset=offset, owner=_conv_owner(request))


# ─────────────────────────── /api/feedback/failed-cases (Round 6) ───────────────────────────


@app.get("/api/feedback/failed-cases", dependencies=[require("config.manage")])
async def list_failed_cases_endpoint(
    request: Request,
    limit: int = 50, offset: int = 0, q: str | None = None, filter: str | None = None,
):
    """List failed cases, newest first. Search (`q` over question/comment) and
    `filter` ('with-suggested' | 'comment-only') are applied SERVER-SIDE so they
    cover the whole dataset, not just the current page. `total` reflects the
    filtered count. Pass `limit<=0` to get the full (filtered) set — used by the
    UI's "export all". Admin-only: cases carry other users' questions."""
    async with _FAILED_CASES_LOCK:
        data = _load_failed_cases()
    cases = data.get("cases") or []
    # Newest last in the file (we append) — return in reverse for UI.
    rev = list(reversed(cases))

    f = (filter or "").strip()
    if f == "with-suggested":
        rev = [c for c in rev if c.get("suggested_dsl")]
    elif f == "comment-only":
        rev = [c for c in rev if (c.get("comment") or "").strip()]

    if q and q.strip():
        ql = q.strip().lower()
        rev = [
            c for c in rev
            if ql in (c.get("question") or "").lower()
            or ql in (c.get("comment") or "").lower()
        ]

    total = len(rev)
    page = rev if limit <= 0 else rev[offset : offset + limit]
    return {"total": total, "cases": page}


@app.delete("/api/feedback/failed-cases/{case_id}", dependencies=[require("config.manage")])
async def delete_failed_case_endpoint(case_id: str, request: Request):
    async with _FAILED_CASES_LOCK:
        data = _load_failed_cases()
        cases = data.get("cases") or []
        # Delete by stable id — a positional index would point at the wrong row
        # if the list changed (another tab/user) between load and click.
        idx = next(
            (i for i, c in enumerate(cases) if isinstance(c, dict) and str(c.get("id")) == case_id),
            -1,
        )
        if idx < 0:
            raise HTTPException(status_code=404, detail=f"case {case_id} not found")
        cases.pop(idx)
        data["cases"] = cases
        try:
            _atomic_write_yaml(data)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(status_code=500, detail=f"persist failed: {e}")
        return {"ok": True, "remaining": len(cases)}


# ─────────────────────────── /api/dashboards (Round 6) ───────────────────────────


@app.get("/api/dashboards", dependencies=[require("view")])
async def list_dashboards():
    return {"panels": gw_dashboards.load()}


@app.post("/api/dashboards", dependencies=[require("library.write")])
async def save_dashboards(req: dict):
    panels = req.get("panels")
    if not isinstance(panels, list):
        raise HTTPException(status_code=400, detail="body must have 'panels' list")
    try:
        return {"panels": gw_dashboards.save(panels)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ─────────────────────────── /api/reports/generate (Round 6) ───────────────────────────


@app.post("/api/reports/generate", dependencies=[require("view")])
async def generate_report_endpoint(req: ReportRequest):
    try:
        return await gw_reports.generate(period=req.period)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"report generation failed: {e}")


@app.get("/api/reports/history", dependencies=[require("view")])
async def reports_history_endpoint(period: str | None = None, limit: int = 50, offset: int = 0):
    """List archived scheduled reports (newest first). Optional period filter."""
    from . import report_store
    if limit <= 0 or limit > 200:
        raise HTTPException(status_code=400, detail="limit must be in 1..200")
    if period is not None and period not in gw_reports.PERIODS:
        raise HTTPException(status_code=400, detail="unknown period")
    return await report_store.list_reports(period=period, limit=limit, offset=offset)


@app.get("/api/reports/history/{report_id}", dependencies=[require("view")])
async def reports_history_item_endpoint(report_id: str):
    """Full archived report (with markdown) by id."""
    from . import report_store
    rep = await report_store.get_report(report_id)
    if not rep:
        raise HTTPException(status_code=404, detail="report not found")
    return rep


# ─────────────────────────── /api/engines (Round 9-C) ───────────────────────────


@app.get("/api/engines", dependencies=[require("view")])
async def list_engines():
    """List supported SIEM backend engines + which one is active.

    Phase 0 only ships the `elastic` adapter; the others are placeholders
    so the UI can show the multi-platform story without the backend actually
    supporting them yet.
    """
    active = backend_adapter.get_adapter()
    return {
        "active": active.engine,
        "query_language": active.query_language,
        "engines": [
            {
                "id": eid,
                "label": backend_adapter.ENGINE_LABELS[eid],
                "status": backend_adapter.ENGINE_STATUS[eid],
            }
            for eid in backend_adapter.ENGINES
        ],
    }


# ─────────────────────────── /api/settings (Round 5) ───────────────────────────


@app.get("/api/settings", dependencies=[require("config.manage")])
async def get_settings():
    """Effective gateway settings; sensitive values masked."""
    return _settings_body(gw_settings.snapshot(mask_sensitive=True))


def _settings_body(state: dict) -> dict:
    from .permissions import enterprise_rbac_entitled
    return {
        "settings": state,
        # Pinned by the process environment: the UI shows them locked.
        "env_locked": gw_settings.env_locked(),
        # Separation of duties / auditor role ride on sso_oidc (Enterprise).
        "sod_entitled": enterprise_rbac_entitled(),
    }


@app.post("/api/settings", dependencies=[require("config.manage")])
async def save_settings(req: dict, request: Request):
    """Save settings → write yaml → patch os.environ → reset modules.

    Requires admin auth (RST_ADMIN_TOKEN or localhost in dev mode) — these
    settings (audit sinks, masking mode, index whitelist) are security-
    sensitive and shouldn't be reachable from arbitrary network clients.

    Body shape: flat keys (audit.enabled) or nested ({audit: {enabled: true}}).
    Sensitive sentinel values <set · N chars> are ignored.
    """
    if not isinstance(req, dict) or not req:
        raise HTTPException(status_code=400, detail="empty body")
    try:
        audit_was_on = audit.is_enabled()
        new_state = gw_settings.save(req)
    except ApiError:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"save failed: {e}")
    # Role overrides / separation of duties change who can do what — the
    # auditor must be able to see that it happened.
    audit.fire_and_forget(audit.write_event(
        "settings_save", user=current_user(request), force=audit_was_on,
        extra={"keys": sorted(map(str, req)), "audit_enabled": audit.is_enabled()},
    ))
    return _settings_body(new_state)


# ─────────────────────────── /api/indices ───────────────────────────


@app.get("/api/indices", dependencies=[require("view")])
async def list_indices(pattern: str | None = None, include_system: bool = False):
    """List Zabbix host groups visible to the gateway.

    Shaped to match the frontend's host-group picker (kept the `indices` key
    for drop-in compatibility). `doc_count` = number of hosts in the group.
    Filters:
      - only returns names allowed by RST_INDEX_WHITELIST (if set)
      - optional `pattern` does a simple substring match on the name
    """
    from .zabbix_client import get_client

    try:
        cli = get_client()
        groups = await cli.call("hostgroup.get", {
            "output": ["groupid", "name"],
            "selectHosts": "count",
            "sortfield": "name",
        }) or []
    except Exception as e:
        raise zabbix_error(e, context="indices") from e

    wl = index_whitelist.get()
    out: list[dict] = []
    for g in groups:
        name = g.get("name") or ""
        if not name:
            continue
        if not wl.is_allowed(name):
            continue
        if pattern and pattern.lower() not in name.lower():
            continue
        try:
            host_count = int(g.get("hosts", 0) or 0)
        except Exception:
            host_count = 0
        out.append({
            "name": name,
            "kind": "host_group",
            "attributes": [],
            "health": "—",
            "status": "—",
            "doc_count": host_count,
            "store_size": "—",
            "backing_indices": [],
        })

    out.sort(key=lambda x: x["name"])
    return {"total": len(out), "indices": out}


# ─────────────────────────── Field Masking ───────────────────────────


@app.get("/api/masking/info", dependencies=[require("view")])
async def masking_info():
    """Returns the active masking mode + the modes the current license can switch to."""
    return {
        "current_mode": field_masking.current_mode(),
        "available_modes": field_masking.available_modes(),
    }


# ─────────────────────────── RAG knowledge base (v1.0.2) ───────────────────────────


app.include_router(rag_router)
app.include_router(inspection_endpoints.router)
app.include_router(auth_routes.router)
app.include_router(crosscut_routes.router)
from . import notify_routes, update_routes  # noqa: E402
app.include_router(notify_routes.router)
app.include_router(update_routes.router)
from . import alerts_routes, posture_routes  # noqa: E402
app.include_router(alerts_routes.router)
app.include_router(posture_routes.router)
from . import baseline_routes, enrichment_routes, platform_ops_routes  # noqa: E402
app.include_router(platform_ops_routes.router)
app.include_router(baseline_routes.router)
app.include_router(enrichment_routes.router)
from . import maintenance_routes, monitor_assist_routes  # noqa: E402
app.include_router(monitor_assist_routes.router)
app.include_router(maintenance_routes.router)


from . import reports_routes, topology_routes, diagnostics_routes  # noqa: E402
app.include_router(reports_routes.router)
app.include_router(topology_routes.router)
app.include_router(diagnostics_routes.router)
from . import change_signals, zabbix_settings  # noqa: E402
app.include_router(zabbix_settings.router)
app.include_router(change_signals.router)
from . import feishu_app, feishu_auth, upgrade as upgrade_mod  # noqa: E402
app.include_router(feishu_app.router)
app.include_router(feishu_auth.router)
app.include_router(upgrade_mod.router)


# ─────────────────────────── Static ───────────────────────────

# React + Geist UI. The legacy /static vanilla HTML was retired on 2026-04-30.
# Build with `cd poc/frontend && npm run build`. SPA deep links fall back to
# index.html so /triage etc. don't 404 on refresh.
_dist = Path(__file__).parent.parent / "frontend" / "dist"


def _dist_file(path: str) -> Path:
    """The built file for a /v2/ path, else index.html. This route needs no login,
    so nothing outside dist may be served: `..` and absolute paths both escape a
    plain join."""
    root = _dist.resolve()
    try:
        candidate = (root / path).resolve()
        if candidate.is_relative_to(root) and candidate.is_file():
            return candidate
    except (OSError, ValueError):  # NUL byte, name too long
        pass
    return root / "index.html"


if _dist.is_dir():
    _assets = _dist / "assets"
    if _assets.is_dir():
        app.mount(
            "/v2/assets",
            StaticFiles(directory=str(_assets)),
            name="ui_assets",
        )

    @app.get("/", include_in_schema=False)
    async def _root_redirect():
        # Legacy "/" used to serve vanilla HTML; now redirect to the React app.
        from fastapi.responses import RedirectResponse
        return RedirectResponse(url="/v2/", status_code=307)

    # Accept HEAD as well — health probes, reverse proxies and curl -I expect it
    # and return 405 on a GET-only route, which broke a few real ops setups.
    @app.api_route("/v2", methods=["GET", "HEAD"], include_in_schema=False)
    async def _v2_root():
        return FileResponse(_dist / "index.html")

    @app.api_route("/v2/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def _v2_spa(path: str):
        return FileResponse(_dist_file(path))
