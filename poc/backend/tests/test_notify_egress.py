# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Private IM: official domains by default, admin-listed extras, metadata never,
internal addresses only when listed, resolved address checked and pinned."""
from __future__ import annotations

import pytest

from backend.api_errors import ApiError
from backend.notify import config, dingtalk, egress, feishu, store, wecom
from backend.notify.errors import ChannelError


@pytest.fixture(autouse=True)
def _clean(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_NOTIFY_DB", str(tmp_path / "notify.db"))
    for v in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(store, "_init_done", False, raising=False)
    egress.set_extra({})
    yield
    egress.set_extra({})


def _dns(monkeypatch, addrs):
    async def _resolve(host, port):
        return addrs
    monkeypatch.setattr(egress, "_resolve", _resolve)


class _Client:
    seen: dict = {}

    def __init__(self, *a, **kw):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, json=None, headers=None, extensions=None):
        _Client.seen = {"url": url, "headers": headers, "extensions": extensions}

        class R:
            status_code = 200

            def json(self):
                return {"errcode": 0, "code": 0}
        return R()


def test_official_only_by_default():
    feishu.validate_webhook_url("https://open.feishu.cn/open-apis/bot/v2/hook/x")
    with pytest.raises(ApiError):
        feishu.validate_webhook_url("https://im.corp.local/open-apis/bot/v2/hook/x")
    with pytest.raises(ApiError):
        wecom.validate_webhook_url("https://10.0.0.5/cgi-bin/webhook/send?key=x")


def test_admin_listed_host_is_allowed_per_channel():
    egress.set_extra({"feishu": ["im.corp.local"], "wecom": ["10.0.0.0/24"]})
    feishu.validate_webhook_url("https://im.corp.local/open-apis/bot/v2/hook/x")
    wecom.validate_webhook_url("https://10.0.0.5/cgi-bin/webhook/send?key=x")
    with pytest.raises(ApiError):  # listed for feishu, not for dingtalk
        dingtalk.validate_webhook_url("https://im.corp.local/robot/send?access_token=x")


@pytest.mark.parametrize("entry", [
    "169.254.169.254", "169.254.0.0/16", "metadata.google.internal", "fd00:ec2::254", "100.100.100.200",
    "169.0.0.0/8",  # overlaps the metadata range
])
def test_metadata_never_listable(entry):
    with pytest.raises(ApiError) as e:
        egress.normalize_entries("feishu", [entry])
    assert e.value.code == "egress_metadata_refused"


def test_entries_normalised_and_validated():
    assert egress.normalize_entries("slack", "Hooks.Corp.Local., 10.1.2.3\n10.9.0.0/16") == \
        ["hooks.corp.local", "10.1.2.3", "10.9.0.0/16"]
    with pytest.raises(ApiError):
        egress.normalize_entries("slack", ["not a host!"])
    with pytest.raises(ApiError):
        egress.normalize_entries("nope", [])


async def test_send_refuses_name_resolving_to_internal_address(monkeypatch):
    monkeypatch.setattr(egress.httpx, "AsyncClient", _Client)
    egress.set_extra({"feishu": ["im.corp.local"]})
    _dns(monkeypatch, ["10.0.0.7"])  # listed by name, but its address is private and not listed
    with pytest.raises(ChannelError) as e:
        await feishu.send("https://im.corp.local/open-apis/bot/v2/hook/x", {"msg_type": "text"})
    assert e.value.retryable is False
    egress.set_extra({"feishu": ["im.corp.local", "10.0.0.0/24"]})
    await feishu.send("https://im.corp.local/open-apis/bot/v2/hook/x", {"msg_type": "text"})


async def test_rebinding_official_name_to_metadata_is_refused(monkeypatch):
    monkeypatch.setattr(egress.httpx, "AsyncClient", _Client)
    _dns(monkeypatch, ["169.254.169.254"])
    with pytest.raises(ChannelError):
        await dingtalk.send("https://oapi.dingtalk.com/robot/send?access_token=x", {})
    _dns(monkeypatch, ["127.0.0.1"])
    with pytest.raises(ChannelError):
        await dingtalk.send("https://oapi.dingtalk.com/robot/send?access_token=x", {})


async def test_request_is_pinned_to_checked_address(monkeypatch):
    monkeypatch.setattr(egress.httpx, "AsyncClient", _Client)
    _dns(monkeypatch, ["93.184.216.34"])
    await dingtalk.send("https://oapi.dingtalk.com/robot/send?access_token=x", {})
    seen = _Client.seen
    assert seen["url"].startswith("https://93.184.216.34/robot/send?access_token=x")
    assert seen["headers"]["Host"] == "oapi.dingtalk.com"
    assert seen["extensions"] == {"sni_hostname": "oapi.dingtalk.com"}


async def test_saved_allowlist_survives_reload():
    saved = await config.save_egress({"teams": "teams.corp.local", "feishu": []})
    assert saved["teams"] == ["teams.corp.local"]
    egress.set_extra({})
    cfg = await config.get_config()
    assert cfg["egress"]["teams"] == ["teams.corp.local"]
    assert egress.extra_for("teams") == ["teams.corp.local"]
