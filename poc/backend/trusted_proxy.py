# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Which TCP peers may speak for someone else (RST_TRUSTED_PROXIES).

X-Forwarded-For / X-Real-IP / Forwarded and the SSO identity headers are only
believed when the request arrives from a trusted proxy (Caddy / oauth2-proxy).
A client talking to the gateway directly gets its headers ignored.

RST_TRUSTED_PROXIES: comma-separated CIDRs / addresses. Default: loopback plus
the Docker private range 172.16.0.0/12 (the compose network Caddy sits on).
Set it to "" to trust nobody.
"""

from __future__ import annotations

import ipaddress
import os

from starlette.requests import Request

DEFAULT = "127.0.0.0/8,::1/128,172.16.0.0/12"

_cache: tuple[str, list] | None = None


def _networks() -> list:
    """Parsed RST_TRUSTED_PROXIES; a non-IP entry is matched literally (tests
    use Starlette's "testclient" peer)."""
    global _cache
    raw = os.environ.get("RST_TRUSTED_PROXIES", DEFAULT)
    if _cache and _cache[0] == raw:
        return _cache[1]
    nets: list = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            nets.append(ipaddress.ip_network(item, strict=False))
        except ValueError:
            nets.append(item)
    _cache = (raw, nets)
    return nets


def is_trusted(host: str | None) -> bool:
    if not host:
        return False
    try:
        ip = ipaddress.ip_address(host.strip().strip("[]"))
    except ValueError:
        return host in [n for n in _networks() if isinstance(n, str)]
    return any(not isinstance(n, str) and ip.version == n.version and ip in n for n in _networks())


def peer(request: Request) -> str | None:
    return request.client.host if request.client else None


def peer_trusted(request: Request) -> bool:
    return is_trusted(peer(request))


def _forwarded_for(value: str) -> list[str]:
    """RFC 7239 `Forwarded: for=1.2.3.4;proto=https, for="[::1]:80"` → hosts."""
    out = []
    for elem in value.split(","):
        for pair in elem.split(";"):
            k, _, v = pair.strip().partition("=")
            if k.lower() == "for" and v:
                v = v.strip('"')
                if v.startswith("["):
                    v = v[1:v.find("]")] if "]" in v else v[1:]
                elif v.count(":") == 1:
                    v = v.split(":")[0]
                out.append(v)
    return out


def client_ip(request: Request) -> str | None:
    """The real client address.

    Untrusted peer → the peer itself, whatever headers it sent. Trusted peer →
    walk the forwarding chain from the right, skipping trusted hops; the first
    untrusted address is the client (a client-written leftmost entry can't win
    over the hop the proxy appended).
    """
    host = peer(request)
    if not is_trusted(host):
        return host
    chain: list[str] = []
    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        chain = [p.strip() for p in xff.split(",") if p.strip()]
    elif request.headers.get("x-real-ip", "").strip():
        chain = [request.headers["x-real-ip"].strip()]
    elif request.headers.get("forwarded", "").strip():
        chain = _forwarded_for(request.headers["forwarded"])
    for hop in reversed(chain):
        if not is_trusted(hop):
            return hop
    return chain[0] if chain else host
