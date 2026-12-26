# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""一键在线更新 —— 网关这一侧。协议见 updater/PROTOCOL.md。

两个进程通过宿主机上的一个目录协作，网关容器永远不需要 Docker socket：

  - 网关（本模块，在容器里）定期拉取并验签发布清单 latest.json，界面上点「立即更新」
    时往共享目录写 spool/request.json；离线更新时把上传的发布包写进 spool/inbox/；
  - 升级助手 rst-zabbix-updater（宿主机上的 root systemd 服务，updater/ 下的 Go 程序）
    取走请求，用内置公钥把每个文件重新验一遍，备份状态卷、载入新镜像、切换版本、
    按版本号做健康检查，失败就回滚。进度写在共享目录的 status.json 里，由这里转给界面。

升级助手只信请求里的「要做什么」：版本必须比当前新，每个镜像 / 发布包都要有有效的
发布签名。这里的验签是给界面早点报错用的，不是安全边界。

签名：Ed25519 分离签名（`<文件>.sig`，一行 base64），签的是
``"rst-ai-copilot-for-zabbix-release-v1" \\0 purpose \\0 SHA256(内容)``，purpose 为
``file`` 或 ``manifest``，所以文件签名不能冒充清单签名。公钥在 keys/rst-zabbix-release-*.pem。

检查更新每 24 小时一次，默认取公开仓最新 GitHub Release 上的 latest.json 和 latest.json.sig。
更新站把签名放在 COS 元数据响应头里（SIG_HEADER），验得过就省掉第二个请求。

  GET    /api/admin/update            检查结果（不联网）
  POST   /api/admin/update/check      立即检查（30 秒内最多一次）
  GET    /api/admin/upgrade           升级助手状态 + 当前 / 上次任务
  POST   /api/admin/upgrade           发起升级 {source: online|offline, version}
  GET    /api/admin/upgrade/history   更新记录（最近三次；没有就给最近三个版本的说明）
  GET    /api/admin/upgrade/notice    更新后给管理员看一次的提示
  POST   /api/admin/upgrade/notice    「知道了」：所有管理员都不再显示
  POST   /api/admin/upgrade/package   上传离线发布包（请求体 = 发布包，签名在 X-Release-Signature 头）
  DELETE /api/admin/upgrade/package   删除已上传的离线包

发起升级只认登录会话：运维令牌能调别的管理接口，但不能替人按下
「替换整个系统」这个按钮 —— 审计里要落到一个具体的人。
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
import logging
import os
import re
import secrets
import tarfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

from . import audit
from . import license_state as ls
from . import release_store
from . import update_notes, user_db
from .api_errors import ApiError
from .auth import current_user
from .permissions import require

logger = logging.getLogger("rst.upgrade")
router = APIRouter()

PRODUCT = "rst-ai-copilot-for-zabbix"
SIG_DOMAIN = b"rst-ai-copilot-for-zabbix-release-v1"
PURPOSE_FILE = "file"
PURPOSE_MANIFEST = "manifest"
MANIFEST_SCHEMA = 1
MAX_MANIFEST_SIZE = 1 << 20
MAX_SIGNATURE_SIZE = 1 << 10
MAX_PACKAGE_SIZE = 8 << 30
#: 与 updater/internal/release/checker.go 的 DefaultUpdateURL 一致。连不上 GitHub 的主机
#: 在 .env 里用 RST_ZABBIX_UPDATE_URL 指到更新站或内网镜像。
DEFAULT_UPDATE_URL = "https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/releases/latest/download/latest.json"
#: 健康检查头：升级助手靠它分辨「新版本已经起来」还是「旧容器还没退」。
VERSION_HEADER = "X-RST-Zabbix-Version"
BUNDLE_PREFIX = "RST-AI-Copilot-for-Zabbix"

CHECK_DELAY_S = 30
CHECK_INTERVAL_S = 24 * 3600
MIN_FORCE_INTERVAL_S = 30
HEARTBEAT_STALE_S = 30

# 共享目录里的文件（与 updater/internal/upgrade/protocol.go 一致）。
STATUS_FILE = "status.json"
REQUEST_FILE = "spool/request.json"
INBOX_DIR = "spool/inbox"
PACKAGE_FILE = "spool/inbox/package.tar.gz"
SIG_FILE = "spool/inbox/package.tar.gz.sig"
UPLOAD_INFO = "spool/inbox/package.json"
AUDITED_FILE = "spool/audited"
MAX_STATUS_SIZE = 256 << 10

_KEYS_DIR = Path(__file__).resolve().parent.parent / "keys"


# ─────────────────────────────── 版本 ───────────────────────────────

_PRE_ID = re.compile(r"^[0-9A-Za-z-]+$")


def parse_version(s: str) -> tuple[int, int, int, tuple[str, ...]] | None:
    """MAJOR.MINOR.PATCH[-pre][+build]，与 Go 侧 ParseVersion 同一套规则；不合法返回 None。"""
    s = (s or "").strip()
    s = s[1:] if s.startswith("v") else s
    s = s.split("+", 1)[0]
    core, sep, pre = s.partition("-")
    parts = core.split(".")
    if len(parts) != 3:
        return None
    nums = []
    for p in parts:
        if not p.isdigit() or (len(p) > 1 and p[0] == "0"):
            return None
        nums.append(int(p))
    pres: tuple[str, ...] = ()
    if sep:
        ids = pre.split(".")
        if not pre or any(not i or not _PRE_ID.match(i) for i in ids):
            return None
        pres = tuple(ids)
    return nums[0], nums[1], nums[2], pres


def _cmp_pre(a: tuple[str, ...], b: tuple[str, ...]) -> int:
    if not a and not b:
        return 0
    if not a:
        return 1
    if not b:
        return -1
    for x, y in zip(a, b):
        xn, yn = x.isdigit(), y.isdigit()
        if xn and yn:
            if int(x) != int(y):
                return -1 if int(x) < int(y) else 1
        elif xn:
            return -1
        elif yn:
            return 1
        elif x != y:
            return -1 if x < y else 1
    return (len(a) > len(b)) - (len(a) < len(b))


def compare(a: str, b: str) -> int:
    va, vb = parse_version(a), parse_version(b)
    if va is None and vb is None:
        return 0
    if va is None:
        return -1
    if vb is None:
        return 1
    if va[:3] != vb[:3]:
        return -1 if va[:3] < vb[:3] else 1
    return _cmp_pre(va[3], vb[3])


def is_release(s: str) -> bool:
    return parse_version(s) is not None


def newer(candidate: str, current: str) -> bool:
    return is_release(candidate) and compare(candidate, current) > 0


def current_version() -> str:
    return str(ls.APP_VERSION or "")


# ─────────────────────────────── 验签 ───────────────────────────────

class ReleaseError(Exception):
    def __init__(self, code: str, msg: str) -> None:
        super().__init__(msg)
        self.code = code


def _load_keys() -> list[Ed25519PublicKey]:
    keys: list[Ed25519PublicKey] = []
    d = Path(os.environ.get("RST_ZABBIX_RELEASE_KEYS_DIR") or _KEYS_DIR)
    for p in sorted(d.glob("rst-zabbix-release-*.pem")):
        try:
            k = load_pem_public_key(p.read_bytes())
        except ValueError:
            logger.warning("release_key_unreadable", extra={"file": p.name})
            continue
        if isinstance(k, Ed25519PublicKey):
            keys.append(k)
    return keys


def _signed_message(purpose: str, digest: bytes) -> bytes:
    return SIG_DOMAIN + b"\0" + purpose.encode() + b"\0" + digest


def verify_digest(purpose: str, digest: bytes, encoded_sig: bytes) -> None:
    keys = _load_keys()
    if not keys:
        raise ReleaseError("no_keys", "no release public key embedded in this build")
    raw = encoded_sig.strip()
    if len(raw) > 200:
        raise ReleaseError("signature_invalid", "signature too long")
    try:
        sig = base64.b64decode(raw, validate=True)
    except ValueError as e:
        raise ReleaseError("signature_invalid", "signature is not base64") from e
    if len(sig) != 64:
        raise ReleaseError("signature_invalid", f"signature has {len(sig)} bytes, want 64")
    msg = _signed_message(purpose, digest)
    for k in keys:
        try:
            k.verify(sig, msg)
            return
        except InvalidSignature:
            continue
    raise ReleaseError("signature_invalid", "release signature is invalid")


_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")


def parse_manifest(raw: bytes) -> dict[str, Any]:
    if len(raw) > MAX_MANIFEST_SIZE:
        raise ReleaseError("manifest_invalid", "manifest too large")
    try:
        m = json.loads(raw)
    except ValueError as e:
        raise ReleaseError("manifest_invalid", "manifest is not valid JSON") from e
    if not isinstance(m, dict) or m.get("schema") != MANIFEST_SCHEMA:
        raise ReleaseError("manifest_invalid", "unsupported manifest schema")
    if m.get("product") != PRODUCT:
        raise ReleaseError("manifest_invalid", f"manifest is for product {m.get('product')!r}")
    if not is_release(str(m.get("version") or "")):
        raise ReleaseError("manifest_invalid", "manifest version is not semver")
    mu = m.get("min_upgrade_from") or ""
    if mu and not is_release(str(mu)):
        raise ReleaseError("manifest_invalid", "min_upgrade_from is not semver")
    pkgs = m.get("packages") or []
    if not isinstance(pkgs, list) or len(pkgs) > 64:
        raise ReleaseError("manifest_invalid", "bad packages")
    for p in pkgs:
        if not isinstance(p, dict) or not _SHA256_HEX.match(str(p.get("sha256") or "")):
            raise ReleaseError("manifest_invalid", "bad package entry")
    return m


def verify_manifest(raw: bytes, encoded_sig: bytes) -> dict[str, Any]:
    verify_digest(PURPOSE_MANIFEST, hashlib.sha256(raw).digest(), encoded_sig)
    return parse_manifest(raw)


# ─────────────────────────────── 检查更新 ───────────────────────────────

def update_url() -> str:
    """空 = 不检查。RST_UPDATE_CHECK=0 关掉全部更新来源；RST_ZABBIX_UPDATE_URL 设为空
    只关一键更新这一条，release_store 仍会访问 GitHub。"""
    if not release_store.update_check_enabled():
        return ""
    v = os.environ.get("RST_ZABBIX_UPDATE_URL")
    return DEFAULT_UPDATE_URL if v is None else v.strip()


_state: dict[str, Any] = {"status": {}, "manifest": None, "last_check": 0.0}
_check_lock = asyncio.Lock()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


#: latest.json 对象上的 COS 元数据，内容就是 latest.json.sig（relsign upload 写入）：
#: 一次 GET 同时拿到清单和签名。GitHub、内网镜像没有这个头，就再取一次 .sig。
SIG_HEADER = "x-cos-meta-rst-manifest-sig"


async def _fetch(client: httpx.AsyncClient, url: str, limit: int) -> tuple[bytes, httpx.Headers]:
    async with client.stream("GET", url, headers={"User-Agent": f"{PRODUCT}-gateway/{current_version()}"}) as r:
        if r.status_code != 200:
            raise ReleaseError("fetch_failed", f"GET {url.split('?')[0]}: HTTP {r.status_code}")
        buf = bytearray()
        async for chunk in r.aiter_bytes():
            buf += chunk
            if len(buf) > limit:
                raise ReleaseError("fetch_failed", f"{url.split('?')[0]}: response too large")
        return bytes(buf), r.headers


async def _fetch_verified_manifest(client: httpx.AsyncClient, url: str) -> dict[str, Any]:
    """GET latest.json；响应头里的签名验得过就直接用（1 个请求），否则取 .sig 再验（2 个请求）。
    响应头验不过不报错（元数据过期、代理改写），由 .sig 决定；两者都不过才失败，
    任何情况下都不采用没验过签的清单。"""
    raw, headers = await _fetch(client, url, MAX_MANIFEST_SIZE)
    hdr = (headers.get(SIG_HEADER) or "").strip()
    if hdr and len(hdr) <= MAX_SIGNATURE_SIZE:
        try:
            return verify_manifest(raw, hdr.encode())
        except ReleaseError as e:
            if e.code == "no_keys":
                raise
    sig, _ = await _fetch(client, url + ".sig", MAX_SIGNATURE_SIZE)
    return verify_manifest(raw, sig)


async def check() -> dict[str, Any]:
    """拉取并验签 latest.json。失败只记错误码，保留上一次的好结果。"""
    async with _check_lock:
        _state["last_check"] = time.time()
        st = dict(_state["status"])
        st["checked_at"] = _now_iso()
        url = update_url()
        cur = current_version()
        try:
            if not url:
                raise ReleaseError("disabled", "update checks are disabled (RST_UPDATE_CHECK=0 or RST_ZABBIX_UPDATE_URL is empty)")
            if not is_release(cur):
                raise ReleaseError("dev_build", "development build: update checks are skipped")
            if not url.startswith(("https://", "http://")):
                raise ReleaseError("bad_url", "RST_ZABBIX_UPDATE_URL must be an http(s) URL")
            async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
                m = await _fetch_verified_manifest(client, url)
        except ReleaseError as e:
            st.update(error=str(e), error_code=e.code)
            _state["status"] = st
            if e.code not in ("disabled", "dev_build"):
                logger.warning("update_check_failed", extra={"code": e.code, "error": str(e)[:200]})
            return status()
        except httpx.HTTPError as e:
            st.update(error=f"{type(e).__name__}: {e}"[:300], error_code="fetch_failed")
            _state["status"] = st
            logger.warning("update_check_failed", extra={"code": "fetch_failed", "error": str(e)[:200]})
            return status()
        mu = str(m.get("min_upgrade_from") or "")
        _state["manifest"] = m
        _state["status"] = {
            "latest": m["version"],
            "published_at": m.get("published_at"),
            "min_upgrade_from": mu,
            "checked_at": st["checked_at"],
        }
        if newer(m["version"], cur):
            logger.info("update_available", extra={"current": cur, "latest": m["version"]})
        return status()


def status(lang: str = "zh") -> dict[str, Any]:
    st = dict(_state["status"])
    m = _state["manifest"]
    cur = current_version()
    latest = st.get("latest") or ""
    mu = st.get("min_upgrade_from") or ""
    return {
        "enabled": bool(update_url()),
        "current": cur,
        "latest": latest,
        "update_available": bool(latest) and newer(latest, cur),
        "published_at": st.get("published_at"),
        "min_upgrade_from": mu,
        "direct_upgrade": (not mu) or (not is_release(cur)) or compare(cur, mu) >= 0,
        "checked_at": st.get("checked_at"),
        "error": st.get("error", ""),
        "error_code": st.get("error_code", ""),
        "notes": update_notes.view(update_notes.between(_known_notes(m), cur, latest), lang),
    }


# ─────────────────────────────── 更新说明 ───────────────────────────────

_NOTES_KEY = "update_notes"  # user_db.meta：发起更新时看到的说明
_ACK_KEY = "update_notice_ack"  # user_db.meta：已点「知道了」的那次更新


def _meta_get(key: str) -> str:
    with contextlib.closing(user_db.connect()) as c:
        row = c.execute("SELECT v FROM meta WHERE k = ?", (key,)).fetchone()
    return row["v"] if row else ""


def _meta_set(key: str, value: str) -> None:
    with contextlib.closing(user_db.connect()) as c:
        c.execute("INSERT INTO meta (k, v) VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v", (key, value))


def _known_notes(m: dict[str, Any] | None, *more: list[update_notes.Entry]) -> list[update_notes.Entry]:
    """本版本自带的说明 + 签名清单里的。旧清单没有 release_notes，只有最新一版的 notes_zh / notes_en。"""
    online = [*update_notes.clean(m.get("release_notes")), *update_notes.clean([m])] if m else []
    return update_notes.merge(update_notes.bundled(), online, *more)


def _saved_notes() -> list[update_notes.Entry]:
    try:
        return update_notes.clean(json.loads(_meta_get(_NOTES_KEY) or "[]"))
    except ValueError:
        return []


def _save_notes(target: str, upload: dict[str, Any] | None) -> None:
    """更新失败回滚后，运行的还是旧镜像，它的 CHANGELOG 里没有新版本：发起时先存下来，更新记录要用。"""
    known = _known_notes(_state["manifest"], update_notes.clean((upload or {}).get("release_notes")), _saved_notes())
    _meta_set(_NOTES_KEY, json.dumps(update_notes.between(known, current_version(), target)[:30], ensure_ascii=False))


def update_history(lang: str = "zh") -> dict[str, Any]:
    cur = current_version()
    known = _known_notes(_state["manifest"], _saved_notes())
    updates = [{**r, "notes": update_notes.view(update_notes.between(known, r["from"], r["to"]), lang)}
               for r in update_notes.history()[:update_notes.SHOWN_UPDATES]]
    recent = [] if updates else update_notes.between(known, "0.0.0", cur)[:update_notes.SHOWN_VERSIONS]
    return {"current": cur, "updates": updates, "versions": update_notes.view(recent, lang)}


def update_notice(lang: str = "zh") -> dict[str, Any] | None:
    """最近一次更新到当前版本、还没人点「知道了」的，给管理员看一次。"""
    cur = current_version()
    records = update_notes.history()
    if not records:
        # 升级到第一个带更新记录的版本时，是旧升级助手执行的，只留下 status.json。
        j = snapshot().get("job")
        records = [j] if isinstance(j, dict) else []
    done = next((r for r in records if r.get("state") == "succeeded" and r.get("to") == cur), None)
    if done is None or not newer(cur, str(done.get("from") or "")) or not done.get("id") \
            or not is_release(str(done.get("from") or "")) or _meta_get(_ACK_KEY) == done["id"]:
        return None
    entries = update_notes.between(update_notes.bundled(), done["from"], cur)
    return {"id": str(done["id"]), "from": done["from"], "to": cur, "notes": update_notes.view(entries, lang)}


# ─────────────────────────────── 共享目录 ───────────────────────────────

def updater_dir() -> Path | None:
    """共享目录；不存在 = 这台没启用一键更新（开发环境、老部署没挂载）。"""
    d = Path(os.environ.get("RST_ZABBIX_UPDATER_DIR") or "/var/lib/rst-zabbix/updater")
    return d if d.is_dir() else None


def _read_limited(p: Path, limit: int) -> bytes | None:
    try:
        with p.open("rb") as f:
            b = f.read(limit + 1)
    except FileNotFoundError:
        return None
    return None if len(b) > limit else b


def _write_atomic(p: Path, data: bytes, mode: int = 0o600) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{secrets.token_hex(4)}")
    tmp.write_bytes(data)
    os.chmod(tmp, mode)
    os.replace(tmp, p)


def _parse_time(s: Any) -> float | None:
    if not isinstance(s, str) or not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def snapshot(lang: str = "zh") -> dict[str, Any]:
    cur = current_version()
    st = status()
    resp: dict[str, Any] = {
        "configured": False, "updater": None, "job": None, "pending": False,
        "upload": None, "current": cur, "online": None,
    }
    if st["update_available"]:
        resp["online"] = {"version": st["latest"], "direct": st["direct_upgrade"]}
    d = updater_dir()
    if d is None:
        return resp
    resp["configured"] = True
    raw = _read_limited(d / STATUS_FILE, MAX_STATUS_SIZE)
    if raw:
        try:
            s = json.loads(raw)
        except ValueError:
            s = None
            logger.warning("upgrade_status_unreadable")
        if isinstance(s, dict):
            hb = _parse_time(s.get("heartbeat_at"))
            resp["updater"] = {
                "available": hb is not None and time.time() - hb < HEARTBEAT_STALE_S,
                "version": s.get("updater_version") or "",
                "heartbeat_at": s.get("heartbeat_at"),
            }
            resp["job"] = s.get("job")
    resp["pending"] = (d / REQUEST_FILE).exists()
    info = _read_limited(d / UPLOAD_INFO, update_notes.MAX_CHANGELOG)
    if info and (d / PACKAGE_FILE).exists():
        try:
            up = json.loads(info)
            entries = _known_notes(None, update_notes.clean(up.get("release_notes")))
            resp["upload"] = {**up, "notes": update_notes.view(
                update_notes.between(entries, cur, up["version"]), lang)}
            resp["upload"].pop("release_notes", None)
        except (ValueError, KeyError, AttributeError):
            pass
    return resp


def _job_running(snap: dict[str, Any]) -> bool:
    j = snap.get("job")
    return bool(snap.get("pending") or (isinstance(j, dict) and j.get("state") == "running"))


def _ready() -> tuple[Path, dict[str, Any]]:
    d = updater_dir()
    if d is None:
        raise ApiError("upgrade_not_configured", 409)
    snap = snapshot()
    if not (snap["updater"] or {}).get("available"):
        raise ApiError("updater_not_running", 409)
    if _job_running(snap):
        raise ApiError("upgrade_in_progress", 409)
    return d, snap


def _session_user(request: Request) -> str:
    """发起 / 上传只认登录会话（见模块说明）。"""
    u = current_user(request) or {}
    if u.get("source") != "password" or not u.get("username"):
        raise ApiError("upgrade_session_required", 403)
    return str(u["username"])


def scan_bundle(path: Path) -> tuple[str, list[update_notes.Entry]]:
    """离线发布包的版本号和更新说明：包内顶层目录是 RST-AI-Copilot-for-Zabbix-<版本>/，
    里面要有同版本的镜像 tar，说明取自 CHANGELOG.md。完整校验由升级助手再做一遍。"""
    notes: list[update_notes.Entry] = []
    try:
        with tarfile.open(path, "r:gz") as tf:
            version = ""
            has_images = False
            for i, member in enumerate(tf):
                top, _, rest = member.name.lstrip("./").partition("/")
                if not top.startswith(BUNDLE_PREFIX + "-"):
                    raise ReleaseError("package_invalid", "not a delivery bundle")
                v = top[len(BUNDLE_PREFIX) + 1:]
                if version and v != version:
                    raise ReleaseError("package_invalid", "mixed versions in bundle")
                version = v
                if rest == f"{BUNDLE_PREFIX}-images-{v}.tar":
                    has_images = True
                elif rest == "CHANGELOG.md" and member.isfile() and member.size <= update_notes.MAX_CHANGELOG:
                    f = tf.extractfile(member)
                    notes = update_notes.parse_changelog(f.read().decode("utf-8", "replace")) if f else []
                if (has_images and notes) or i > 5000:
                    break
    except (tarfile.TarError, OSError, EOFError) as e:
        raise ReleaseError("package_invalid", f"not a tar.gz: {e}") from e
    if not is_release(version) or not has_images:
        raise ReleaseError("package_invalid", "bundle has no images tar for its version")
    return version, notes


# ─────────────────────────────── 审计 + 后台循环 ───────────────────────────────

def audit_finished_job() -> None:
    """升级结束后新版本起来，把结果记一次审计（spool/audited 记着记过哪个任务）。"""
    d = updater_dir()
    if d is None:
        return
    snap = snapshot()
    j = snap.get("job")
    if not isinstance(j, dict) or j.get("state") in (None, "running"):
        return
    jid = str(j.get("id") or "")
    if not jid or (_read_limited(d / AUDITED_FILE, 128) or b"").decode(errors="ignore") == jid:
        return
    try:
        _write_atomic(d / AUDITED_FILE, jid.encode())
    except OSError:
        return
    audit.fire_and_forget(audit.write_event(
        "upgrade_finished", user={"username": j.get("requested_by") or "updater"},
        extra={"job": jid, "state": j.get("state"), "from": j.get("from"), "to": j.get("to"),
               "source": j.get("source"), "error": (j.get("error") or "")[:300]}))


async def _loop() -> None:
    await asyncio.sleep(CHECK_DELAY_S)
    while True:
        try:
            audit_finished_job()
            if update_url() and not release_store._offline_install() and time.time() - _state["last_check"] >= CHECK_INTERVAL_S:
                await check()
        except Exception as e:  # noqa: BLE001 — 后台循环不能死
            logger.warning("upgrade_loop_error", extra={"error": str(e)[:200]})
        await asyncio.sleep(60)


_task: asyncio.Task | None = None


def start() -> None:
    global _task
    if _task is None:
        _task = asyncio.get_event_loop().create_task(_loop())


async def stop() -> None:
    global _task
    if _task is not None:
        _task.cancel()
        _task = None


# ─────────────────────────────── 路由 ───────────────────────────────

def _lang(request: Request) -> str:
    return "en" if (request.headers.get("accept-language") or "").lower().startswith("en") else "zh"


@router.get("/api/admin/update", dependencies=[require("config.manage")])
async def get_update(request: Request):
    return status(_lang(request))


@router.post("/api/admin/update/check", dependencies=[require("config.manage")])
async def post_update_check(request: Request):
    if not update_url():
        raise ApiError("update_check_disabled", 409)
    if time.time() - _state["last_check"] < MIN_FORCE_INTERVAL_S:
        raise ApiError("update_check_too_often", 429)
    await check()
    audit.fire_and_forget(audit.write_event(
        "update_check", user=current_user(request),
        extra={"latest": _state["status"].get("latest"), "error_code": _state["status"].get("error_code")}))
    return status(_lang(request))


@router.get("/api/admin/upgrade", dependencies=[require("config.manage")])
async def get_upgrade(request: Request):
    return JSONResponse(snapshot(_lang(request)), headers={"Cache-Control": "no-store"})


@router.get("/api/admin/upgrade/history", dependencies=[require("config.manage")])
async def get_upgrade_history(request: Request):
    return JSONResponse(update_history(_lang(request)), headers={"Cache-Control": "no-store"})


@router.get("/api/admin/upgrade/notice", dependencies=[require("config.manage")])
async def get_upgrade_notice(request: Request):
    return JSONResponse({"notice": update_notice(_lang(request))}, headers={"Cache-Control": "no-store"})


@router.post("/api/admin/upgrade/notice", dependencies=[require("config.manage")])
async def ack_upgrade_notice(id: str = Body(embed=True, max_length=200)):
    n = update_notice()
    if n and n["id"] == id:  # 页面显示之后又完成了一次更新：那一次还没人看过
        _meta_set(_ACK_KEY, n["id"])
    return {"notice": None}


_start_lock = asyncio.Lock()
_upload_lock = asyncio.Lock()


@router.post("/api/admin/upgrade", dependencies=[require("config.manage")])
async def post_upgrade(request: Request):
    user = _session_user(request)
    try:
        body = await request.json()
    except ValueError:
        body = {}
    source = str((body or {}).get("source") or "")
    version = str((body or {}).get("version") or "")
    async with _start_lock:
        d, snap = _ready()
        if source == "online":
            online = snap.get("online")
            if not online or online["version"] != version:
                raise ApiError("upgrade_no_online_version", 409)
            if not online["direct"]:
                raise ApiError("upgrade_not_direct", 409, min=status()["min_upgrade_from"])
        elif source == "offline":
            if not snap.get("upload") or snap["upload"].get("version") != version:
                raise ApiError("upgrade_no_package", 409)
        else:
            raise ApiError("upgrade_bad_source", 400)
        if not newer(version, current_version()):
            raise ApiError("upgrade_not_newer", 409)
        req = {"id": secrets.token_hex(12), "source": source, "version": version,
               "requested_by": user[:128], "requested_at": _now_iso()}
        p = d / REQUEST_FILE
        if p.exists():
            raise ApiError("upgrade_in_progress", 409)
        try:
            _save_notes(version, json.loads(_read_limited(d / UPLOAD_INFO, update_notes.MAX_CHANGELOG) or b"{}")
                        if source == "offline" else None)
        except Exception as e:  # noqa: BLE001 — 说明存不下来不能挡住更新
            logger.warning("update_notes_not_saved", extra={"error": str(e)[:200]})
        _write_atomic(p, json.dumps(req).encode())
    audit.fire_and_forget(audit.write_event(
        "upgrade_requested", user=current_user(request),
        extra={"source": source, "from": current_version(), "to": version, "job": req["id"]}))
    return JSONResponse(snapshot(_lang(request)), status_code=202)


#: 离线包上传：请求体就是发布包本身（流式落盘，不经过 multipart 的临时文件），签名放在
#: 这个请求头里（.sig 文件的内容，一行 base64）。
SIGNATURE_HEADER = "X-Release-Signature"


@router.post("/api/admin/upgrade/package", dependencies=[require("config.manage")])
async def post_upgrade_package(request: Request):
    user = _session_user(request)
    sig = (request.headers.get(SIGNATURE_HEADER) or "").strip().encode()
    if not sig or len(sig) > MAX_SIGNATURE_SIZE:
        raise ApiError("upgrade_package_missing_parts", 400)
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_PACKAGE_SIZE:
        raise ApiError("upgrade_package_bad_upload", 413)
    if _upload_lock.locked():
        raise ApiError("upgrade_package_uploading", 409)
    async with _upload_lock:
        d, _snap = _ready()
        inbox = d / INBOX_DIR
        inbox.mkdir(parents=True, exist_ok=True)
        tmp = inbox / f".upload-{secrets.token_hex(6)}"
        h = hashlib.sha256()
        size = 0
        try:
            with tmp.open("wb") as out:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_PACKAGE_SIZE:
                        raise ApiError("upgrade_package_bad_upload", 413)
                    h.update(chunk)
                    out.write(chunk)
            if size == 0:
                raise ApiError("upgrade_package_missing_parts", 400)
            try:
                verify_digest(PURPOSE_FILE, h.digest(), sig)
            except ReleaseError as e:
                raise ApiError("upgrade_package_bad_signature", 400) from e
            try:
                version, notes = await asyncio.to_thread(scan_bundle, tmp)
            except ReleaseError as e:
                raise ApiError("upgrade_package_invalid", 400) from e
            if not newer(version, current_version()):
                raise ApiError("upgrade_not_newer", 409)
            os.replace(tmp, d / PACKAGE_FILE)
        finally:
            if tmp.exists():
                tmp.unlink()
        _write_atomic(d / SIG_FILE, sig + b"\n")
        _write_atomic(d / UPLOAD_INFO, json.dumps({
            "version": version, "arch": "amd64", "size": size, "uploaded_at": _now_iso(),
            "uploaded_by": user,
            "release_notes": update_notes.between(notes, current_version(), version)}).encode())
    audit.fire_and_forget(audit.write_event(
        "upgrade_package_uploaded", user=current_user(request), extra={"version": version, "size": size}))
    return snapshot(_lang(request))


@router.delete("/api/admin/upgrade/package", dependencies=[require("config.manage")])
async def delete_upgrade_package():
    d = updater_dir()
    if d is None:
        raise ApiError("upgrade_not_configured", 409)
    if _job_running(snapshot()):
        raise ApiError("upgrade_in_progress", 409)
    for rel in (PACKAGE_FILE, SIG_FILE, UPLOAD_INFO):
        try:
            (d / rel).unlink()
        except FileNotFoundError:
            pass
    return snapshot()
