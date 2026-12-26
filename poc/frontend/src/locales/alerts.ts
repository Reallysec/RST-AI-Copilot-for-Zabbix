// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 实时故障页（/alerts）。 */
export type AlertsKey =
  | 'title'
  | 'groupLabel'
  | 'groupAll'
  | 'investigateNoGroup'
  | 'secSummary'
  | 'secOverview'
  | 'secFeed'
  | 'secIngest'
  | 'reconnecting'
  | 'sumTotalDesc'
  | 'sumUrgentDesc'
  | 'sumOpenDesc'
  | 'sumStreamLive'
  | 'sumStreamPaused'
  | 'sumStreamDown'
  | 'live'
  | 'paused'
  | 'pausedOffTop'
  | 'kpiAlerts'
  | 'kpiAlertsUnit'
  | 'kpiUrgent'
  | 'kpiOpen'
  | 'kpiStream'
  | 'kpiNoisiest'
  | 'chartRate'
  | 'severityMix'
  | 'centerAlerts'
  | 'unitAlerts'
  | 'noAlertsInWindow'
  | 'statsError'
  | 'statsErrorDonut'
  | 'range1h'
  | 'range6h'
  | 'range24h'
  | 'range7d'
  | 'feedTitle'
  | 'countAlerts'
  | 'group'
  | 'pause'
  | 'resume'
  | 'filterSeverity'
  | 'filterAll'
  | 'rulePlaceholder'
  | 'clearRule'
  | 'openOnly'
  | 'views'
  | 'viewNamePlaceholder'
  | 'saveView'
  | 'deleteView'
  | 'confirmDeleteView'
  | 'picked'
  | 'ackSelected'
  | 'clearSelection'
  | 'selectAlert'
  | 'expandGroup'
  | 'collapseGroup'
  | 'statusProblem'
  | 'statusResolved'
  | 'statusAcked'
  | 'ackAlready'
  | 'originPoll'
  | 'originWebhook'
  | 'newAlerts'
  | 'noAlertsYet'
  | 'noMore'
  | 'loadMore'
  | 'errLoad'
  | 'errLoadMore'
  | 'ackDone'
  | 'ackFailed'
  | 'ackNoEvent'
  | 'ingestTitle'
  | 'pillPoll'
  | 'pillPollOn'
  | 'pillPollOff'
  | 'pillWebhook'
  | 'pillWebhookOn'
  | 'pillWebhookOff'
  | 'pillScopeError'
  | 'pillSummarySkipped'
  | 'pillSummarySkippedHint'
  | 'pillWhitelistDropped'
  | 'pillWhitelistDroppedHint'
  | 'pollTitle'
  | 'pollDesc'
  | 'pollInterval'
  | 'pollGroups'
  | 'pollGroupsAll'
  | 'pollLastTick'
  | 'pollCursor'
  | 'pollLastError'
  | 'pollEnvHint'
  | 'webhookTitle'
  | 'webhookDesc'
  | 'webhookOffHint'
  | 'webhookStep1'
  | 'webhookStep2'
  | 'webhookStep3'
  | 'webhookStep4'
  | 'webhookUrl'
  | 'downloadMediaType'
  | 'errLoadIngest'
  | 'rowSummary'
  | 'rowSummarySkipped'
  | 'rowTrigger'
  | 'rowTriggerId'
  | 'rowEventId'
  | 'rowHost'
  | 'rowTime'
  | 'rowStatus'
  | 'rowResolvedAt'
  | 'rowOrigin'
  | 'rowIngestedAt'
  | 'hostContext'
  | 'resolving'
  | 'noHostContext'
  | 'hostEnabled'
  | 'hostDisabled'
  | 'hostMaintenance'
  | 'hostGroups'
  | 'hostInterfaces'
  | 'hostInventory'
  | 'hostRecentProblems'
  | 'ifAvailable'
  | 'ifUnavailable'
  | 'ifUnknown'
  | 'rawJson'
  | 'investigate'
  | 'investigateTitle'
  | 'sendToTriage'
  | 'sendToTriageTitle'
  | 'triageSourceNote'
  | 'openInZabbix'
  | 'openHostProblems'
  | 'ackInZabbix'
  | 'copyEventId'

export const alertsCopy = {
  zh: {
    title: '实时故障',
    groupLabel: '主机组',
    groupAll: '全部主机组',
    investigateNoGroup: '这台主机不在任何允许查询的主机组里（主机组白名单），无法深入调查。',
    secSummary: '告警摘要',
    secOverview: '告警概览',
    secFeed: '告警流',
    secIngest: '告警接入',
    reconnecting: '重连中',
    sumTotalDesc: '{range}内的故障告警',
    sumUrgentDesc: '严重 / 灾难级',
    sumOpenDesc: '已加载 {n} 条中尚未恢复',
    sumStreamLive: '新故障会实时出现在列表顶部',
    sumStreamPaused: '已暂停，新告警暂存在缓冲区',
    sumStreamDown: '连接断开，浏览器会自动重连',
    live: '实时',
    paused: '已暂停',
    pausedOffTop: '已滚离顶部，新告警暂存',
    kpiAlerts: '告警数',
    kpiAlertsUnit: '条',
    kpiUrgent: '严重以上',
    kpiOpen: '未恢复',
    kpiStream: '实时推送',
    kpiNoisiest: '最吵的触发器',
    chartRate: '告警到达速率',
    severityMix: '严重度分布',
    centerAlerts: '条告警',
    unitAlerts: '条告警',
    noAlertsInWindow: '这段时间内没有告警',
    statsError: '统计读取失败：{err}',
    statsErrorDonut: '统计读取失败',
    range1h: '近 1 小时',
    range6h: '近 6 小时',
    range24h: '近 24 小时',
    range7d: '近 7 天',
    feedTitle: '告警流',
    countAlerts: '已加载 {n} 条',
    group: '合并重复',
    pause: '暂停',
    resume: '继续',
    filterSeverity: '严重度',
    filterAll: '全部',
    rulePlaceholder: '搜索触发器',
    clearRule: '清除触发器筛选',
    openOnly: '只看未恢复',
    views: '视图',
    viewNamePlaceholder: '视图名',
    saveView: '保存当前视图',
    deleteView: '删除视图 {name}',
    confirmDeleteView: '删除视图「{name}」？删除后无法恢复。',
    picked: '已选 {n} 条',
    ackSelected: '在 Zabbix 中确认',
    clearSelection: '取消选择',
    selectAlert: '选择这条告警',
    expandGroup: '展开',
    collapseGroup: '收起',
    statusProblem: '故障中',
    statusResolved: '已恢复',
    statusAcked: '已确认',
    ackAlready: '所选故障都已经确认过了',
    originPoll: '轮询',
    originWebhook: 'Webhook',
    newAlerts: '{n} 条新告警',
    noAlertsYet: '还没有告警。确认下方「告警接入」里的轮询已开启，或已配置 Zabbix Webhook 媒介。',
    noMore: '没有更多了',
    loadMore: '加载更多',
    errLoad: '告警读取失败',
    errLoadMore: '加载更早的告警失败',
    ackDone: '已在 Zabbix 中确认 {n} 个故障事件',
    ackFailed: '确认失败：{err}',
    ackNoEvent: '所选告警没有 Zabbix 事件 ID，无法确认',
    ingestTitle: '告警接入',
    pillPoll: '轮询',
    pillPollOn: '已开启',
    pillPollOff: '未开启',
    pillWebhook: 'Webhook',
    pillWebhookOn: '已启用',
    pillWebhookOff: '未启用',
    pillScopeError: '主机组范围有误',
    pillSummarySkipped: '{n} 条未生成摘要',
    pillSummarySkippedHint: '一批告警超出了 {budget} 秒的摘要预算，这些告警照常入库，只是没有 AI 摘要。',
    pillWhitelistDropped: '已丢弃 {n} 条（不在白名单内）',
    pillWhitelistDroppedHint: 'Webhook 推来的告警所在主机不属于主机组白名单（RST_INDEX_WHITELIST），接入时直接丢弃，不入库。计数从网关启动起算。',
    pollTitle: '轮询拉取（event.get）',
    pollDesc: '网关按间隔从 Zabbix 拉取新的故障事件，并回扫已恢复、已确认的事件。',
    pollInterval: '轮询间隔',
    pollGroups: '主机组范围',
    pollGroupsAll: '全部主机组',
    pollLastTick: '最近一次轮询',
    pollCursor: '事件游标',
    pollLastError: '最近错误',
    pollEnvHint: '轮询参数由网关环境变量设置（RST_ALERT_INGEST_POLL、RST_ALERT_INGEST_INTERVAL_SECONDS、RST_ALERT_INGEST_GROUPS），修改后重启网关生效。',
    webhookTitle: 'Webhook 推送（Zabbix 媒介）',
    webhookDesc: 'Zabbix 触发动作时立即把故障和恢复消息推到网关，零轮询延迟。',
    webhookOffHint: '网关未设置 RST_ALERT_WEBHOOK_SECRET，接收端点当前拒绝所有推送。',
    webhookStep1: '在网关设置环境变量 RST_ALERT_WEBHOOK_SECRET（一段随机字符串）并重启。',
    webhookStep2: '在 Zabbix 的「告警 → 媒介」中导入下面的媒介类型文件。',
    webhookStep3: '编辑媒介「RST Copilot」：URL 填下方地址，Token 填上一步的 secret；网关设置了 RST_GATEWAY_SHARED_SECRET 时填入 GatewayToken，否则留空。',
    webhookStep4: '给一个专用用户（例如 rst-copilot）添加该媒介，再建一个触发器动作：操作和恢复操作都「发送消息」给该用户。',
    webhookUrl: '推送地址',
    downloadMediaType: '下载媒介类型',
    errLoadIngest: '接入状态读取失败',
    rowSummary: 'AI 摘要',
    rowSummarySkipped: '超出摘要预算，未生成',
    rowTrigger: '触发器',
    rowTriggerId: '触发器 ID',
    rowEventId: '事件 ID',
    rowHost: '设备',
    rowTime: '发生时间',
    rowStatus: '状态',
    rowResolvedAt: '恢复时间',
    rowOrigin: '接入方式',
    rowIngestedAt: '入库时间',
    hostContext: '设备信息',
    resolving: '正在读取设备信息…',
    noHostContext: '在 Zabbix 中找不到这台设备',
    hostEnabled: '监控中',
    hostDisabled: '已停用',
    hostMaintenance: '维护中',
    hostGroups: '主机组',
    hostInterfaces: '接口',
    hostInventory: '资产信息',
    hostRecentProblems: '这台设备的当前故障',
    ifAvailable: '可用',
    ifUnavailable: '不可用',
    ifUnknown: '未知',
    rawJson: '原始数据',
    investigate: '故障调查',
    investigateTitle: '让 AI 结合这台设备前后的故障、监控数据分析根因',
    sendToTriage: '送去研判',
    sendToTriageTitle: '把这条告警带到批量研判页',
    triageSourceNote: '来自实时故障：{name}',
    openInZabbix: '在 Zabbix 中打开',
    openHostProblems: '设备故障列表',
    ackInZabbix: '确认故障',
    copyEventId: '复制事件 ID',
  },
  en: {
    title: 'Live problems',
    groupLabel: 'Host group',
    groupAll: 'All host groups',
    investigateNoGroup: 'This host is in no host group you are allowed to query (host-group whitelist), so it cannot be investigated.',
    secSummary: 'Alert summary',
    secOverview: 'Alert overview',
    secFeed: 'Alert feed',
    secIngest: 'Alert ingestion',
    reconnecting: 'Reconnecting',
    sumTotalDesc: 'Problem alerts in the {range}',
    sumUrgentDesc: 'High / disaster',
    sumOpenDesc: 'Still open out of {n} loaded',
    sumStreamLive: 'New problems appear at the top as they happen',
    sumStreamPaused: 'Paused; new alerts are buffered',
    sumStreamDown: 'Disconnected; the browser reconnects automatically',
    live: 'Live',
    paused: 'Paused',
    pausedOffTop: 'Scrolled away from the top; new alerts are buffered',
    kpiAlerts: 'Alerts',
    kpiAlertsUnit: 'alerts',
    kpiUrgent: 'High or above',
    kpiOpen: 'Still open',
    kpiStream: 'Live stream',
    kpiNoisiest: 'Noisiest trigger',
    chartRate: 'Alert arrival rate',
    severityMix: 'Severity mix',
    centerAlerts: 'alerts',
    unitAlerts: 'alerts',
    noAlertsInWindow: 'No alerts in this window',
    statsError: 'Could not load statistics: {err}',
    statsErrorDonut: 'Could not load statistics',
    range1h: 'last hour',
    range6h: 'last 6 hours',
    range24h: 'last 24 hours',
    range7d: 'last 7 days',
    feedTitle: 'Alert feed',
    countAlerts: '{n} loaded',
    group: 'Merge repeats',
    pause: 'Pause',
    resume: 'Resume',
    filterSeverity: 'Severity',
    filterAll: 'All',
    rulePlaceholder: 'Search triggers',
    clearRule: 'Clear trigger filter',
    openOnly: 'Open only',
    views: 'Views',
    viewNamePlaceholder: 'View name',
    saveView: 'Save current view',
    deleteView: 'Delete view {name}',
    confirmDeleteView: 'Delete view "{name}"? This cannot be undone.',
    picked: '{n} selected',
    ackSelected: 'Acknowledge in Zabbix',
    clearSelection: 'Clear selection',
    selectAlert: 'Select this alert',
    expandGroup: 'Expand',
    collapseGroup: 'Collapse',
    statusProblem: 'Problem',
    statusResolved: 'Resolved',
    statusAcked: 'Acknowledged',
    ackAlready: 'Those problems are already acknowledged',
    originPoll: 'Polling',
    originWebhook: 'Webhook',
    newAlerts: '{n} new alerts',
    noAlertsYet: 'No alerts yet. Check that polling is on under "Alert ingestion" below, or that the Zabbix webhook media type is configured.',
    noMore: 'No more alerts',
    loadMore: 'Load more',
    errLoad: 'Could not load alerts',
    errLoadMore: 'Could not load older alerts',
    ackDone: 'Acknowledged {n} problem events in Zabbix',
    ackFailed: 'Acknowledge failed: {err}',
    ackNoEvent: 'The selected alerts have no Zabbix event ID to acknowledge',
    ingestTitle: 'Alert ingestion',
    pillPoll: 'Polling',
    pillPollOn: 'on',
    pillPollOff: 'off',
    pillWebhook: 'Webhook',
    pillWebhookOn: 'enabled',
    pillWebhookOff: 'disabled',
    pillScopeError: 'Host group scope error',
    pillSummarySkipped: '{n} without summary',
    pillSummarySkippedHint: 'A batch exceeded the {budget}s summary budget. Those alerts are stored as usual, just without an AI summary.',
    pillWhitelistDropped: '{n} dropped (outside the allowlist)',
    pillWhitelistDroppedHint: 'Webhook alerts whose host is outside the host-group allowlist (RST_INDEX_WHITELIST) are dropped at ingest and never stored. Counted since the gateway started.',
    pollTitle: 'Polling (event.get)',
    pollDesc: 'The gateway pulls new problem events from Zabbix on an interval and sweeps for recovered and acknowledged ones.',
    pollInterval: 'Interval',
    pollGroups: 'Host group scope',
    pollGroupsAll: 'All host groups',
    pollLastTick: 'Last poll',
    pollCursor: 'Event cursor',
    pollLastError: 'Last error',
    pollEnvHint: 'Polling is configured through gateway environment variables (RST_ALERT_INGEST_POLL, RST_ALERT_INGEST_INTERVAL_SECONDS, RST_ALERT_INGEST_GROUPS); restart the gateway after changing them.',
    webhookTitle: 'Webhook push (Zabbix media type)',
    webhookDesc: 'Zabbix pushes problem and recovery messages to the gateway as soon as an action fires, with no polling delay.',
    webhookOffHint: 'RST_ALERT_WEBHOOK_SECRET is not set on the gateway, so the endpoint currently rejects every push.',
    webhookStep1: 'Set RST_ALERT_WEBHOOK_SECRET (a random string) on the gateway and restart it.',
    webhookStep2: 'In Zabbix, import the media type file below under Alerts → Media types.',
    webhookStep3: 'Edit the "RST Copilot" media type: set URL to the address below and Token to the secret; fill GatewayToken if the gateway sets RST_GATEWAY_SHARED_SECRET, otherwise leave it empty.',
    webhookStep4: 'Add the media to a dedicated user (e.g. rst-copilot), then create a trigger action whose operations and recovery operations send a message to that user.',
    webhookUrl: 'Push URL',
    downloadMediaType: 'Download media type',
    errLoadIngest: 'Could not load ingestion status',
    rowSummary: 'AI summary',
    rowSummarySkipped: 'Skipped: over the summary budget',
    rowTrigger: 'Trigger',
    rowTriggerId: 'Trigger ID',
    rowEventId: 'Event ID',
    rowHost: 'Device',
    rowTime: 'Occurred at',
    rowStatus: 'Status',
    rowResolvedAt: 'Resolved at',
    rowOrigin: 'Ingested via',
    rowIngestedAt: 'Stored at',
    hostContext: 'Device context',
    resolving: 'Loading device context…',
    noHostContext: 'This device was not found in Zabbix',
    hostEnabled: 'Monitored',
    hostDisabled: 'Disabled',
    hostMaintenance: 'In maintenance',
    hostGroups: 'Host groups',
    hostInterfaces: 'Interfaces',
    hostInventory: 'Inventory',
    hostRecentProblems: 'Open problems on this device',
    ifAvailable: 'available',
    ifUnavailable: 'unavailable',
    ifUnknown: 'unknown',
    rawJson: 'Raw data',
    investigate: 'Problem investigation',
    investigateTitle: 'Let AI analyze the root cause using nearby problems and monitoring data on this device',
    sendToTriage: 'Send to triage',
    sendToTriageTitle: 'Bring this alert to the batch triage page',
    triageSourceNote: 'From live problems: {name}',
    openInZabbix: 'Open in Zabbix',
    openHostProblems: 'Device problems',
    ackInZabbix: 'Acknowledge',
    copyEventId: 'Copy event ID',
  },
} satisfies Bundle<AlertsKey>
