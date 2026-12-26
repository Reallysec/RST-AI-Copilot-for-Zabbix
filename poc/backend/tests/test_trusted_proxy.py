# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""RST_TRUSTED_PROXIES: forwarding and identity headers count only from a trusted hop."""
from __future__ import annotations

import pytest
from starlette.requests import Request

from backend import auth, session_auth, trusted_proxy


def _req(peer, headers=None):
    return Request({"type": "http", "method": "GET", "path": "/", "client": (peer, 1),
                    "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]})


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("RST_TRUSTED_PROXIES", raising=False)


def test_default_trusts_loopback_and_docker_range_only():
    assert trusted_proxy.is_trusted("127.0.0.1") and trusted_proxy.is_trusted("::1")
    assert trusted_proxy.is_trusted("172.18.0.5")
    assert not trusted_proxy.is_trusted("192.168.1.10") and not trusted_proxy.is_trusted("203.0.113.9")
    assert not trusted_proxy.is_trusted(None)


def test_untrusted_peer_headers_ignored():
    r = _req("203.0.113.9", {"X-Forwarded-For": "10.0.0.1", "X-Real-IP": "10.0.0.2",
                             "Forwarded": "for=10.0.0.3"})
    assert auth.client_ip_from_request(r) == "203.0.113.9"


def test_trusted_peer_rightmost_untrusted_hop_wins():
    r = _req("172.18.0.2", {"X-Forwarded-For": "6.6.6.6, 198.51.100.7, 127.0.0.1"})
    assert auth.client_ip_from_request(r) == "198.51.100.7"  # client-written 6.6.6.6 can't win


@pytest.mark.parametrize("headers,ip", [
    ({"X-Real-IP": "198.51.100.8"}, "198.51.100.8"),
    ({"Forwarded": 'for="[2001:db8::1]:443";proto=https'}, "2001:db8::1"),
    ({"Forwarded": "for=198.51.100.9:5000"}, "198.51.100.9"),
    ({}, "127.0.0.1"),
])
def test_trusted_peer_other_headers(headers, ip):
    assert auth.client_ip_from_request(_req("127.0.0.1", headers)) == ip


def test_env_overrides_and_empty_trusts_nobody(monkeypatch):
    monkeypatch.setenv("RST_TRUSTED_PROXIES", "10.1.0.0/16")
    assert trusted_proxy.is_trusted("10.1.2.3") and not trusted_proxy.is_trusted("127.0.0.1")
    monkeypatch.setenv("RST_TRUSTED_PROXIES", "")
    assert auth.client_ip_from_request(_req("127.0.0.1", {"X-Forwarded-For": "1.2.3.4"})) == "127.0.0.1"


def test_is_local_request():
    assert session_auth.is_local_request(_req("127.0.0.1"))
    assert not session_auth.is_local_request(_req("203.0.113.9", {"X-Forwarded-For": "127.0.0.1"}))
    assert not session_auth.is_local_request(_req("127.0.0.1", {"X-Forwarded-For": "203.0.113.9"}))
    # A LAN host inside the trusted docker range forging a loopback XFF is still not local.
    assert not session_auth.is_local_request(_req("172.20.0.9", {"X-Forwarded-For": "127.0.0.1"}))
