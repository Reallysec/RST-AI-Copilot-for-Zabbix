# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from backend import inspection_endpoints as ie

@pytest.fixture
def client(tmp_path, monkeypatch):
    from cryptography.fernet import Fernet
    from backend.notify import secret_box
    monkeypatch.setenv("RST_INSPECTION_FILE", str(tmp_path / "insp.yml"))
    monkeypatch.setenv("RST_SECRET_KEY", Fernet.generate_key().decode())
    secret_box.reset_cache()
    app = FastAPI(); app.include_router(ie.router)
    yield TestClient(app)
    secret_box.reset_cache()

def test_get_config_masks_secret(client, monkeypatch):
    from backend.inspection import config as cfg
    c = cfg.load(); c["channels"] = [{"id": "f", "type": "feishu",
        "webhook_url": "https://x", "secret": "supersecret"}]
    cfg.save(c)
    r = client.get("/api/inspection/config")
    assert r.status_code == 200
    assert r.json()["channels"][0]["secret"] != "supersecret"

def test_post_config_reloads(client, monkeypatch):
    called = {}
    monkeypatch.setattr(ie.scheduler, "reload", lambda: called.setdefault("n", 1))
    from backend.inspection import config as cfg
    r = client.post("/api/inspection/config", json=cfg.load())
    assert r.status_code == 200 and called.get("n") == 1

def test_post_config_returns_400_for_channel_missing_id_with_masked_secret(client):
    """Verify that POST /config returns 400 when channel lacks 'id' but has masked secret."""
    body = {"checks": [], "templates": [], "channels": [
        {"type": "feishu", "webhook_url": "https://x", "secret": "***"}
    ]}
    r = client.post("/api/inspection/config", json=body)
    assert r.status_code == 400
    assert "id" in r.json()["detail"].lower()


def test_post_config_masked_secret_unknown_channel_returns_400(client):
    """M2: 掩码 secret 的 channel id 不在已存 config → 400（不静默清空）。"""
    body = {"checks": [], "templates": [], "channels": [
        {"id": "brand_new", "type": "feishu", "webhook_url": "https://open.feishu.cn/x", "secret": "abc***"}
    ]}
    r = client.post("/api/inspection/config", json=body)
    assert r.status_code == 400


def test_post_config_masked_secret_known_channel_preserves(client, monkeypatch):
    """M2: 已存 channel 提交掩码 secret → 保留原真实 secret（不清空、不覆盖）。"""
    monkeypatch.setattr(ie.scheduler, "reload", lambda: None)
    from backend.inspection import config as cfg
    c = cfg.load()
    c["channels"] = [{"id": "f1", "type": "feishu",
                      "webhook_url": "https://open.feishu.cn/x", "secret": "realsecret"}]
    cfg.save(c)
    # 前端拿到的是掩码值，原样回传
    masked = client.get("/api/inspection/config").json()["channels"][0]["secret"]
    body = {"checks": [], "templates": [], "channels": [
        {"id": "f1", "type": "feishu", "webhook_url": "https://open.feishu.cn/x", "secret": masked}
    ]}
    r = client.post("/api/inspection/config", json=body)
    assert r.status_code == 200
    assert cfg.load()["channels"][0]["secret"] == "realsecret"


def test_test_notify_resolves_masked_secret_and_reports_failure(client, monkeypatch):
    """The page echoes the masked secret back; the probe must sign with the
    saved one, and a failed send must come back as ok:false, not ok:true."""
    from backend.inspection import config as cfg
    from backend.notify import feishu
    from backend.notify.errors import ChannelError
    url = "https://open.feishu.cn/open-apis/bot/v2/hook/abc"
    c = cfg.load(); c["channels"] = [{"id": "f", "type": "feishu",
        "webhook_url": url, "secret": "supersecret"}]
    cfg.save(c)
    seen = {}

    async def fake_send(u, body, *, secret=None, **_):
        seen["secret"] = secret
        raise ChannelError("sign mismatch", retryable=False)

    monkeypatch.setattr(feishu, "send", fake_send)
    r = client.post("/api/inspection/test-notify",
                    json={"id": "f", "type": "feishu", "webhook_url": url, "secret": "su***"})
    assert seen["secret"] == "supersecret"
    assert r.status_code == 200 and r.json()["ok"] is False


LEGACY_URL = "https://open.feishu.cn/open-apis/bot/v2/hook/legacy-token-123"
LEGACY_SECRET = "legacy-sign-key"


def _write_legacy_yaml(path):
    """An inspection.yml from before 2.0.2: channel URL + secret in clear."""
    path.write_text(
        "checks: []\ntasks: []\nchannels:\n"
        f"- id: f1\n  type: feishu\n  webhook_url: {LEGACY_URL}\n  secret: {LEGACY_SECRET}\n"
        "timezone: UTC\n", encoding="utf-8")


def test_legacy_plaintext_channel_still_loads_and_sends(client, tmp_path, monkeypatch):
    import asyncio
    from backend.inspection import config as cfg, notify
    from backend.notify import feishu, outbox
    _write_legacy_yaml(tmp_path / "insp.yml")
    ch = cfg.load()["channels"][0]
    assert ch["webhook_url"] == LEGACY_URL and ch["secret"] == LEGACY_SECRET

    targets = []

    async def fake_dispatch(report, ts):
        targets.extend(ts)
        return len(ts)
    monkeypatch.setattr(outbox, "dispatch_inspection", fake_dispatch)
    asyncio.run(notify.dispatch(["f1"], cfg.load(), {"id": "r"}))
    assert targets[0]["webhook_url"] == LEGACY_URL and targets[0]["secret"] == LEGACY_SECRET

    seen = {}

    async def fake_send(u, body, *, secret=None, **_):
        seen.update(url=u, secret=secret)
    monkeypatch.setattr(feishu, "send", fake_send)
    # The page sends blanks (it never holds the stored values).
    r = client.post("/api/inspection/test-notify",
                    json={"id": "f1", "type": "feishu", "webhook_url": "", "secret": ""})
    assert r.json()["ok"] is True
    assert seen == {"url": LEGACY_URL, "secret": LEGACY_SECRET}


def test_any_save_seals_legacy_plaintext(client, tmp_path, monkeypatch):
    from backend.inspection import config as cfg
    monkeypatch.setattr(ie.scheduler, "reload", lambda: None)
    path = tmp_path / "insp.yml"
    _write_legacy_yaml(path)
    body = client.get("/api/inspection/config").json()
    body["timezone"] = "Asia/Shanghai"  # an unrelated edit
    assert client.post("/api/inspection/config", json=body).status_code == 200
    raw = path.read_text(encoding="utf-8")
    assert "legacy-token-123" not in raw and LEGACY_SECRET not in raw
    assert "webhook_url_enc" in raw and "secret_enc" in raw
    ch = cfg.load()["channels"][0]
    assert ch["webhook_url"] == LEGACY_URL and ch["secret"] == LEGACY_SECRET


def test_config_api_never_echoes_url_or_secret(client, tmp_path, monkeypatch):
    monkeypatch.setattr(ie.scheduler, "reload", lambda: None)
    _write_legacy_yaml(tmp_path / "insp.yml")
    r = client.get("/api/inspection/config")
    assert "legacy-token-123" not in r.text and LEGACY_SECRET not in r.text
    ch = r.json()["channels"][0]
    assert ch["webhook_host"] == "open.feishu.cn"
    assert ch["webhook_set"] is True and ch["secret_set"] is True
    r = client.post("/api/inspection/config", json=r.json())
    assert r.status_code == 200
    assert "legacy-token-123" not in r.text and LEGACY_SECRET not in r.text


def test_new_url_replaces_and_clear_secret_wipes(client, tmp_path, monkeypatch):
    from backend.inspection import config as cfg
    monkeypatch.setattr(ie.scheduler, "reload", lambda: None)
    _write_legacy_yaml(tmp_path / "insp.yml")
    body = client.get("/api/inspection/config").json()
    new_url = "https://open.feishu.cn/open-apis/bot/v2/hook/new"
    body["channels"][0].update(webhook_url=new_url, secret="", clear_secret=True)
    assert client.post("/api/inspection/config", json=body).status_code == 200
    ch = cfg.load()["channels"][0]
    assert ch["webhook_url"] == new_url and ch["secret"] == ""
