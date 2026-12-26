// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 拓扑页（/topology）：图、影响面、设备详情、远程诊断。 */
export type TopologyKey =
  | 'title'
  | 'refresh'
  | 'groupAll'
  | 'groupAria'
  | 'errLoad'
  | 'loading'
  | 'emptyTitle'
  | 'emptyDesc'
  | 'statNodes'
  | 'statEdges'
  | 'statIsolated'
  | 'legendTitle'
  | 'edgeMap'
  | 'edgeLldp'
  | 'edgeCdp'
  | 'edgeDependency'
  | 'legendSelected'
  | 'legendImpacted'
  | 'legendDisabled'
  | 'graphAria'
  | 'nodeAria'
  | 'nodeAriaDisabled'
  | 'nodeAriaImpacted'
  | 'noLinks'
  | 'noLinksHint'
  | 'pickNode'
  | 'pickNodeDesc'
  | 'closeDetail'
  | 'hostEnabled'
  | 'hostDisabled'
  | 'hostMaintenance'
  | 'openProblems'
  | 'openLatest'
  | 'secImpact'
  | 'impactLoading'
  | 'impactNone'
  | 'impactCount'
  | 'impactViaLink'
  | 'impactViaDependency'
  | 'impactRootsHint'
  | 'errImpact'
  | 'secProblems'
  | 'problemsNone'
  | 'problemAcked'
  | 'errHost'
  | 'secDiag'
  | 'diag_ping'
  | 'diag_traceroute'
  | 'diagPreparing'
  | 'diagRunning'
  | 'diagConfirmTitle'
  | 'diagConfirmBody'
  | 'diagConfirmExpires'
  | 'diagRun'
  | 'diagCancel'
  | 'diagOutput'
  | 'diagEmptyOutput'
  | 'errDiag'
  | 'diagUnavailable'

export const topologyCopy = {
  zh: {
    title: '拓扑',
    refresh: '刷新',
    groupAll: '全部主机组',
    groupAria: '按主机组筛选',
    errLoad: '加载拓扑失败',
    loading: '正在从 Zabbix 读取拓扑…',
    emptyTitle: '这个范围里没有设备',
    emptyDesc: '换一个主机组，或确认网关的 Zabbix API 账号对这些主机有读权限。',
    statNodes: '设备 {n}',
    statEdges: '连线 {n}',
    statIsolated: '无连线 {n}',
    legendTitle: '图例',
    edgeMap: 'Zabbix 地图连线',
    edgeLldp: 'LLDP 邻居',
    edgeCdp: 'CDP 邻居',
    edgeDependency: '触发器依赖（上游 → 下游）',
    legendSelected: '选中设备',
    legendImpacted: '受影响设备',
    legendDisabled: '已停用',
    graphAria: '网络拓扑图，{n} 台设备',
    nodeAria: '{name}，{ip}',
    nodeAriaDisabled: '{name}，{ip}，已停用',
    nodeAriaImpacted: '{base}，受影响',
    noLinks: '未发现链路',
    noLinksHint: '连线来自 Zabbix 地图、LLDP/CDP 邻居监控项和触发器依赖。三者都没有时，设备排在下方网格里。',
    pickNode: '选一台设备',
    pickNodeDesc: '点图上的设备查看当前故障、受影响范围，并发起远程诊断。',
    closeDetail: '关闭详情',
    hostEnabled: '监控中',
    hostDisabled: '已停用',
    hostMaintenance: '维护中',
    openProblems: '在 Zabbix 中查看故障',
    openLatest: '最新数据',
    secImpact: '影响面',
    impactLoading: '正在计算这台设备宕机的影响范围…',
    impactNone: '这台设备宕机不会切断其他设备',
    impactCount: '宕机将影响 {n} 台设备（图中已标出）',
    impactViaLink: '链路断开',
    impactViaDependency: '触发器依赖',
    impactRootsHint: '没有配置核心设备（RST_TOPOLOGY_ROOTS）时，按「剩下最大的那一片仍连通」估算。',
    errImpact: '影响面计算失败',
    secProblems: '当前故障',
    problemsNone: '没有未解决的故障',
    problemAcked: '已确认',
    errHost: '读取设备详情失败',
    secDiag: '远程诊断',
    diag_ping: 'Ping',
    diag_traceroute: 'Traceroute',
    diagPreparing: '准备中…',
    diagRunning: '执行中…',
    diagConfirmTitle: '确认执行 {script}？',
    diagConfirmBody: '将在 {runs_on} 上对 {host}（{ip}）执行 Zabbix 全局脚本「{script}」。',
    diagConfirmExpires: '确认令牌 {s} 秒内有效。',
    diagRun: '执行',
    diagCancel: '取消',
    diagOutput: '{action} 输出 · {host}',
    diagEmptyOutput: '（脚本没有输出）',
    errDiag: '远程诊断失败',
    diagUnavailable: '读取诊断动作失败',
  },
  en: {
    title: 'Topology',
    refresh: 'Refresh',
    groupAll: 'All host groups',
    groupAria: 'Filter by host group',
    errLoad: 'Could not load the topology',
    loading: 'Reading the topology from Zabbix…',
    emptyTitle: 'No devices in this scope',
    emptyDesc: 'Pick another host group, or check that the gateway’s Zabbix API account can read these hosts.',
    statNodes: '{n} {n|device|devices}',
    statEdges: '{n} {n|link|links}',
    statIsolated: '{n} unlinked',
    legendTitle: 'Legend',
    edgeMap: 'Zabbix map link',
    edgeLldp: 'LLDP neighbour',
    edgeCdp: 'CDP neighbour',
    edgeDependency: 'Trigger dependency (upstream → downstream)',
    legendSelected: 'Selected device',
    legendImpacted: 'Impacted device',
    legendDisabled: 'Disabled',
    graphAria: 'Network topology, {n} {n|device|devices}',
    nodeAria: '{name}, {ip}',
    nodeAriaDisabled: '{name}, {ip}, disabled',
    nodeAriaImpacted: '{base}, impacted',
    noLinks: 'No links found',
    noLinksHint: 'Links come from Zabbix maps, LLDP/CDP neighbour items and trigger dependencies; without any, devices are laid out in the grid below.',
    pickNode: 'Pick a device',
    pickNodeDesc: 'Click a device to see its open problems and blast radius, and to run remote diagnostics.',
    closeDetail: 'Close details',
    hostEnabled: 'Monitored',
    hostDisabled: 'Disabled',
    hostMaintenance: 'In maintenance',
    openProblems: 'Problems in Zabbix',
    openLatest: 'Latest data',
    secImpact: 'Blast radius',
    impactLoading: 'Working out what goes down with this device…',
    impactNone: 'Losing this device cuts off no other device',
    impactCount: 'Losing it affects {n} {n|device|devices} (highlighted on the graph)',
    impactViaLink: 'link cut',
    impactViaDependency: 'trigger dependency',
    impactRootsHint: 'Without core devices configured (RST_TOPOLOGY_ROOTS), the largest remaining piece is assumed to stay connected.',
    errImpact: 'Could not compute the blast radius',
    secProblems: 'Open problems',
    problemsNone: 'No open problems',
    problemAcked: 'Acknowledged',
    errHost: 'Could not load device details',
    secDiag: 'Remote diagnostics',
    diag_ping: 'Ping',
    diag_traceroute: 'Traceroute',
    diagPreparing: 'Preparing…',
    diagRunning: 'Running…',
    diagConfirmTitle: 'Run {script}?',
    diagConfirmBody: 'The Zabbix global script “{script}” will run on {runs_on} against {host} ({ip}).',
    diagConfirmExpires: 'The confirmation token is valid for {s} {s|second|seconds}.',
    diagRun: 'Run',
    diagCancel: 'Cancel',
    diagOutput: '{action} output · {host}',
    diagEmptyOutput: '(the script printed nothing)',
    errDiag: 'Remote diagnostics failed',
    diagUnavailable: 'Could not load diagnostic actions',
  },
} satisfies Bundle<TopologyKey>
