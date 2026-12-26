# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Delivery outbox: durable, retrying, deduped multi-channel delivery.

One SQLite row per (producer ref × target) in ``notify.db`` table ``deliveries``.
Producers (report scheduler, inspection, problem push, escalation) enqueue; a
single in-process worker claims due jobs, sends via ``channels.send``, and
retries with exponential backoff, dead-lettering after ``max_attempts``. Enqueue
is idempotent (INSERT OR IGNORE on a deterministic id) so a restart or
duplicate fire never double-delivers.

Claims and terminal writes are CAS-guarded by the row's ``version`` column, the
SQLite stand-in for the Elastic build's seq_no/primary_term.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import random
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any

from .. import output_lang
from ..api_errors import ApiError
from . import channels, config, payload as payload_mod, secret_box, store
# 派发走 channels；这里仍然导入飞书模块，便于测试通过 `outbox.feishu.send` 打桩。
from . import feishu  # noqa: F401
from .errors import ChannelError

logger = logging.getLogger("rst.notify.outbox")

MAX_ATTEMPTS = 6
_BASE_BACKOFF = 30.0   # seconds
_MAX_BACKOFF = 3600.0
_BATCH = 20
# How long a claim is honoured before another tick may take the job back.
# Longer than any plausible webhook round-trip, short enough that a restart
# during a send delays the card by seconds rather than losing it.
_CLAIM_LEASE_S = float(os.environ.get("RST_NOTIFY_CLAIM_LEASE_S", "").strip() or 120)

_task: asyncio.Task | None = None


def _interval() -> float:
    try:
        v = float(os.environ.get("RST_NOTIFY_WORKER_INTERVAL_SECONDS", "15"))
        return v if v >= 5 else 15.0
    except (TypeError, ValueError):
        return 15.0


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _backoff_seconds(attempts: int) -> float:
    # 30s, 60, 120, ... capped; +/-15% jitter so retries don't thundering-herd.
    raw = min(_BASE_BACKOFF * (2 ** max(0, attempts - 1)), _MAX_BACKOFF)
    # 真随机源。原来拿 time.time() 当伪随机：同一毫秒内算出的抖动完全相同，而
    # 「一批投递同时失败」正是抖动唯一要拆开的场景 —— 等于没有抖动。
    jitter = raw * random.uniform(-0.15, 0.15)
    return max(5.0, raw + jitter)


def _enqueue_sync(doc_id: str, document: dict[str, Any], now_ts: float) -> bool:
    conn = store.connect()
    try:
        cur = conn.execute(
            "INSERT OR IGNORE INTO deliveries (id, kind, ref, status, next_at, claimed_at, updated_at, version, doc) "
            "VALUES (?,?,?,?,?,NULL,?,0,?)",
            (doc_id, document["kind"], document["ref"], document["status"], now_ts, now_ts,
             json.dumps(document, ensure_ascii=False)),
        )
        conn.commit()
        return cur.rowcount == 1
    finally:
        conn.close()


async def enqueue(kind: str, ref: str, target: dict[str, Any], body: dict[str, Any]) -> bool:
    """Queue one delivery. id = ``{kind}:{ref}:{target_id}`` (idempotent). Stores
    the encrypted secret, never plaintext. Returns True if newly queued."""
    tid = target.get("id") or "?"
    doc_id = f"{kind}:{ref}:{tid}"
    now = _now()
    secret_enc = target.get("secret_enc") or (
        secret_box.encrypt(str(target["secret"])) if target.get("secret") else ""
    )
    document = {
        "kind": kind,
        "channel": (target.get("channel") or "feishu"),
        "ref": ref,
        "target_id": tid,
        "target_name": target.get("name"),
        # 投递记录只存密文：企业微信 / Slack / Teams 的鉴权就是 URL 里那个 key，
        # 而投递记录是要在界面上列出来的。
        "webhook_url_enc": secret_box.encrypt(str(target.get("webhook_url") or "")),
        "secret_enc": secret_enc,
        # 邮件目标没有 webhook，收件人跟着投递走 —— 之后改了目标的收件人，
        # 已经排队的那封仍按当初的名单发，跟 webhook_url 的语义一致。
        "recipients": target.get("recipients") or [],
        "body": body,
        "status": "queued",
        "attempts": 0,
        "max_attempts": MAX_ATTEMPTS,
        "next_attempt_at": now.isoformat(),
        "created_at": now.isoformat(),
        "updated_at": now.isoformat(),
        "last_error": "",
    }
    try:
        return await asyncio.to_thread(_enqueue_sync, doc_id, document, now.timestamp())
    except Exception as e:  # noqa: BLE001
        logger.warning("enqueue_failed", extra={"id": doc_id, "error": str(e)})
        return False


# ---- producer dispatch helpers ------------------------------------------

async def dispatch_report(report: dict[str, Any], boundary_key: str) -> int:
    """Render + enqueue a report to every target bound to its period."""
    period = report.get("period", "")
    targets = await config.targets_for_period(period)
    if not targets:
        return 0
    base_url = (os.environ.get("RST_PUBLIC_BASE_URL") or "").strip()
    ref = f"{period}-{boundary_key}"
    # 生产者只产一次中立事件；「长什么样」是渠道的事。
    event = payload_mod.from_report(report, base_url=base_url)
    n = 0
    for t in targets:
        body = channels.render(t.get("channel"), event)
        if await enqueue("report", ref, t, body):
            n += 1
    return n


def mask_alert_for_egress(alert: dict[str, Any]) -> dict[str, Any]:
    """Mask an alert for EXTERNAL delivery (Feishu / 邮件). The normalized alert carries
    its subject under a generic key (``subject_value``), so ``mask_doc`` can't
    classify it by its real field name — a plain username/hostname (not IP/email-
    shaped) would slip through unmasked. Re-mask the subject using its real field
    path (host.name / user.name / source.ip) as the key so the right category
    applies. Airgapped mode passes through (mask_doc is a no-op there)."""
    from ..field_masking import mask_doc
    safe = mask_doc(alert)
    sf = alert.get("subject_field")
    sv = alert.get("subject_value")
    if sf and sv:
        safe = {**safe, "subject_value": mask_doc({sf: sv}).get(sf, sv)}
    return safe


async def dispatch_alert(alert: dict[str, Any], ref: str) -> int:
    """Render + enqueue an alert to targets whose threshold it meets. 投递目标都在
    产品之外（飞书服务器、客户的邮件服务器），所以渲染前先按脱敏档处理主体值
    （cloud 遮 IP/主机名；airgapped 直通）。"""
    targets = await config.targets_for_alert(alert.get("severity", "info"))
    if not targets:
        return 0
    safe = mask_alert_for_egress(alert)
    base_url = (os.environ.get("RST_PUBLIC_BASE_URL") or "").strip()
    event = payload_mod.from_alert(safe, base_url=base_url)
    n = 0
    for t in targets:
        body = channels.render(t.get("channel"), event)
        if await enqueue("alert", ref, t, body):
            n += 1
    return n


async def dispatch_inspection(report: dict[str, Any], targets: list[dict[str, Any]]) -> int:
    """Render + enqueue an inspection report to the task's own targets (the task
    picks them explicitly; no period/threshold filter)."""
    if not targets:
        return 0
    base_url = (os.environ.get("RST_PUBLIC_BASE_URL") or "").strip()
    event = payload_mod.from_inspection(report, base_url=base_url)
    n = 0
    for t in targets:
        body = channels.render(t.get("channel"), event)
        if await enqueue("inspection", str(report.get("id") or "x"), t, body):
            n += 1
    return n


# ---- worker --------------------------------------------------------------

def _due_sync(now_ts: float, stale_before: float) -> list[dict[str, Any]]:
    conn = store.connect()
    try:
        # A `sending` row whose lease expired is due again: a job that was being
        # sent when the gateway went down (deploy, OOM, docker stop) would
        # otherwise stay `sending` forever.
        rows = conn.execute(
            "SELECT id, version, doc FROM deliveries WHERE "
            "(status IN ('queued','failed') AND next_at <= ?) "
            "OR (status = 'sending' AND (claimed_at IS NULL OR claimed_at < ?)) "
            "ORDER BY next_at ASC LIMIT ?",
            (now_ts, stale_before, _BATCH),
        ).fetchall()
    finally:
        conn.close()
    return [{"_id": r["id"], "_seq_no": int(r["version"]), "_source": json.loads(r["doc"])}
            for r in rows]


async def _due_jobs() -> list[dict[str, Any]]:
    now_ts = _now().timestamp()
    try:
        return await asyncio.to_thread(_due_sync, now_ts, now_ts - _CLAIM_LEASE_S)
    except Exception as e:  # noqa: BLE001 — DB unavailable → nothing due this tick
        logger.warning("due_jobs_failed", extra={"error": str(e)})
        return []


def _iso_ts(v: Any) -> float:
    try:
        return datetime.fromisoformat(str(v)).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _cas_write_sync(doc_id: str, src: dict[str, Any], version: int, *,
                    claimed_at: float | None) -> bool:
    """Write ``src`` iff the row is still at ``version`` (and bump it). → won?"""
    conn = store.connect()
    try:
        cur = conn.execute(
            "UPDATE deliveries SET status=?, next_at=?, claimed_at=?, updated_at=?, doc=?, "
            "version=version+1 WHERE id=? AND version=?",
            (src.get("status"), _iso_ts(src.get("next_attempt_at")), claimed_at,
             _now().timestamp(), json.dumps(src, ensure_ascii=False), doc_id, version),
        )
        conn.commit()
        return cur.rowcount == 1
    finally:
        conn.close()


async def _claim(hit: dict[str, Any]) -> bool:
    """Optimistically flip queued/failed → sending so only one worker sends it."""
    src = hit["_source"]
    src["status"] = "sending"
    # Lease stamp: lets a later tick reclaim the job if this process dies mid-send.
    now = _now()
    src["claimed_at"] = src["updated_at"] = now.isoformat()
    try:
        won = await asyncio.to_thread(_cas_write_sync, hit["_id"], src, hit["_seq_no"],
                                      claimed_at=now.timestamp())
    except Exception as e:  # noqa: BLE001
        logger.warning("claim_failed", extra={"id": hit["_id"], "error": str(e)})
        return False
    if won:
        # Carry the post-claim version forward so _finish writes under the same CAS.
        hit["_seq_no"] += 1
    return won


_URL_TAIL = re.compile(r"(https?://[^/\s]+)\S*")


def _scrub(text: object, limit: int = 200) -> str:
    """错误文本里的 webhook URL 要抹掉路径和查询串再落地。

    对飞书 / Slack / 企业微信来说，webhook 的路径本身就是凭据（所以 URL 是
    加密存的、不出接口）。而底层 httpx 的异常消息里常常带着完整 URL —— 那条
    error 不只进日志，还写进投递记录，再由 /api/notify/deliveries 回到界面上。
    留 scheme + 主机足够定位问题，后面那截不留。
    """
    return _URL_TAIL.sub(r"\1/…", str(text))[:limit]


def _error_pair(e: BaseException) -> dict[str, str]:
    """The error in both languages, so the list shows it in the viewer's language."""
    msg = e.args[0] if e.args else None
    zh, en = getattr(msg, "zh", None), getattr(msg, "en", None)
    if isinstance(zh, str) and isinstance(en, str):
        return {"error": _scrub(zh), "error_en": _scrub(en)}
    return {"error": _scrub(e), "error_en": ""}


async def _finish(doc_id: str, src: dict[str, Any], *, ok: bool, error: str = "",
                  error_en: str = "", retryable: bool = False,
                  seq_no: int | None = None) -> None:
    """Write the terminal state under the claim's CAS.

    A sender that overran its lease would otherwise come back — after another
    worker had already reclaimed and delivered the job — and stamp its stale
    snapshot on top (`sent` reverted to `failed`, the card sent twice). Losing
    the CAS means the job is no longer ours; the owner writes the real outcome.
    """
    now = _now()
    src["updated_at"] = now.isoformat()
    if ok:
        src["status"] = "sent"
        src["sent_at"] = now.isoformat()
        src["last_error"] = src["last_error_en"] = ""
    else:
        src["attempts"] = int(src.get("attempts", 0)) + 1
        src["last_error"] = error[:400]
        src["last_error_en"] = error_en[:400]
        if not retryable or src["attempts"] >= int(src.get("max_attempts", MAX_ATTEMPTS)):
            src["status"] = "dead"
        else:
            src["status"] = "failed"
            next_at = now.timestamp() + _backoff_seconds(src["attempts"])
            src["next_attempt_at"] = datetime.fromtimestamp(next_at, tz=timezone.utc).isoformat()
    if seq_no is None:
        logger.warning("finish_without_claim", extra={"id": doc_id})
        return
    try:
        won = await asyncio.to_thread(_cas_write_sync, doc_id, src, seq_no, claimed_at=None)
    except Exception as e:  # noqa: BLE001
        logger.warning("finish_write_failed", extra={"id": doc_id, "error": str(e)})
        return
    if not won:
        logger.warning("finish_lost_claim", extra={"id": doc_id, "would_be": src.get("status")})


async def _deliver(hit: dict[str, Any]) -> None:
    doc_id = hit["_id"]
    src = hit["_source"]
    # Version stamped by our own claim — every terminal write below is guarded
    # by it, so a sender that lost its lease cannot clobber the new owner.
    ver = {"seq_no": hit.get("_seq_no")}
    secret = secret_box.decrypt(src.get("secret_enc", ""))
    url = secret_box.decrypt(src.get("webhook_url_enc", "")) or src.get("webhook_url") or ""
    try:
        await channels.send(
            src.get("channel"), {**src, "secret": secret, "webhook_url": url}, src["body"]
        )
        await _finish(doc_id, src, ok=True, **ver)
        logger.info("delivery_sent", extra={"id": doc_id, "channel": src.get("channel")})
    except ChannelError as e:
        await _finish(doc_id, src, ok=False, **_error_pair(e), retryable=e.retryable, **ver)
        logger.warning("delivery_failed",
                       extra={"id": doc_id, "retryable": e.retryable, "error": _scrub(e)})
    except ApiError as e:
        # 渠道校验（webhook_url 为空、必须 https…）是配置错误，重试多少次都一样。
        await _finish(doc_id, src, ok=False, **_error_pair(e), retryable=False, **ver)
        logger.warning("delivery_rejected",
                       extra={"id": doc_id, "channel": src.get("channel"), "error": _scrub(e)})
    except Exception as e:  # noqa: BLE001 — unexpected → retry
        await _finish(doc_id, src, ok=False, **_error_pair(e), retryable=True, **ver)
        logger.exception("delivery_error", extra={"id": doc_id})
    except BaseException:
        # Shutdown cancels this task mid-send (CancelledError is a BaseException).
        # Release the claim so the next tick picks it up promptly, then propagate.
        with contextlib.suppress(Exception):
            await _finish(doc_id, src, ok=False, error="gateway shutdown mid-send",
                          retryable=True, **ver)
        raise


async def tick() -> int:
    """One worker pass: claim + deliver all due jobs. Returns count attempted."""
    delivered = 0
    for hit in await _due_jobs():
        if await _claim(hit):
            await _deliver(hit)
            delivered += 1
    return delivered


_HIDDEN = ("body", "secret_enc", "webhook_url_enc", "webhook_url")


def _list_sync(kind: str | None, status: str | None, ref: str | None,
               limit: int) -> list[sqlite3.Row]:
    where, args = [], []
    for col, val in (("kind", kind), ("status", status), ("ref", ref)):
        if val:
            where.append(f"{col} = ?")
            args.append(val)
    sql = "SELECT id, doc FROM deliveries"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY updated_at DESC LIMIT ?"
    conn = store.connect()
    try:
        return conn.execute(sql, (*args, max(1, min(limit, 200)))).fetchall()
    finally:
        conn.close()


async def list_deliveries(kind: str | None = None, status: str | None = None,
                          ref: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    try:
        rows = await asyncio.to_thread(_list_sync, kind, status, ref, limit)
    except Exception:  # noqa: BLE001
        return []
    en = output_lang.current() == "en"
    out = []
    for r in rows:
        d = {k: v for k, v in json.loads(r["doc"]).items() if k not in _HIDDEN}
        d["id"] = r["id"]  # 界面上的「重投」按它定位
        err_en = d.pop("last_error_en", "")
        if en and err_en:   # 按查看者的语言显示；老记录没有英文，照旧
            d["last_error"] = err_en
        out.append(d)
    return out


def _requeue_sync(doc_id: str) -> bool:
    conn = store.connect()
    try:
        row = conn.execute("SELECT version, doc FROM deliveries WHERE id=?", (doc_id,)).fetchone()
    finally:
        conn.close()
    if row is None:
        return False
    src = json.loads(row["doc"])
    if src.get("status") in ("queued", "sending"):
        return False
    now = _now().isoformat()
    src.update({"status": "queued", "attempts": 0, "last_error": "", "last_error_en": "",
                "next_attempt_at": now, "updated_at": now})
    return _cas_write_sync(doc_id, src, int(row["version"]), claimed_at=None)


async def requeue(doc_id: str) -> bool:
    """把一条投递重新排进队列 —— 界面上「重投」按的就是它。

    死信是这个功能存在的理由：webhook 被撤销、SMTP 密码改了、群解散了，修好之后
    那几条已经躺进死信的报告不该只能靠客户自己去补。attempts 归零，退避重新起算。

    只接受终态（dead / failed / sent）。`queued` / `sending` 不动 —— 后者正被某个
    worker 持有，改它等于抢租约。
    """
    try:
        ok = await asyncio.to_thread(_requeue_sync, doc_id)
    except Exception as e:  # noqa: BLE001
        logger.warning("requeue_failed", extra={"id": doc_id, "error": str(e)})
        return False
    if ok:
        logger.info("delivery_requeued", extra={"id": doc_id})
    return ok


async def _loop() -> None:
    logger.info("notify_worker_started", extra={"interval_s": _interval()})
    while True:
        try:
            await tick()
            await asyncio.sleep(_interval())
        except asyncio.CancelledError:
            break
        except Exception:  # noqa: BLE001
            logger.exception("notify_worker_loop_error")
            await asyncio.sleep(_interval())


def start() -> None:
    global _task
    if _task is None or _task.done():
        _task = asyncio.create_task(_loop())


async def stop() -> None:
    global _task
    if _task and not _task.done():
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
    _task = None
