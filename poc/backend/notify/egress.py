# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Where IM webhooks may go (SSRF guard for private IM deployments).

Default: each channel's official domains only (the ALLOWED_HOSTS in its module).
An admin may add extra hosts / IPs / CIDRs per channel kind for a private
deployment (飞书私有化、企业微信私有部署 …) in the notify settings.

Always, whatever is configured:
  * cloud metadata endpoints are refused (169.254.0.0/16, fd00:ec2::254,
    100.100.100.200, metadata.google.internal …);
  * at send time the host is resolved and every resolved address is checked —
    a non-public address (private, loopback, link-local, reserved) is allowed
    only when that address is itself listed for the channel;
  * the request is pinned to the checked address (Host header + TLS SNI keep
    the name), so a DNS answer that changes between check and connect
    (rebinding) cannot redirect it.
"""

from __future__ import annotations

import asyncio
import ipaddress
import os
import re
import socket
from typing import Any
from urllib.parse import urlparse, urlunparse

import httpx

from ..api_errors import ApiError
from .errors import ChannelError

KINDS = ("feishu", "wecom", "dingtalk", "teams", "slack")
MAX_ENTRIES = 50

_METADATA_NETS = tuple(ipaddress.ip_network(n) for n in (
    "169.254.0.0/16",       # AWS / GCP / Azure / OpenStack link-local metadata
    "fd00:ec2::254/128",    # AWS IMDS over IPv6
    "100.100.100.200/32",   # Alibaba Cloud
    "fe80::/10",
))
_METADATA_HOSTS = frozenset({
    "metadata.google.internal", "metadata.goog", "metadata", "instance-data",
    "instance-data.ec2.internal", "metadata.tencentyun.com", "metadata.azure.com",
})
_HOSTNAME_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")

# kind → normalised entries; refreshed whenever notify config is read.
_extra: dict[str, list[str]] = {}


def _is_metadata_ip(ip: ipaddress._BaseAddress) -> bool:
    return any(ip.version == n.version and ip in n for n in _METADATA_NETS)


def _is_metadata_host(host: str) -> bool:
    host = host.lower().rstrip(".")
    if host in _METADATA_HOSTS:
        return True
    try:
        return _is_metadata_ip(ipaddress.ip_address(host.strip("[]")))
    except ValueError:
        return False


def normalize_entries(kind: str, raw: Any) -> list[str]:
    """Validate an admin-supplied list (or comma/newline string) for one kind."""
    if kind not in KINDS:
        raise ApiError("unknown_channel", value=kind, choices=", ".join(KINDS))
    items = raw if isinstance(raw, list) else re.split(r"[\s,]+", str(raw or ""))
    out: list[str] = []
    for item in items:
        e = str(item).strip().lower().rstrip(".")
        if not e:
            continue
        if _is_metadata_host(e):
            raise ApiError("egress_metadata_refused", value=e)
        try:
            net = ipaddress.ip_network(e.strip("[]"), strict=False)
        except ValueError:
            net = None
            if not _HOSTNAME_RE.match(e):
                raise ApiError("egress_entry_invalid", value=e) from None
        if net is not None:
            if any(net.version == m.version and net.overlaps(m) for m in _METADATA_NETS):
                raise ApiError("egress_metadata_refused", value=e)
            e = str(net) if "/" in e else str(net.network_address)
        if e not in out:
            out.append(e)
    if len(out) > MAX_ENTRIES:
        raise ApiError("egress_too_many", limit=MAX_ENTRIES)
    return out


def set_extra(cfg: Any) -> None:
    """Refresh the cache from the stored notify config (already validated)."""
    global _extra
    cfg = cfg if isinstance(cfg, dict) else {}
    _extra = {k: [str(x) for x in (cfg.get(k) or []) if x] for k in KINDS}


def extra_for(kind: str) -> list[str]:
    return list(_extra.get(kind, []))


def _ip_listed(kind: str, ip: ipaddress._BaseAddress) -> bool:
    for e in _extra.get(kind, []):
        try:
            net = ipaddress.ip_network(e, strict=False)
        except ValueError:
            continue
        if ip.version == net.version and ip in net:
            return True
    return False


def host_allowed(kind: str, host: str, official: bool) -> bool:
    """Config-time check: an official domain, or a host / IP the admin listed."""
    host = (host or "").lower().rstrip(".")
    if not host or _is_metadata_host(host):
        return False
    if official:
        return True
    try:
        return _ip_listed(kind, ipaddress.ip_address(host.strip("[]")))
    except ValueError:
        return host in _extra.get(kind, [])


async def _resolve(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(i[4][0]) for i in infos))


def _proxied() -> bool:
    # ponytail: behind an explicit egress proxy the proxy resolves names (local DNS
    # may not even see the internet); the literal-IP and metadata checks still run.
    return any(os.environ.get(v) for v in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"))


async def post(kind: str, url: str, *, json: Any, headers: dict[str, str] | None = None,
               timeout: float, verify: bool = True) -> httpx.Response:
    """POST to a validated webhook URL, refusing internal targets, pinned to the
    address that was checked. Raises ChannelError (not retryable) on refusal."""
    u = urlparse(url)
    host = (u.hostname or "").lower()
    if not host or _is_metadata_host(host):
        raise ChannelError(f"refused webhook host {host or '-'}", retryable=False)
    port = u.port or (443 if u.scheme == "https" else 80)
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None

    if literal is not None:
        addrs = [str(literal)]
    elif _proxied():
        addrs = []
    else:
        try:
            addrs = await _resolve(host, port)
        except OSError as e:
            raise ChannelError(f"cannot resolve {host}: {e}", retryable=True) from e
        if not addrs:
            raise ChannelError(f"cannot resolve {host}", retryable=True)

    for a in addrs:
        ip = ipaddress.ip_address(a)
        if _is_metadata_ip(ip):
            raise ChannelError(f"refused webhook address {a} (cloud metadata)", retryable=False)
        if not ip.is_global and not _ip_listed(kind, ip):
            raise ChannelError(f"refused webhook address {a} (not public and not in the allowlist)",
                               retryable=False)

    target, extensions = url, {}
    hdrs = dict(headers or {})
    if addrs and literal is None:
        pin = addrs[0]
        netloc = f"[{pin}]" if ":" in pin else pin
        if u.port:
            netloc += f":{u.port}"
        target = urlunparse(u._replace(netloc=netloc))
        hdrs["Host"] = u.netloc.rsplit("@", 1)[-1]
        extensions = {"sni_hostname": host}
    async with httpx.AsyncClient(timeout=timeout, verify=verify) as client:
        if extensions:
            return await client.post(target, json=json, headers=hdrs, extensions=extensions)
        return await client.post(target, json=json, headers=hdrs)
