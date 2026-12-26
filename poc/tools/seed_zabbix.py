# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Seed a local Zabbix 7.0 (poc/zabbix-docker) with realistic network-ops data.

    .venv/Scripts/python tools/seed_zabbix.py            # create (idempotent) + push values
    .venv/Scripts/python tools/seed_zabbix.py --storm    # also take core-sw-01 + its access switches down
    .venv/Scripts/python tools/seed_zabbix.py --recover  # bring everything back up

Creates host groups 核心网络 / 接入交换机 / 服务器, switches + servers with agent and
SNMP interfaces, trapper items standing in for SNMP/ICMP polling (no real
devices behind them), trigger dependencies access -> core, LLDP neighbour
items, a network map with links, a maintenance window and the Ping script.
Values are pushed with the Zabbix sender protocol to localhost:10051.

Env: ZABBIX_URL (default http://localhost:8080/api_jsonrpc.php), ZABBIX_USER,
ZABBIX_PASSWORD, ZABBIX_SENDER_HOST/PORT (default localhost:10051).
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import struct
import sys
import time
import urllib.request

URL = os.environ.get("ZABBIX_URL", "http://localhost:8080/api_jsonrpc.php")
USER = os.environ.get("ZABBIX_USER", "Admin")
PASSWORD = os.environ.get("ZABBIX_PASSWORD", "zabbix")
SENDER = (os.environ.get("ZABBIX_SENDER_HOST", "localhost"), int(os.environ.get("ZABBIX_SENDER_PORT", "10051")))

GROUPS = ["核心网络", "接入交换机", "服务器"]
CORE = "core-sw-01"
ACCESS = [f"access-sw-0{i}" for i in range(1, 5)]
SERVERS = ["srv-web-01", "srv-db-01"]

# value_type: 0 float, 1 char, 3 unsigned, 4 text
SWITCH_ITEMS = [
    ("ICMP ping", "icmpping", 3, ""),
    ("ICMP response time", "icmppingsec", 0, "s"),
    ("System description", "system.descr[sysDescr.0]", 1, ""),
    ("Uptime (network)", "system.net.uptime[sysUpTime.0]", 3, "uptime"),
    ("Interface Gi0/1: Bits received", "net.if.in[ifHCInOctets.1]", 3, "bps"),
    ("Interface Gi0/1: Bits sent", "net.if.out[ifHCOutOctets.1]", 3, "bps"),
    ("Interface Gi0/1: Inbound packets with errors", "net.if.in.errors[ifInErrors.1]", 3, ""),
    ("Interface Gi0/1: Operational status", "net.if.status[ifOperStatus.1]", 3, ""),
]
SERVER_ITEMS = [
    ("ICMP ping", "icmpping", 3, ""),
    ("CPU utilization", "system.cpu.util", 0, "%"),
    ("System description", "system.descr[sysDescr.0]", 1, ""),
    ("Uptime", "system.uptime", 3, "uptime"),
]


class Api:
    def __init__(self) -> None:
        self.token = None
        self.token = self.call("user.login", {"username": USER, "password": PASSWORD})

    def call(self, method: str, params):
        body = json.dumps({"jsonrpc": "2.0", "method": method, "params": params, "id": 1}).encode()
        headers = {"Content-Type": "application/json-rpc"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        with urllib.request.urlopen(urllib.request.Request(URL, body, headers), timeout=30) as r:
            resp = json.load(r)
        if "error" in resp:
            raise RuntimeError(f"{method}: {resp['error']}")
        return resp["result"]


def ensure_groups(api: Api) -> dict[str, str]:
    have = {g["name"]: g["groupid"] for g in api.call("hostgroup.get", {"output": ["groupid", "name"], "filter": {"name": GROUPS}})}
    for name in GROUPS:
        if name not in have:
            have[name] = api.call("hostgroup.create", {"name": name})["groupids"][0]
    return have


def ensure_host(api: Api, host: str, group_id: str, ip: str, items, tags) -> str:
    found = api.call("host.get", {"output": ["hostid"], "filter": {"host": [host]}})
    if found:
        return found[0]["hostid"]
    hostid = api.call("host.create", {
        "host": host,
        "groups": [{"groupid": group_id}],
        "tags": [{"tag": k, "value": v} for k, v in tags.items()],
        "inventory_mode": 0,
        "interfaces": [
            {"type": 1, "main": 1, "useip": 1, "ip": ip, "dns": "", "port": "10050"},
            {"type": 2, "main": 1, "useip": 1, "ip": ip, "dns": "", "port": "161",
             "details": {"version": 2, "bulk": 1, "community": "{$SNMP_COMMUNITY}"}},
        ],
    })["hostids"][0]
    api.call("item.create", [
        {"hostid": hostid, "name": n, "key_": k, "type": 2, "value_type": vt, "units": u,
         "tags": [{"tag": "component", "value": "network" if "net." in k or "icmp" in k else "system"}]}
        for n, k, vt, u in items
    ])
    return hostid


def ensure_trigger(api: Api, description: str, expression: str, priority: int, depends_on: list[str] | None = None) -> str:
    found = api.call("trigger.get", {"output": ["triggerid"], "filter": {"description": description}})
    if found:
        return found[0]["triggerid"]
    params = {"description": description, "expression": expression, "priority": priority,
              "manual_close": 1, "tags": [{"tag": "scope", "value": "availability"}]}
    if depends_on:
        params["dependencies"] = [{"triggerid": t} for t in depends_on]
    return api.call("trigger.create", params)["triggerids"][0]


def ensure_map(api: Api, hostids: dict[str, str]) -> None:
    name = "核心网络拓扑"
    if api.call("map.get", {"output": ["sysmapid"], "filter": {"name": name}}):
        return
    pos = {CORE: (400, 80), "srv-web-01": (150, 80), "srv-db-01": (650, 80)}
    for i, h in enumerate(ACCESS):
        pos[h] = (100 + i * 200, 300)
    selements, ids = [], {}
    for i, (h, (x, y)) in enumerate(pos.items(), start=1):
        ids[h] = str(i)
        selements.append({"selementid": str(i), "elements": [{"hostid": hostids[h]}], "elementtype": 0,
                          "iconid_off": "156" if h.startswith(("core", "access")) else "151", "x": x, "y": y, "label": h})
    links = [{"selementid1": ids[CORE], "selementid2": ids[a]} for a in ACCESS]
    links += [{"selementid1": ids[CORE], "selementid2": ids[s]} for s in SERVERS]
    api.call("map.create", {"name": name, "width": 900, "height": 450, "selements": selements, "links": links})


def ensure_maintenance(api: Api, hostid: str) -> None:
    name = "srv-db-01 例行补丁窗口"
    if api.call("maintenance.get", {"output": ["maintenanceid"], "filter": {"name": name}}):
        return
    now = int(time.time())
    start = now + 86400 - now % 86400  # next midnight UTC
    api.call("maintenance.create", {
        "name": name, "active_since": now, "active_till": now + 30 * 86400,
        "description": "每月数据库补丁，期间可能重启",
        "hosts": [{"hostid": hostid}],
        "timeperiods": [{"timeperiod_type": 0, "start_date": start + 18 * 3600, "period": 7200}],
    })


def fix_server_agent(api: Api) -> None:
    """The stock "Zabbix server" host polls 127.0.0.1, but the agent runs in its own container."""
    for itf in api.call("hostinterface.get", {"output": ["interfaceid", "dns", "useip"], "filter": {"type": 1},
                                              "hostids": [h["hostid"] for h in api.call(
                                                  "host.get", {"output": ["hostid"], "filter": {"host": ["Zabbix server"]}})]}):
        if itf["dns"] != "zabbix-agent" or itf["useip"] != "0":
            api.call("hostinterface.update", {"interfaceid": itf["interfaceid"], "dns": "zabbix-agent", "useip": 0})


def ensure_ping_script(api: Api) -> None:
    if api.call("script.get", {"output": ["scriptid"], "filter": {"name": "Ping"}}):
        return
    api.call("script.create", {"name": "Ping", "command": "ping -c 3 {HOST.CONN}; case $? in [01]) true;; *) false;; esac",
                               "type": 0, "scope": 2, "execute_on": 1})


def send(values: list[dict]) -> dict:
    """Zabbix sender protocol (ZBXD\\x01 + len + JSON)."""
    data = json.dumps({"request": "sender data", "data": values}).encode()
    with socket.create_connection(SENDER, timeout=15) as s:
        s.sendall(b"ZBXD\x01" + struct.pack("<Q", len(data)) + data)
        buf = b""
        while chunk := s.recv(65536):
            buf += chunk
    return json.loads(buf[13:])


def send_retry(values: list[dict], tries: int = 30) -> None:
    """New items reach the server's config cache only after the next sync (~10s)."""
    for _ in range(tries):
        info = send(values).get("info", "")
        if "failed: 0" in info:
            print(f"  sent {len(values)} values: {info}")
            return
        time.sleep(3)
    sys.exit(f"sender kept failing: {info}")


def baseline_values(now: int) -> list[dict]:
    vals = []
    for idx, h in enumerate([CORE, *ACCESS]):
        scale = 8 if h == CORE else 1
        for m in range(60, 0, -1):
            clock = now - m * 60
            wave = 1 + 0.3 * ((m % 15) / 15)
            vals += [
                {"host": h, "key": "icmpping", "value": "1", "clock": clock},
                {"host": h, "key": "icmppingsec", "value": f"{0.002 + idx * 0.0005:.4f}", "clock": clock},
                {"host": h, "key": "net.if.in[ifHCInOctets.1]", "value": str(int(120e6 * scale * wave)), "clock": clock},
                {"host": h, "key": "net.if.out[ifHCOutOctets.1]", "value": str(int(80e6 * scale * wave)), "clock": clock},
                {"host": h, "key": "net.if.in.errors[ifInErrors.1]", "value": str(2 * (60 - m) if h == CORE else 0), "clock": clock},
                {"host": h, "key": "net.if.status[ifOperStatus.1]", "value": "1", "clock": clock},
            ]
        model = "Cisco Catalyst 9500" if h == CORE else "Cisco Catalyst 9200"
        vals += [
            {"host": h, "key": "system.descr[sysDescr.0]", "value": f"Cisco IOS XE Software, {model}, Version 17.9.4"},
            {"host": h, "key": "system.net.uptime[sysUpTime.0]", "value": str(3600 * 24 * (40 + idx))},
        ]
    for h in ACCESS:
        vals.append({"host": h, "key": "lldp.rem.sysname[1]", "value": CORE})
    for i, h in enumerate(SERVERS):
        for m in range(60, 0, -1):
            cpu = 35 + 10 * i + (m % 7)
            if h == "srv-web-01" and m <= 6:
                cpu = 97.5  # sustained CPU spike -> trigger fires
            vals += [
                {"host": h, "key": "icmpping", "value": "1", "clock": now - m * 60},
                {"host": h, "key": "system.cpu.util", "value": str(cpu), "clock": now - m * 60},
            ]
        vals += [
            {"host": h, "key": "system.descr[sysDescr.0]", "value": "Linux 5.15.0-105-generic x86_64 Ubuntu 22.04"},
            {"host": h, "key": "system.uptime", "value": str(3600 * 24 * 12)},
        ]
    return vals


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--storm", action="store_true", help="core-sw-01 down: access switches unreachable")
    ap.add_argument("--recover", action="store_true", help="all devices back up")
    args = ap.parse_args()

    api = Api()
    print("seeding Zabbix at", URL)
    groups = ensure_groups(api)
    hostids: dict[str, str] = {}
    hostids[CORE] = ensure_host(api, CORE, groups["核心网络"], "10.0.0.1", SWITCH_ITEMS, {"role": "core", "site": "IDC-A"})
    for i, h in enumerate(ACCESS, start=11):
        items = SWITCH_ITEMS + [("LLDP neighbour on Gi0/48", "lldp.rem.sysname[1]", 1, "")]
        hostids[h] = ensure_host(api, h, groups["接入交换机"], f"10.0.1.{i}", items, {"role": "access", "site": "IDC-A"})
    for i, h in enumerate(SERVERS, start=21):
        hostids[h] = ensure_host(api, h, groups["服务器"], f"10.0.2.{i}", SERVER_ITEMS, {"role": "server", "site": "IDC-A"})

    core_down = ensure_trigger(api, f"{CORE}: Unavailable by ICMP ping", f"max(/{CORE}/icmpping,#1)=0", 5)
    for h in ACCESS:
        ensure_trigger(api, f"{h}: Unavailable by ICMP ping", f"max(/{h}/icmpping,#1)=0", 4, [core_down])
    for h in [CORE, *ACCESS]:
        ensure_trigger(api, f"{h}: Gi0/1 high input error rate", f"last(/{h}/net.if.in.errors[ifInErrors.1])>50", 2)
    for h in SERVERS:
        ensure_trigger(api, f"{h}: High CPU utilization (over 90%)", f"min(/{h}/system.cpu.util,5m)>90", 3)
        ensure_trigger(api, f"{h}: Unavailable by ICMP ping", f"max(/{h}/icmpping,#1)=0", 4, [core_down])
    ensure_map(api, hostids)
    ensure_maintenance(api, hostids["srv-db-01"])
    ensure_ping_script(api)
    fix_server_agent(api)
    print("  objects ok:", ", ".join(f"{h}={i}" for h, i in hostids.items()))

    now = int(time.time())
    send_retry(baseline_values(now))
    if args.storm:
        # Access switches first, then the core: Zabbix suppresses a dependent
        # trigger only while its master is already in PROBLEM.
        send_retry([{"host": h, "key": "icmpping", "value": "0"} for h in ACCESS])
        time.sleep(2)
        send_retry([{"host": CORE, "key": "icmpping", "value": "0"},
                    {"host": CORE, "key": "net.if.status[ifOperStatus.1]", "value": "2"}])
    if args.recover:
        send_retry([{"host": h, "key": "icmpping", "value": "1"} for h in [CORE, *ACCESS, *SERVERS]]
                   + [{"host": h, "key": "net.if.status[ifOperStatus.1]", "value": "1"} for h in [CORE, *ACCESS]])
    print("done")


if __name__ == "__main__":
    main()
