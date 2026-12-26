# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""一键在线更新（网关侧）：验签、版本规则、共享目录协议、发起 / 上传 / 检查。"""

import asyncio
import base64
import hashlib
import io
import json
import tarfile
import time
from datetime import datetime, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import api_errors, auth, auth_routes, session_auth, update_notes, upgrade
import license_helpers
from backend import license_state as ls
from backend.csrf import OriginCheckMiddleware

ADMIN_PW = "admin-pass-1"


@pytest.fixture
def key(tmp_path, monkeypatch):
    priv = Ed25519PrivateKey.generate()
    pem = priv.public_key().public_bytes(serialization.Encoding.PEM,
                                         serialization.PublicFormat.SubjectPublicKeyInfo)
    kd = tmp_path / "keys"
    kd.mkdir()
    (kd / "rst-zabbix-release-test.pem").write_bytes(pem)
    monkeypatch.setenv("RST_ZABBIX_RELEASE_KEYS_DIR", str(kd))
    return priv


def sign(priv, purpose: str, content: bytes) -> bytes:
    msg = upgrade.SIG_DOMAIN + b"\0" + purpose.encode() + b"\0" + hashlib.sha256(content).digest()
    return base64.b64encode(priv.sign(msg)) + b"\n"


def manifest(version="2.1.0", **over) -> bytes:
    m = {"schema": 1, "product": upgrade.PRODUCT, "version": version,
         "published_at": "2026-11-13T00:00:00Z", "notes_zh": "飞书登录", "notes_en": "Feishu sign-in",
         "packages": [{"kind": "server", "os": "linux", "arch": "amd64", "url": f"{version}/b.tar.gz",
                       "size": 10, "sha256": "a" * 64}], **over}
    return json.dumps(m).encode()


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    for k in ("RST_GATEWAY_SHARED_SECRET", "RST_ADMIN_TOKEN", "RST_SSO_ENABLED", "RST_LOGIN_ENABLED",
              "RST_ZABBIX_UPDATE_URL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("RST_USER_DB", str(tmp_path / "users.db"))
    monkeypatch.setenv("RST_TRUSTED_PROXIES", "testclient,127.0.0.1/8")
    monkeypatch.setenv("RST_AUDIT_ENABLED", "false")
    monkeypatch.setattr(session_auth, "PBKDF2_ITERATIONS", 1000)
    monkeypatch.setenv("RST_ADMIN_PASSWORD_HASH", session_auth.hash_password(ADMIN_PW))
    session_auth._reset_throttle_for_tests()
    license_helpers.enterprise(monkeypatch)
    monkeypatch.setattr(ls, "APP_VERSION", "2.0.4")
    ud = tmp_path / "updater"
    (ud / "spool" / "inbox").mkdir(parents=True)
    monkeypatch.setenv("RST_ZABBIX_UPDATER_DIR", str(ud))
    monkeypatch.setenv("RST_ZABBIX_HISTORY_DIR", str(tmp_path / "history"))
    monkeypatch.setattr(update_notes, "_bundled", [])
    monkeypatch.setitem(upgrade._state, "status", {})
    monkeypatch.setitem(upgrade._state, "manifest", None)
    monkeypatch.setitem(upgrade._state, "last_check", 0.0)
    return ud


def heartbeat(ud, job=None, age=0):
    hb = datetime.fromtimestamp(time.time() - age, timezone.utc).isoformat()
    (ud / "status.json").write_text(json.dumps({"updater_version": "1.0.0", "heartbeat_at": hb,
                                                 **({"job": job} if job else {})}))


@pytest.fixture
def client():
    app = FastAPI()
    app.add_middleware(auth.SharedSecretMiddleware)
    app.add_middleware(OriginCheckMiddleware)
    app.include_router(auth_routes.router)
    app.include_router(upgrade.router)
    api_errors.install(app)
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": "admin", "password": ADMIN_PW}).status_code == 200
    return c


def serve(monkeypatch, raw: bytes, sig: bytes | None, header: str | None = None) -> list[str]:
    """Fake update site: latest.json (with the optional signature header) + latest.json.sig.
    Returns the list of URLs requested."""
    import httpx

    calls: list[str] = []

    async def fake_fetch(client, url, limit):
        calls.append(url)
        if url.endswith(".sig"):
            if sig is None:
                raise upgrade.ReleaseError("fetch_failed", "GET .sig: HTTP 404")
            return sig, httpx.Headers()
        return raw, httpx.Headers({upgrade.SIG_HEADER: header} if header is not None else {})

    monkeypatch.setattr(upgrade, "_fetch", fake_fetch)
    return calls


def offer(priv, monkeypatch, version="2.1.0", **over):
    raw = manifest(version, **over)
    serve(monkeypatch, raw, sign(priv, "manifest", raw))
    return asyncio.run(upgrade.check())


# ───────────────────────────── 版本 / 验签 ─────────────────────────────

def test_version_rules_match_go():
    assert upgrade.newer("2.1.0", "2.0.4") and not upgrade.newer("2.0.4", "2.0.4")
    assert upgrade.compare("2.1.0-rc.1", "2.1.0") < 0
    assert upgrade.compare("2.1.0-rc.2", "2.1.0-rc.10") < 0
    assert upgrade.compare("2.1.0-1", "2.1.0-alpha") < 0
    assert not upgrade.is_release("2.1") and not upgrade.is_release("02.1.0")
    assert upgrade.parse_version("v2.1.0+build") == (2, 1, 0, ())


def test_manifest_signature(key):
    raw = manifest()
    assert upgrade.verify_manifest(raw, sign(key, "manifest", raw))["version"] == "2.1.0"
    with pytest.raises(upgrade.ReleaseError) as e:  # 文件签名不能冒充清单签名
        upgrade.verify_manifest(raw, sign(key, "file", raw))
    assert e.value.code == "signature_invalid"
    with pytest.raises(upgrade.ReleaseError):
        upgrade.verify_manifest(raw + b" ", sign(key, "manifest", raw))
    other = manifest(product="rst-index")
    with pytest.raises(upgrade.ReleaseError) as e:
        upgrade.verify_manifest(other, sign(key, "manifest", other))
    assert e.value.code == "manifest_invalid"


def test_no_keys(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_ZABBIX_RELEASE_KEYS_DIR", str(tmp_path))
    with pytest.raises(upgrade.ReleaseError) as e:
        upgrade.verify_digest("file", b"x" * 32, b"AAAA")
    assert e.value.code == "no_keys"


def test_shipped_public_key_loads():
    """仓库里随镜像发出去的公钥必须是能用的 Ed25519 公钥。"""
    from pathlib import Path

    keys = list((Path(upgrade.__file__).resolve().parent.parent / "keys").glob("rst-zabbix-release-*.pem"))
    if not keys:
        pytest.skip("release public key not generated yet")
    assert upgrade._load_keys()


# ───────────────────────────── 检查更新 ─────────────────────────────

def test_check_offers_newer_version(key, monkeypatch):
    st = offer(key, monkeypatch)
    assert st["update_available"] and st["latest"] == "2.1.0" and st["direct_upgrade"]
    # 旧清单没有 release_notes，用 notes_zh / notes_en。
    assert st["notes"]["versions"][0]["notes"] == "飞书登录"
    assert upgrade.status("en")["notes"]["versions"][0]["notes"] == "Feishu sign-in"


def test_check_keeps_last_good_result_on_failure(key, monkeypatch):
    offer(key, monkeypatch)

    serve(monkeypatch, b"garbage", b"garbage")
    st = asyncio.run(upgrade.check())
    assert st["error_code"] == "signature_invalid" and st["latest"] == "2.1.0"


def test_signature_header_means_one_request(key, monkeypatch):
    raw = manifest()
    calls = serve(monkeypatch, raw, sign(key, "manifest", raw),
                  header=sign(key, "manifest", raw).decode().strip())
    st = asyncio.run(upgrade.check())
    assert st["latest"] == "2.1.0" and not st["error_code"]
    assert len(calls) == 1 and not calls[0].endswith(".sig")


def test_no_header_falls_back_to_sig_file(key, monkeypatch):
    raw = manifest()
    calls = serve(monkeypatch, raw, sign(key, "manifest", raw))
    assert asyncio.run(upgrade.check())["latest"] == "2.1.0"
    assert len(calls) == 2 and calls[1].endswith(".sig")


def test_bad_header_falls_back_to_sig_file(key, monkeypatch):
    raw = manifest()
    stale = sign(key, "manifest", manifest("2.0.9")).decode().strip()  # 过期的元数据
    calls = serve(monkeypatch, raw, sign(key, "manifest", raw), header=stale)
    st = asyncio.run(upgrade.check())
    assert st["latest"] == "2.1.0" and not st["error_code"] and len(calls) == 2


def test_bad_header_and_bad_sig_is_an_error(key, monkeypatch):
    raw = manifest()
    bad = sign(key, "file", raw)  # 文件签名不能当清单签名
    serve(monkeypatch, raw, bad, header=bad.decode().strip())
    st = asyncio.run(upgrade.check())
    assert st["error_code"] == "signature_invalid" and not st["latest"]


def test_daily_check_interval():
    assert upgrade.CHECK_INTERVAL_S == 24 * 3600


def test_min_upgrade_from(key, monkeypatch):
    st = offer(key, monkeypatch, min_upgrade_from="2.0.5")
    assert st["update_available"] and not st["direct_upgrade"]


def test_disabled_url(monkeypatch):
    monkeypatch.setenv("RST_ZABBIX_UPDATE_URL", "")
    st = asyncio.run(upgrade.check())
    assert st["error_code"] == "disabled" and not st["enabled"]


def test_healthz_reports_version():
    from backend import main

    r = TestClient(main.app).get("/healthz")
    assert r.headers[upgrade.VERSION_HEADER] == str(ls.APP_VERSION)


# ───────────────────────────── 发起升级 ─────────────────────────────

def test_start_online_writes_request(client, env, key, monkeypatch):
    offer(key, monkeypatch)
    heartbeat(env)
    snap = client.get("/api/admin/upgrade").json()
    assert snap["configured"] and snap["updater"]["available"] and snap["online"]["version"] == "2.1.0"
    r = client.post("/api/admin/upgrade", json={"source": "online", "version": "2.1.0"})
    assert r.status_code == 202, r.text
    req = json.loads((env / "spool" / "request.json").read_text())
    assert req["version"] == "2.1.0" and req["requested_by"] == "admin" and len(req["id"]) == 24
    # 已有请求在排队
    assert client.post("/api/admin/upgrade", json={"source": "online", "version": "2.1.0"}).status_code == 409


def test_start_refused_when_updater_stale(client, env, key, monkeypatch):
    offer(key, monkeypatch)
    heartbeat(env, age=120)
    r = client.post("/api/admin/upgrade", json={"source": "online", "version": "2.1.0"})
    assert r.status_code == 409 and r.json()["code"] == "updater_not_running"


def test_start_refused_while_job_running(client, env, key, monkeypatch):
    offer(key, monkeypatch)
    heartbeat(env, job={"id": "a" * 24, "state": "running", "steps": []})
    r = client.post("/api/admin/upgrade", json={"source": "online", "version": "2.1.0"})
    assert r.json()["code"] == "upgrade_in_progress"


def test_start_refuses_unknown_or_not_direct(client, env, key, monkeypatch):
    heartbeat(env)
    assert client.post("/api/admin/upgrade", json={"source": "online", "version": "2.1.0"}).json()["code"] \
        == "upgrade_no_online_version"
    offer(key, monkeypatch, min_upgrade_from="2.0.9")
    assert client.post("/api/admin/upgrade", json={"source": "online", "version": "2.1.0"}).json()["code"] \
        == "upgrade_not_direct"


def test_admin_token_cannot_start(env, key, monkeypatch):
    monkeypatch.delenv("RST_ADMIN_PASSWORD_HASH")
    monkeypatch.setenv("RST_ADMIN_TOKEN", "tok")
    offer(key, monkeypatch)
    heartbeat(env)
    app = FastAPI()
    app.include_router(upgrade.router)
    api_errors.install(app)
    r = TestClient(app).post("/api/admin/upgrade", json={"source": "online", "version": "2.1.0"},
                             headers={"X-RST-Admin-Token": "tok"})
    assert r.status_code == 403 and r.json()["code"] == "upgrade_session_required"


def test_not_configured_without_shared_dir(client, monkeypatch, tmp_path):
    monkeypatch.setenv("RST_ZABBIX_UPDATER_DIR", str(tmp_path / "nope"))
    assert client.get("/api/admin/upgrade").json()["configured"] is False
    assert client.post("/api/admin/upgrade", json={"source": "online", "version": "2.1.0"}).json()["code"] \
        == "upgrade_not_configured"


# ───────────────────────────── 离线发布包 ─────────────────────────────

def bundle(version="2.1.0", changelog: str = "") -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        top = f"RST-AI-Copilot-for-Zabbix-{version}"
        files = [(f"{top}/docker-compose.prod.yml", b"services: {}\n"),
                 (f"{top}/RST-AI-Copilot-for-Zabbix-images-{version}.tar", b"img")]
        if changelog:  # after the images tar: tar order is not fixed
            files.append((f"{top}/CHANGELOG.md", changelog.encode()))
        for name, data in files:
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


def upload(client, pkg: bytes, sig: bytes):
    return client.post("/api/admin/upgrade/package", content=pkg,
                       headers={"X-Release-Signature": sig.decode().strip(),
                                "Content-Type": "application/octet-stream"})


def test_offline_upload_then_start(client, env, key):
    heartbeat(env)
    pkg = bundle()
    r = upload(client, pkg, sign(key, "file", pkg))
    assert r.status_code == 200, r.text
    assert r.json()["upload"]["version"] == "2.1.0"
    assert (env / "spool/inbox/package.tar.gz").read_bytes() == pkg
    assert client.post("/api/admin/upgrade", json={"source": "offline", "version": "2.1.0"}).status_code == 202
    # 任务排队时不能删包
    assert client.delete("/api/admin/upgrade/package").status_code == 409


def test_offline_upload_rejects_bad_signature_and_old_version(client, env, key):
    heartbeat(env)
    pkg = bundle()
    r = upload(client, pkg, sign(key, "manifest", pkg))
    assert r.json()["code"] == "upgrade_package_bad_signature"
    assert not (env / "spool/inbox/package.tar.gz").exists()
    old = bundle("2.0.3")
    r = upload(client, old, sign(key, "file", old))
    assert r.json()["code"] == "upgrade_not_newer"
    assert list((env / "spool/inbox").iterdir()) == []


def test_finished_job_audited_once(env, monkeypatch):
    calls = []
    monkeypatch.setattr(upgrade.audit, "fire_and_forget", lambda c: (calls.append(1), c.close()))
    heartbeat(env, job={"id": "b" * 24, "state": "succeeded", "from": "2.0.4", "to": "2.1.0", "steps": []})
    upgrade.audit_finished_job()
    upgrade.audit_finished_job()
    assert len(calls) == 1 and (env / "spool/audited").read_text() == "b" * 24


@pytest.mark.parametrize("offline,checks", [(True, 0), (False, 1)])
async def test_loop_leaves_offline_activated_installs_alone(monkeypatch, offline, checks):
    """An offline license means no outbound calls unless an administrator asks."""
    calls = []

    async def check():
        calls.append(1)

    sleeps = []

    async def sleep(_s):
        sleeps.append(1)
        if len(sleeps) > 1:  # start-up delay, one round, stop
            raise asyncio.CancelledError

    monkeypatch.setattr(upgrade, "check", check)
    monkeypatch.setattr(upgrade.asyncio, "sleep", sleep)
    monkeypatch.setattr(upgrade.release_store, "_offline_install", lambda: offline)
    with pytest.raises(asyncio.CancelledError):
        await upgrade._loop()
    assert len(calls) == checks


# ───────────────────────────── 更新说明和更新记录 ─────────────────────────────

CHANGELOG = """# Changelog

## [Unreleased]

## [2.4.0] - 2026-03-01

### 升级前请注意

先备份 <script>x</script>

### 新增

新功能

### Before you upgrade

Back up first

### New

A feature

## [2.3.0] - 2026-02-01

### 修复

只有中文

## [2.2.3] - 2026-01-01

### 安全

旧说明

### Security

old notes
"""


def note(version, zh="", en=""):
    return {"version": version, "published_at": "", "notes_zh": zh, "notes_en": en}


def write_history(tmp_path, *records):
    d = tmp_path / "history"
    d.mkdir(exist_ok=True)
    lines = [json.dumps({"id": f"r{i}", "source": "online", "state": "succeeded", "by": "admin", "error": "",
                         "started_at": "", "finished_at": "2026-01-01T00:00:00Z", "running": "", **r})
             for i, r in enumerate(records)]
    (d / "history.jsonl").write_text("\n".join(["not json", *lines]) + "\n", encoding="utf-8")


def test_changelog_split_by_language():
    es = update_notes.parse_changelog(CHANGELOG)
    assert [e["version"] for e in es] == ["2.4.0", "2.3.0", "2.2.3"]
    zh, en = update_notes.view(es, "zh"), update_notes.view(es, "en")
    assert zh["before"] == [{"version": "2.4.0", "notes": "先备份 <script>x</script>"}]
    assert en["before"] == [{"version": "2.4.0", "notes": "Back up first"}]
    assert en["versions"][0]["notes"] == "### New\n\nA feature"
    assert "新功能" in zh["versions"][0]["notes"] and "A feature" not in zh["versions"][0]["notes"]
    assert "只有中文" in en["versions"][1]["notes"]  # 缺一种语言时显示另一种
    assert "旧说明" in en["versions"][2]["notes"] and "old notes" in zh["versions"][2]["notes"]  # 混排的旧说明不拆


def test_shipped_changelog_parses(monkeypatch):
    monkeypatch.setattr(update_notes, "_bundled", None)
    es = update_notes.bundled()
    assert len(es) > 10 and all(e["notes_zh"] and e["published_at"] for e in es)


def test_online_notes_cover_every_skipped_version(key, monkeypatch):
    offer(key, monkeypatch, "2.2.0", release_notes=[note("2.2.0", "二", "two"), note("2.1.0", "一", "one"),
                                                    note("2.0.4", "旧"), {"version": "x"}, "junk"])
    assert [v["version"] for v in upgrade.status("en")["notes"]["versions"]] == ["2.2.0", "2.1.0"]
    assert upgrade.status("en")["notes"]["versions"][1]["notes"] == "one"


def test_offline_package_shows_its_notes_before_the_update(client, env, key):
    heartbeat(env)
    pkg = bundle("2.4.0", CHANGELOG)
    up = upload(client, pkg, sign(key, "file", pkg)).json()["upload"]
    assert [v["version"] for v in up["notes"]["versions"]] == ["2.4.0", "2.3.0", "2.2.3"]
    assert up["notes"]["before"][0]["version"] == "2.4.0" and "release_notes" not in up


def test_failed_update_keeps_the_notes_of_the_version_that_was_not_installed(client, env, key, tmp_path, monkeypatch):
    heartbeat(env)
    offer(key, monkeypatch, release_notes=[note("2.1.0", "新版说明")])
    assert client.post("/api/admin/upgrade", json={"source": "online", "version": "2.1.0"}).status_code == 202
    monkeypatch.setitem(upgrade._state, "manifest", None)  # 重启后，离线
    write_history(tmp_path, {"from": "2.0.4", "to": "2.1.0", "state": "rolled_back", "running": "2.0.4", "error": "e"})
    u = client.get("/api/admin/upgrade/history").json()["updates"][0]
    assert u["state"] == "rolled_back" and u["notes"]["versions"][0]["notes"] == "新版说明"


def test_history_shows_the_last_three_updates(client, tmp_path):
    write_history(tmp_path, *({"from": f"2.0.{i}", "to": f"2.0.{i + 1}"} for i in range(4)),
                  {"from": "../x", "to": "2.0.9"}, {"from": "2.0.4", "to": "2.0.5", "state": "weird"})
    h = client.get("/api/admin/upgrade/history").json()
    assert [u["to"] for u in h["updates"]] == ["2.0.4", "2.0.3", "2.0.2"] and h["versions"]["versions"] == []


def test_fresh_install_shows_recent_versions_and_no_notice(client, monkeypatch):
    monkeypatch.setattr(update_notes, "_bundled", [note(f"2.0.{i}", "n") for i in range(5, -1, -1)])
    h = client.get("/api/admin/upgrade/history").json()
    assert h["updates"] == [] and [v["version"] for v in h["versions"]["versions"]] == ["2.0.4", "2.0.3", "2.0.2"]
    assert client.get("/api/admin/upgrade/notice").json() == {"notice": None}


def test_notice_shown_until_any_admin_acknowledges(client, tmp_path, monkeypatch):
    monkeypatch.setattr(update_notes, "_bundled", [note("2.0.4", "四"), note("2.0.3", "三"), note("2.0.2", "二")])
    write_history(tmp_path, {"from": "2.0.2", "to": "2.0.4"},
                  {"from": "2.0.4", "to": "2.1.0", "state": "rolled_back"})
    n = client.get("/api/admin/upgrade/notice").json()["notice"]
    assert (n["from"], n["to"]) == ("2.0.2", "2.0.4") and [v["version"] for v in n["notes"]["versions"]] == ["2.0.4", "2.0.3"]
    client.post("/api/admin/upgrade/notice", json={"id": "another-update"})
    assert client.get("/api/admin/upgrade/notice").json()["notice"]["id"] == n["id"]
    client.post("/api/admin/upgrade/notice", json={"id": n["id"]})
    assert client.get("/api/admin/upgrade/notice").json() == {"notice": None}


def test_notice_after_the_first_update_by_an_older_updater(client, env, tmp_path):
    heartbeat(env, job={"id": "c" * 24, "state": "succeeded", "from": "2.0.3", "to": "2.0.4", "steps": []})
    assert client.get("/api/admin/upgrade/notice").json()["notice"]["from"] == "2.0.3"
    write_history(tmp_path, {"from": "2.0.4", "to": "2.0.3"})  # 手动退回旧版本：不提示
    assert client.get("/api/admin/upgrade/notice").json() == {"notice": None}
