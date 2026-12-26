# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""notify on SQLite: config CAS, outbox state machine, inspection bridge, routes.

Real SQLite in tmp_path; only the channel send is stubbed (no network).
"""
from __future__ import annotations

import asyncio
import json

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.notify import config as ncfg
from backend.notify import outbox, secret_box, store
from backend.notify.errors import ChannelError

FEISHU = "https://open.feishu.cn/open-apis/bot/v2/hook/abc"
WECOM = "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=k1"


@pytest.fixture(autouse=True)
def _db(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_NOTIFY_DB", str(tmp_path / "notify.db"))
    monkeypatch.setenv("RST_SECRET_KEY", Fernet.generate_key().decode())
    secret_box.reset_cache()
    yield
    secret_box.reset_cache()


@pytest.fixture
def sent(monkeypatch):
    """Capture channel sends; set ``sent.fail`` to an exception to fail them."""
    class Box(list):
        fail: BaseException | None = None

    box = Box()

    async def fake_send(kind, target, body):
        if box.fail:
            raise box.fail
        box.append((kind, target, body))

    monkeypatch.setattr(outbox.channels, "send", fake_send)
    return box


def run(coro):
    return asyncio.run(coro)


def _rows():
    conn = store.connect()
    try:
        return {r["id"]: {**json.loads(r["doc"]), "_version": r["version"]}
                for r in conn.execute("SELECT id, version, doc FROM deliveries")}
    finally:
        conn.close()


# ---- config ---------------------------------------------------------------

def test_config_round_trip_and_redaction():
    run(ncfg.upsert_target({"channel": "wecom", "name": "值班群", "webhook_url": WECOM,
                            "periods": ["daily"]}))
    cfg = run(ncfg.get_config())
    (t,) = cfg["targets"]
    assert "webhook_url" not in t and t["webhook_set"] and t["webhook_host"] == "qyapi.weixin.qq.com"
    # nothing plaintext on disk
    conn = store.connect()
    raw = conn.execute("SELECT doc FROM notify_config").fetchone()["doc"]
    conn.close()
    assert "key=k1" not in raw
    assert run(ncfg.get_target_raw(t["id"]))["webhook_url"] == WECOM


def _raw_doc() -> str:
    conn = store.connect()
    try:
        return conn.execute("SELECT doc FROM notify_config").fetchone()["doc"]
    finally:
        conn.close()


def test_legacy_plaintext_urls_are_sealed_on_the_next_save():
    """Targets stored before URLs were encrypted keep delivering after the
    upgrade, and the next config save (of anything) encrypts them."""
    slack = "https://hooks.slack.com/services/T0/B0/legacy-secret"
    legacy = [
        {"id": "w", "channel": "wecom", "name": "老企业微信", "webhook_url": WECOM,
         "periods": ["daily"], "enabled": True, "alert_severity_threshold": "high"},
        {"id": "s", "channel": "slack", "name": "老 Slack", "webhook_url": slack,
         "periods": ["daily"], "enabled": True, "alert_severity_threshold": "high"},
    ]
    ncfg._write_sync({"targets": [dict(t) for t in legacy]}, None)  # as an old gateway wrote it
    assert "key=k1" in _raw_doc()

    # Readable before any save: delivery, redacted UI, period/alert lookups.
    assert run(ncfg.get_target_raw("w"))["webhook_url"] == WECOM
    ui = run(ncfg.get_config())["targets"]
    assert all("webhook_url" not in t and t["webhook_set"] for t in ui)
    assert {t["webhook_host"] for t in ui} == {"qyapi.weixin.qq.com", "hooks.slack.com"}
    assert {t["webhook_url"] for t in run(ncfg.targets_for_period("daily"))} == {WECOM, slack}

    run(ncfg.save_schedule({"periods": ["daily"], "hour": 8}))  # unrelated save
    raw = _raw_doc()
    assert "key=k1" not in raw and "legacy-secret" not in raw
    assert run(ncfg.get_target_raw("w"))["webhook_url"] == WECOM
    assert run(ncfg.get_target_raw("s"))["webhook_url"] == slack


def test_config_write_is_cas_guarded():
    run(ncfg.save_schedule({"periods": ["daily"], "hour": 8}))
    cfg, version, _ = run(ncfg._read_doc())
    run(ncfg.save_schedule({"periods": ["weekly"], "hour": 9}))  # someone else saves
    with pytest.raises(ncfg.ConfigConflict):
        run(ncfg._write_doc(cfg, version))
    assert run(ncfg.get_config())["schedule"]["periods"] == ["weekly"]


def test_delete_target():
    cfg = run(ncfg.upsert_target({"channel": "feishu", "name": "a", "webhook_url": FEISHU}))
    tid = cfg["targets"][0]["id"]
    assert run(ncfg.delete_target(tid)) is True
    assert run(ncfg.delete_target(tid)) is False


# ---- outbox ---------------------------------------------------------------

def _target(**kw):
    return {"id": "t1", "channel": "feishu", "name": "群", "webhook_url": FEISHU, "secret": "s", **kw}


def test_enqueue_is_idempotent_and_stores_no_plaintext():
    assert run(outbox.enqueue("alert", "r1", _target(), {"x": 1})) is True
    assert run(outbox.enqueue("alert", "r1", _target(), {"x": 1})) is False
    (row,) = _rows().values()
    assert FEISHU not in json.dumps(row) and '"secret": "s"' not in json.dumps(row)
    assert secret_box.decrypt(row["secret_enc"]) == "s"


def test_tick_delivers_with_decrypted_credentials(sent):
    run(outbox.enqueue("alert", "r1", _target(), {"x": 1}))
    assert run(outbox.tick()) == 1
    (kind, target, body), = sent
    assert kind == "feishu" and target["webhook_url"] == FEISHU and target["secret"] == "s"
    assert _rows()["alert:r1:t1"]["status"] == "sent"
    assert run(outbox.tick()) == 0  # nothing left due


def test_retryable_failure_backs_off_then_dead_letters(sent):
    sent.fail = ChannelError("飞书 HTTP 503", retryable=True)
    run(outbox.enqueue("alert", "r1", _target(), {}))
    run(outbox.tick())
    row = _rows()["alert:r1:t1"]
    assert row["status"] == "failed" and row["attempts"] == 1
    assert run(outbox.tick()) == 0  # backoff: not due yet
    sent.fail = ChannelError("sign mismatch", retryable=False)
    conn = store.connect()
    conn.execute("UPDATE deliveries SET next_at = 0")
    conn.commit()
    conn.close()
    run(outbox.tick())
    assert _rows()["alert:r1:t1"]["status"] == "dead"


def test_validation_error_is_final(monkeypatch):
    # real channels.send → feishu.validate_webhook_url rejects the host
    run(outbox.enqueue("alert", "r1", _target(webhook_url="https://evil.example/x"), {}))
    run(outbox.tick())
    assert _rows()["alert:r1:t1"]["status"] == "dead"


def test_expired_lease_is_reclaimed(sent, monkeypatch):
    run(outbox.enqueue("alert", "r1", _target(), {}))
    (hit,) = run(outbox._due_jobs())
    assert run(outbox._claim(hit)) is True  # worker dies here, row stays `sending`
    assert run(outbox._due_jobs()) == []    # lease still held
    monkeypatch.setattr(outbox, "_CLAIM_LEASE_S", -1.0)
    assert run(outbox.tick()) == 1
    assert _rows()["alert:r1:t1"]["status"] == "sent"


def test_stale_sender_cannot_overwrite_new_owner(sent):
    run(outbox.enqueue("alert", "r1", _target(), {}))
    (stale,) = run(outbox._due_jobs())
    (fresh,) = run(outbox._due_jobs())
    assert run(outbox._claim(fresh)) is True
    assert run(outbox._claim(stale)) is False  # lost the CAS race
    run(outbox._finish(fresh["_id"], fresh["_source"], ok=True, seq_no=fresh["_seq_no"]))
    # stale worker finishing with an old version must not revert `sent`
    run(outbox._finish(stale["_id"], dict(stale["_source"]), ok=False, error="late",
                       retryable=True, seq_no=stale["_seq_no"]))
    assert _rows()["alert:r1:t1"]["status"] == "sent"


def test_requeue_and_list_hide_secrets(sent):
    sent.fail = ChannelError("x", retryable=False)
    run(outbox.enqueue("alert", "r1", _target(), {"card": 1}))
    run(outbox.tick())
    (d,) = run(outbox.list_deliveries())
    assert d["id"] == "alert:r1:t1" and d["status"] == "dead"
    assert not {"body", "secret_enc", "webhook_url_enc"} & d.keys()
    assert run(outbox.requeue("alert:r1:t1")) is True
    assert run(outbox.requeue("alert:r1:t1")) is False  # already queued
    sent.fail = None
    run(outbox.tick())
    assert run(outbox.list_deliveries(status="sent"))[0]["attempts"] == 0


def test_dispatch_alert_respects_threshold(sent):
    run(ncfg.upsert_target({"channel": "feishu", "name": "hi", "webhook_url": FEISHU,
                            "alert_severity_threshold": "high"}))
    assert run(outbox.dispatch_alert({"severity": "medium", "rule_name": "x"}, "a")) == 0
    assert run(outbox.dispatch_alert({"severity": "critical", "rule_name": "x"}, "b")) == 1


# ---- inspection bridge -----------------------------------------------------

def test_inspection_dispatch_inline_and_notify_target(sent):
    from backend.inspection import notify as insp

    cfg = run(ncfg.upsert_target({"channel": "wecom", "name": "企微", "webhook_url": WECOM}))
    tid = cfg["targets"][0]["id"]
    config = {"channels": [{"id": "legacy", "type": "feishu", "webhook_url": FEISHU, "secret": "z"}]}
    report = {"id": "rep1", "task_name": "每日巡检", "status": "fail", "findings_count": 2,
              "summary": "CPU 高"}
    assert run(insp.dispatch(["legacy", tid, "missing"], config, report)) == 2
    run(outbox.tick())
    kinds = sorted(k for k, _, _ in sent)
    assert kinds == ["feishu", "wecom"]
    feishu_body = next(b for k, _, b in sent if k == "feishu")
    assert feishu_body["card"]["header"]["template"] == "red"
    assert next(t for k, t, _ in sent if k == "feishu")["secret"] == "z"


# ---- routes ---------------------------------------------------------------

@pytest.fixture
def client(monkeypatch):
    import backend.notify_routes as routes

    app = FastAPI()
    app.include_router(routes.router)
    with TestClient(app) as c:  # lifespan starts/stops the worker
        yield c


def test_routes_target_crud_and_escalate(client, sent):
    r = client.post("/api/notify/targets", json={"channel": "feishu", "name": "值班",
                                                 "webhook_url": FEISHU,
                                                 "alert_severity_threshold": "high"})
    assert r.status_code == 200, r.text
    assert {c["kind"] for c in client.get("/api/notify/config").json()["channels"]} >= {"email", "slack"}
    r = client.post("/api/triage/escalate", json={"cluster": {
        "cluster_id": "c1", "rule_id": "Interface Gi0/1 down", "subject_field": "host",
        "subject_value": "core-sw-01", "severity": "high", "count": 3, "priority_rank": 1}})
    assert r.json() == {"dispatched": 1}
    assert client.post("/api/triage/escalate", json={}).status_code == 400
    r = client.post("/api/investigate-alert/notify", json={"investigation": {
        "severity": "critical", "alert_type": "链路中断", "summary": "上联口 down",
        "affected_assets": [{"type": "host", "id": "core-sw-01"}],
        "recommended_actions": ["检查光模块"]}})
    assert r.json() == {"dispatched": 1}
    assert len(client.get("/api/notify/deliveries").json()["deliveries"]) == 2
    tid = client.get("/api/notify/config").json()["targets"][0]["id"]
    assert client.delete(f"/api/notify/targets/{tid}").status_code == 200
    assert client.delete(f"/api/notify/targets/{tid}").status_code == 404


def test_route_target_test_reports_channel_error(client, sent):
    tid = client.post("/api/notify/targets", json={"channel": "feishu", "name": "a",
                                                   "webhook_url": FEISHU}).json()["targets"][0]["id"]
    sent.fail = ChannelError("飞书 code=19024", retryable=False)
    assert client.post(f"/api/notify/targets/{tid}/test").json() == {"ok": False, "error": "飞书 code=19024"}


def test_route_writes_need_admin(client, monkeypatch):
    monkeypatch.setenv("RST_ADMIN_TOKEN", "tok")
    monkeypatch.delenv("RST_GATEWAY_SHARED_SECRET", raising=False)
    monkeypatch.delenv("RST_SSO_ENABLED", raising=False)
    r = client.put("/api/notify/smtp", json={"host": "evil", "from_addr": "a@b.co"})
    assert r.status_code == 403
    assert client.get("/api/notify/config").status_code == 200


def test_report_to_feishu_without_config_degrades(client, monkeypatch):
    monkeypatch.delenv("RST_FEISHU_APP_ID", raising=False)
    monkeypatch.setattr("backend.notify_routes.require_feature", lambda f: None)  # licensed
    r = client.post("/api/report/to-feishu", json={"title": "t", "markdown": "# x"}).json()
    assert r["doc_url"] is None and r["dispatched"] == 0 and len(r["errors"]) == 2


def test_push_routes_reject_text_plain_body(client, sent):
    # Cross-site form posts can send text/plain without a CORS preflight; the
    # push routes must not parse that as JSON.
    client.post("/api/notify/targets", json={"channel": "feishu", "name": "a", "webhook_url": FEISHU})
    raw = '{"cluster": {"cluster_id": "c1", "severity": "critical", "count": 1}}'
    r = client.post("/api/triage/escalate", content=raw, headers={"content-type": "text/plain"})
    assert r.status_code == 400
    assert client.get("/api/notify/deliveries").json()["deliveries"] == []
