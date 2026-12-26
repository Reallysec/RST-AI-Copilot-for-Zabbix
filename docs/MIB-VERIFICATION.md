# SNMP OID / MIB verification

Date: 2026-10-06 · Branch: `feat/network-parity`

Every SNMP OID, MIB object name, enum and enterprise number the product ships
(knowledge base, code, prompts, seed/eval/test data) was resolved against public
MIB files. This file records the sources, the full check table, what was fixed
and what is still unverified.

## Scope: where the product uses OIDs

| File | What |
|---|---|
| `poc/backend/monitor_kb.json` | Curated item key / OID reference fed to the monitor-assist prompts; `kb_verified` badge |
| `poc/backend/detection_rule_assist.py` | Prompts: enterprise numbers for template recommendation, LLD / SNMP OID field syntax |
| `poc/backend/change_signals.py` | Cisco CISCO-CONFIG-MAN-MIB counter, Huawei config-change traps |
| `poc/backend/correlation.py`, `topology.py` | LLDP / CDP neighbour items, matched by **key name** (`lldp`, `cdp`), no OIDs |
| `poc/backend/baseline/eol.py`, `data/eol_network.json` | Vendor detection by sysDescr / inventory **text regex**, no OIDs (EOL dates are out of scope here) |
| `poc/tools/seed_zabbix.py` | Trapper items with SNMP-style key names (`net.if.status[ifOperStatus.1]`, `lldp.rem.sysname[1]`), no OIDs |
| `poc/eval/failed_cases.yaml` | Empty, no OIDs. There is no monitor-assist eval set. |
| `poc/backend/tests/*` | Fixtures in `test_monitor_assist.py`, `test_change_signals.py` |

No Sangfor (深信服), Maipu (迈普), ZTE, Hillstone, Palo Alto or Check Point
**object** OIDs are used anywhere. Ruijie appears only as a sysDescr regex.

## Sources

MIB files were fetched read-only into `build/mib-cache/`. `build/` is already
in `.gitignore`, and no MIB file is committed.

| Source | Commit | Used for |
|---|---|---|
| https://github.com/librenms/librenms (`mibs/` root + `huawei comware ruijie juniper fortinet zte hillstone arista paloaltonetworks checkpoint maipu mikrotik cisco`) | `c24f7fb23895b5ecb1648c5eae6c5732335ca57b` | Standard MIBs and vendor MIBs |
| https://github.com/cisco/cisco-mibs (`v2/CISCO-SMI, CISCO-TC, CISCO-PROCESS-MIB, CISCO-MEMORY-POOL-MIB, CISCO-ENVMON-MIB, CISCO-CONFIG-MAN-MIB, CISCO-CDP-MIB, CISCO-ENHANCED-MEMPOOL-MIB`) | `c9ab98c03ee051de74edda72f6d5c43ee65cad91` | Cisco objects (searched first) |
| Zabbix 7.0 manual: [SNMP agent](https://www.zabbix.com/documentation/7.0/en/manual/config/items/itemtypes/snmp), [Discovery of SNMP OIDs (walk)](https://www.zabbix.com/documentation/7.0/en/manual/discovery/low_level_discovery/examples/snmp_oids_walk), simple checks, agent keys, internal checks | 7.0 docs as of 2026-10-06 | Item key / SNMP OID field syntax |

Resolver: net-snmp 5.9.4 `snmptranslate -m <MODULE> -On / -Td` (alpine 3.20
container). pysmi 2.0.0 was tried first, but its strict parser rejects
`HUAWEI-MIB` and `HILLSTONE-SMI` because they contain duplicate symbols
(`USG6635F`, `hillstoneSlotDown`), so net-snmp, which tolerates them, was used
for every row. Enterprise roots were read from the `::= { enterprises N }`
line of each vendor SMI file.

Reproduce:

```sh
# MIBDIRS = cisco-mibs/v2 : librenms/mibs : librenms/mibs/{cisco,huawei,comware,juniper,fortinet}
snmptranslate -m HUAWEI-ENTITY-EXTENT-MIB -On HUAWEI-ENTITY-EXTENT-MIB::hwEntityCpuUsage
snmptranslate -m HUAWEI-ENTITY-EXTENT-MIB -Td HUAWEI-ENTITY-EXTENT-MIB::hwEntityStateEntry   # INDEX
```

## Check table

Result values: **OK** means the OID, name, type and units match the MIB.
**FIXED** means a mismatch was found and corrected in the repo.

### Standard MIBs

| Object | Repo OID | MIB OID | Type | Units / enum | Index | Result |
|---|---|---|---|---|---|---|
| SNMPv2-MIB::sysDescr.0 | 1.3.6.1.2.1.1.1.0 | same | OCTET STRING (0..255) | | scalar | OK |
| SNMPv2-MIB::sysObjectID.0 | 1.3.6.1.2.1.1.2.0 | same | OBJECT IDENTIFIER | | scalar | OK |
| SNMPv2-MIB::sysUpTime.0 | 1.3.6.1.2.1.1.3.0 | same | TimeTicks (1/100 s) | KB: ×0.01, units `uptime` | scalar | OK |
| HOST-RESOURCES-MIB::hrSystemUptime.0 | 1.3.6.1.2.1.25.1.1.0 | same | TimeTicks | ×0.01 | scalar | OK |
| HOST-RESOURCES-MIB::hrProcessorLoad | 1.3.6.1.2.1.25.3.3.1.2 | same | Integer32 (0..100) | % (1-min avg) | hrDeviceIndex | OK |
| IF-MIB::ifType | 1.3.6.1.2.1.2.2.1.3 | same | IANAifType | | ifIndex | OK |
| IF-MIB::ifAdminStatus | 1.3.6.1.2.1.2.2.1.7 | same | INTEGER | up(1) down(2) testing(3) | ifIndex | FIXED: KB note lacked testing(3) |
| IF-MIB::ifOperStatus | 1.3.6.1.2.1.2.2.1.8 | same | INTEGER | up(1) down(2) testing(3) unknown(4) dormant(5) notPresent(6) lowerLayerDown(7) | ifIndex | FIXED: KB note lacked 4 and 6 |
| IF-MIB::ifInOctets | 1.3.6.1.2.1.2.2.1.10 | same | Counter32 | octets | ifIndex | OK |
| IF-MIB::ifInDiscards | 1.3.6.1.2.1.2.2.1.13 | same | Counter32 | | ifIndex | OK |
| IF-MIB::ifInErrors | 1.3.6.1.2.1.2.2.1.14 | same | Counter32 | | ifIndex | OK |
| IF-MIB::ifOutDiscards | 1.3.6.1.2.1.2.2.1.19 | same | Counter32 | | ifIndex | OK |
| IF-MIB::ifOutErrors | 1.3.6.1.2.1.2.2.1.20 | same | Counter32 | | ifIndex | OK |
| IF-MIB::ifName | 1.3.6.1.2.1.31.1.1.1.1 | same | DisplayString (0..255) | | ifIndex (ifXEntry AUGMENTS ifEntry) | OK |
| IF-MIB::ifHCInOctets | 1.3.6.1.2.1.31.1.1.1.6 | same | Counter64 | octets → KB ×8 bps | ifIndex | OK |
| IF-MIB::ifHCOutOctets | 1.3.6.1.2.1.31.1.1.1.10 | same | Counter64 | octets → ×8 bps | ifIndex | OK |
| IF-MIB::ifHighSpeed | 1.3.6.1.2.1.31.1.1.1.15 | same | Gauge32 | Mbit/s → KB ×1000000 bps | ifIndex | OK |
| IF-MIB::ifAlias | 1.3.6.1.2.1.31.1.1.1.18 | same | DisplayString (0..64) | | ifIndex | OK |
| BGP4-MIB::bgpPeerState | 1.3.6.1.2.1.15.3.1.2 | same | INTEGER | idle(1) connect(2) active(3) opensent(4) openconfirm(5) established(6) | bgpPeerRemoteAddr | OK |
| BGP4-MIB::bgpPeerFsmEstablishedTransitions | 1.3.6.1.2.1.15.3.1.15 | same | Counter32 | | bgpPeerRemoteAddr | OK |
| OSPF-MIB::ospfNbrState | 1.3.6.1.2.1.14.10.1.6 | same | INTEGER | down(1) attempt(2) init(3) twoWay(4) exchangeStart(5) exchange(6) loading(7) full(8) | ospfNbrIpAddr, ospfNbrAddressLessIndex | OK |
| LLDP-MIB::lldpRemSysName (name only, in a `correlation.py` comment) | none | 1.0.8802.1.1.2.1.4.1.1.9 | SnmpAdminString (0..255) | | lldpRemTimeMark, lldpRemLocalPortNum, lldpRemIndex | OK (name exists) |

### Cisco (enterprises 9)

| Object | Repo OID | MIB OID | Type | Units | Index | Result |
|---|---|---|---|---|---|---|
| CISCO-CDP-MIB::cdpCacheDeviceId (name only, comment) | none | 1.3.6.1.4.1.9.9.23.1.2.1.1.6 | DisplayString | | cdpCacheIfIndex, cdpCacheDeviceIndex | OK (name exists) |
| CISCO-PROCESS-MIB::cpmCPUTotal1minRev | …109.1.1.1.1.7 (KB note) | 1.3.6.1.4.1.9.9.109.1.1.1.1.7 | Gauge32 (0..100) | percent | cpmCPUTotalIndex | OK |
| CISCO-PROCESS-MIB::cpmCPUTotal5minRev | 1.3.6.1.4.1.9.9.109.1.1.1.1.8 | same | Gauge32 (0..100) | percent | cpmCPUTotalIndex | OK |
| CISCO-MEMORY-POOL-MIB::ciscoMemoryPoolUsed | 1.3.6.1.4.1.9.9.48.1.1.1.5 | same | Gauge32 | bytes | ciscoMemoryPoolType | OK |
| CISCO-MEMORY-POOL-MIB::ciscoMemoryPoolFree | 1.3.6.1.4.1.9.9.48.1.1.1.6 (KB note) | same | Gauge32 | bytes | ciscoMemoryPoolType | OK |
| CISCO-ENVMON-MIB::ciscoEnvMonTemperatureStatusValue | 1.3.6.1.4.1.9.9.13.1.3.1.3 | same | Gauge32 | degrees Celsius | ciscoEnvMonTemperatureStatusIndex | OK |
| CISCO-CONFIG-MAN-MIB::ccmHistory | 1.3.6.1.4.1.9.9.43.1.1 (`change_signals`) | same | subtree | | | FIXED: was used as a **prefix**, so .4 ccmHistoryMaxEventEntries, .5 ccmHistoryEventEntriesBumped and the .6 event table were also classed as config-change counters |
| CISCO-CONFIG-MAN-MIB::ccmHistoryRunningLastChanged.0 | 1.3.6.1.4.1.9.9.43.1.1.1.0 (test) | same | TimeTicks | | scalar | OK |
| CISCO-CONFIG-MAN-MIB::ccmHistoryStartupLastChanged.0 | now matched in `change_signals` | 1.3.6.1.4.1.9.9.43.1.1.3.0 | TimeTicks | | scalar | OK |

### Huawei (enterprises 2011)

| Object | Repo OID | MIB OID | Type | Units | Index | Result |
|---|---|---|---|---|---|---|
| HUAWEI-ENTITY-EXTENT-MIB::hwEntityCpuUsage | 1.3.6.1.4.1.2011.5.25.31.1.1.1.1.5 | same | Integer32 (0..100) | % | entPhysicalIndex | OK |
| HUAWEI-ENTITY-EXTENT-MIB::hwEntityMemUsage | 1.3.6.1.4.1.2011.5.25.31.1.1.1.1.7 | same | Integer32 (0..100) | % | entPhysicalIndex | OK |
| HUAWEI-ENTITY-EXTENT-MIB::hwEntityTemperature | 1.3.6.1.4.1.2011.5.25.31.1.1.1.1.11 | same | Integer32 | centigrade (DESCRIPTION) | entPhysicalIndex | OK |
| HUAWEI-CONFIG-MAN-MIB::hwCfgManEventlog (trap) | 1.3.6.1.4.1.2011.6.10.2.1 (`change_signals`) | same | NOTIFICATION-TYPE | "system configuration is changed" | | FIXED: the code labelled this OID `hwCfgChgNotify`; it is `hwCfgManEventlog`. Substring matching also caught .2.10–.2.15 (config-inconsistency traps). |
| HUAWEI-DATASYNC-MIB::hwCfgChgNotify (trap) | name only (`change_signals`, test) | 1.3.6.1.4.1.2011.5.25.191.3.1 | NOTIFICATION-TYPE | config change in period | | FIXED: the real OID is now matched too |
| HUAWEI-MIB::s5328C-EI-24S (sysObjectID in `test_monitor_assist.py`) | 1.3.6.1.4.1.2011.2.23.96 | `lanSw 96` = 1.3.6.1.4.1.2011.2.23.96 | OID value | | | OK |

### H3C / HPE Comware (enterprises 25506)

| Object | Repo OID | MIB OID | Type | Units | Index | Result |
|---|---|---|---|---|---|---|
| HH3C-ENTITY-EXT-MIB::hh3cEntityExtCpuUsage | 1.3.6.1.4.1.25506.2.6.1.1.1.1.6 | same | Integer32 (0..100) | % | hh3cEntityExtPhysicalIndex (= entPhysicalIndex) | OK |
| HH3C-ENTITY-EXT-MIB::hh3cEntityExtMemUsage | 1.3.6.1.4.1.25506.2.6.1.1.1.1.8 | same | Integer32 (0..100) | % | same | OK |
| HH3C-ENTITY-EXT-MIB::hh3cEntityExtTemperature | 1.3.6.1.4.1.25506.2.6.1.1.1.1.12 | same | Integer32 | no UNITS clause (°C by convention) | same | OK |

### Juniper (enterprises 2636)

| Object | Repo OID | MIB OID | Type | Units | Index | Result |
|---|---|---|---|---|---|---|
| JUNIPER-MIB::jnxOperatingTemp | …13.1.7 (KB note) | 1.3.6.1.4.1.2636.3.1.13.1.7 | Integer32 | Celsius (DESCRIPTION) | jnxOperatingContentsIndex, L1, L2, L3 | OK |
| JUNIPER-MIB::jnxOperatingCPU | 1.3.6.1.4.1.2636.3.1.13.1.8 | same | Gauge32 | % | same | OK |
| JUNIPER-MIB::jnxOperatingBuffer | 1.3.6.1.4.1.2636.3.1.13.1.11 | same | Gauge32 | % (buffer pool) | same | OK |

### Fortinet (enterprises 12356)

| Object | Repo OID | MIB OID | Type | Units | Index | Result |
|---|---|---|---|---|---|---|
| FORTINET-FORTIGATE-MIB::fgSysCpuUsage.0 | 1.3.6.1.4.1.12356.101.4.1.3.0 | same | Gauge32 (0..100) | % | scalar | OK |
| FORTINET-FORTIGATE-MIB::fgSysMemUsage.0 | 1.3.6.1.4.1.12356.101.4.1.4.0 | same | Gauge32 (0..100) | % | scalar | OK |
| FORTINET-FORTIGATE-MIB::fgSysSesCount.0 | 1.3.6.1.4.1.12356.101.4.1.8.0 | same | Gauge32 | sessions | scalar | OK |

### Enterprise numbers (sysObjectID prefixes, `1.3.6.1.4.1.<n>`)

| Vendor | Repo | MIB (file: node) | Result |
|---|---|---|---|
| Cisco | 9 | CISCO-SMI: `cisco` = enterprises 9 | OK |
| Huawei | 2011 | HUAWEI-MIB: `huawei` = enterprises 2011 | OK |
| H3C | 25506 | HH3C-OID-MIB: `hh3c` = enterprises 25506 | OK |
| Juniper | 2636 | JUNIPER-SMI: enterprises 2636 | OK |
| Fortinet | 12356 | FORTINET-CORE-MIB: enterprises 12356 | OK |
| Arista | 30065 | ARISTA-SMI-MIB: enterprises 30065 | OK |
| MikroTik | 14988 | MIKROTIK-MIB: `mikrotik` = enterprises 14988 | OK |
| Ruijie | 4881 (added) | RUIJIE-SMI: `ruijie` = enterprises 4881 | OK |
| ZTE | 3902 (added) | ZXR10-MIB / ZTE-AN-SMI: `zte` = enterprises 3902 | OK |
| Hillstone | 28557 (added) | HILLSTONE-SMI: enterprises 28557 | OK |
| Palo Alto | 25461 (added) | PAN-GLOBAL-REG: enterprises 25461 | OK |
| Check Point | 2620 (added) | CHECKPOINT-MIB: enterprises 2620 | OK |
| Maipu | 5651 (added) | MAIPU-SMI: enterprises 5651 | OK |
| Sangfor | none | no public MIB | NOT ASSERTED (see Unverified) |

### Zabbix 7.0 item key / SNMP OID field syntax

| Check | Finding | Result |
|---|---|---|
| SNMP OID field formats | 7.0 accepts a plain OID, `get[OID]` (async single value) and `walk[OID1,OID2,...]` (bulk). LLD rules may use the legacy `discovery[{#MACRO},oid,...]` in the **SNMP OID field**. `snmp[get,...]` is not a Zabbix construct, and the repo never uses it. | OK |
| Item keys | Free-form for SNMP items. KB keys follow the naming of the official templates (`net.if.in[ifHCInOctets.{#SNMPINDEX}]`, `system.cpu.util[...]`, …). | OK |
| KB "interface name / alias" entry | `discovery[{#IFNAME},…]` sat in the **key** field | FIXED: key is now `net.if.discovery`, and the `discovery[...]` / `walk[]` + "SNMP walk to JSON" text moved to the note |
| LLD prompt (`detection_rule_assist.py`) | Example LLD *key* showed `discovery[{#IFNAME},…]` | FIXED: the key is now a plain name, and `discovery[]`/`walk[]` are shown under `snmp_oid` |
| Simple checks `icmpping[]`, `icmppingloss[]`, `icmppingsec[]`, `net.tcp.service[]` | Present in the 7.0 simple-checks page, parameter order OK | OK |
| Agent `net.if.in[if,<mode>]` (errors/dropped), `system.cpu.util`, `system.cpu.load[all,avg1]`, `vm.memory.size[pavailable]`, `net.if.discovery` | Present in the 7.0 agent key list | OK |
| KB note "utilisation = vm.memory.utilization" | `vm.memory.utilization` is not an agent key; official templates define it as a calculated item | FIXED: note rewritten |
| Internal `zabbix[host,snmp,available]` | Matches `zabbix[host,<type>,available]` | OK |

### Totals

- 59 rows checked: 22 standard objects, 24 vendor objects, 13 enterprise numbers.
- 59 resolve to the stated MIB OID. 0 OIDs are numerically wrong.
- 7 fixes. Two are code bugs: the Huawei trap name/OID pairing with substring over-match, and the Cisco ccmHistory prefix over-match. The rest are KB enum notes (2), the KB LLD key, the KB agent memory note, and the LLD prompt example.
- 1 vendor unverified: Sangfor. 1 vendor with coverage gaps: Maipu.

## Fixes made

1. `poc/backend/change_signals.py`
   - Huawei config-change trap detection now matches both real notifications:
     `1.3.6.1.4.1.2011.6.10.2.1` hwCfgManEventlog (HUAWEI-CONFIG-MAN-MIB) and
     `1.3.6.1.4.1.2011.5.25.191.3.1` hwCfgChgNotify (HUAWEI-DATASYNC-MIB). It
     matches by exact OID, so `.2.10`–`.2.15` (config-inconsistency traps) no
     longer count, and regex-escaped `snmptrap["1\.3\..."]` keys are handled.
     The item.get search patterns are now `hwCfg`, `2011.6.10.2.1` and
     `2011.5.25.191.3.1`.
   - The Cisco config counter matches only ccmHistoryRunningLastChanged (.1)
     and ccmHistoryStartupLastChanged (.3) instead of the whole
     `9.9.43.1.1` prefix.
2. `poc/backend/monitor_kb.json`: every entry now has `verified` and `source`
   fields (the MIB module, or the Zabbix manual page for non-SNMP keys). Also
   fixed: the LLD entry key, the complete ifOperStatus / ifAdminStatus enums,
   the expanded and verified enterprise list, and the agent memory note.
3. `poc/backend/detection_rule_assist.py`: `kb_verified` only counts KB entries
   with `verified: true`. The template prompt's enterprise list now includes
   Ruijie, ZTE, Hillstone, Palo Alto, Check Point and Maipu, all verified. The
   LLD prompt now separates the key from the SNMP OID field.
4. Tests:
   - New `poc/backend/tests/test_monitor_kb.py`: OID format, SNMP source is a
     MIB module, no `discovery[]/walk[]/get[]` in keys, no duplicate
     OIDs/keys/topics, well-formed OIDs in notes, and an unverified entry is
     never shown as `kb_verified`.
   - `test_change_signals.py`: new cases for both Huawei traps, the
     inconsistency-trap negative, and the Cisco .3 positive / .5 negative.

## Unverified / needs user input

- **Sangfor (深信服) AF**: there is no public MIB. The repo contains **no
  Sangfor OIDs, enterprise number or detection**, and none were added.
  Sangfor-specific monitoring needs the device MIB. Export it from the AF web
  UI (系统设置 → 下载 MIB 库) or get it from support.sangfor.com.cn, then add
  KB entries with `verified: false` until they are resolved against that file.
- **Maipu (迈普)**: LibreNMS has only `MAIPU-SMI` (enterprise 5651, verified)
  and `MPIOS-MIB` (199 objects: `sysCpuStatus`, `memoryTotalBytes`,
  `cpuTaskTable`, …). It has no entity, sensor or temperature MIB, and no
  per-board CPU/memory table like Huawei's. The product ships no Maipu object
  OIDs. Adding them needs the vendor's full MIB set.
- **ZTE, Hillstone, Palo Alto, Check Point, Ruijie**: only the enterprise
  numbers are used (all verified). No object OIDs ship, so there is nothing
  else to verify yet.

## Follow-ups

- `baseline/eol.py` detects the vendor from sysDescr text only. A sysObjectID
  prefix map, using the verified table above, would be more reliable for
  devices with terse sysDescr strings (Fortinet, Palo Alto, Hillstone).
- H3C `hh3cEntityExtTemperature` has no UNITS clause. Comware devices commonly
  return 65535 for "not supported", which is not stated in the MIB. Consider
  a "Discard value 65535" preprocessing hint after confirming it on a device.
- Re-run this check whenever `monitor_kb.json` gains entries: new entries
  start with `verified: false` and switch only after a `snmptranslate`
  resolution against a pinned MIB commit.
