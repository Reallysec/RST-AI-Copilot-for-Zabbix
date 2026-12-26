// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 网络态势页（/posture）+ components/posture/*。 */
export type PostureKey =
  | 'title'
  | 'pause'
  | 'resume'
  | 'groupLabel'
  | 'groupAll'
  | 'rangeLabel'
  | 'updatedAt'
  | 'truncated'
  | 'secKpi'
  | 'secTimeline'
  | 'secLists'
  | 'kpiProblemsTitle'
  | 'kpiProblemsLabel'
  | 'kpiUrgentBadge'
  | 'kpiClearBadge'
  | 'kpiUnreachableTitle'
  | 'kpiUnreachableLabel'
  | 'kpiLinksTitle'
  | 'kpiLinksLabel'
  | 'kpiLinksNone'
  | 'kpiFlapTitle'
  | 'kpiFlapLabel'
  | 'kpiNeedsWork'
  | 'timelineTitle'
  | 'severityMix'
  | 'unitProblems'
  | 'unitEvents'
  | 'noProblems'
  | 'noEventsInWindow'
  | 'noisyTitle'
  | 'noisyMeta'
  | 'flapTitle'
  | 'flapMeta'
  | 'flapEmpty'
  | 'unreachableTitle'
  | 'unreachableEmpty'
  | 'busyLinksTitle'
  | 'busyLinksEmpty'
  | 'recentTitle'
  | 'recentSearch'
  | 'recentFailed'
  | 'recentFailedEmpty'
  | 'colSeverity'
  | 'colTrigger'
  | 'colHost'
  | 'colTime'
  | 'clearSearch'

export const postureCopy = {
  zh: {
    title: '网络态势',
    pause: '暂停刷新',
    resume: '恢复刷新',
    groupLabel: '主机组',
    groupAll: '全部主机组',
    rangeLabel: '时间窗',
    updatedAt: '数据更新于 {time}',
    truncated: '窗口内故障事件超过 1 万条，时间线和排行只统计了最近的 1 万条。',
    secKpi: '关键指标',
    secTimeline: '故障时间线与严重度分布',
    secLists: '排行与最新告警',
    kpiProblemsTitle: '当前故障',
    kpiProblemsLabel: '其中 {n} 条未确认',
    kpiUrgentBadge: '{n} 条严重以上',
    kpiClearBadge: '无严重故障',
    kpiUnreachableTitle: '不可达设备',
    kpiUnreachableLabel: '共监控 {n} 台设备',
    kpiLinksTitle: '高负载链路',
    kpiLinksLabel: '利用率 ≥ {pct}%，共 {n} 条链路',
    kpiLinksNone: '没有带速率的接口监控项',
    kpiFlapTitle: '抖动接口',
    kpiFlapLabel: '窗口内反复 down/up 的接口',
    kpiNeedsWork: '需处理',
    timelineTitle: '故障时间线',
    severityMix: '当前故障严重度',
    unitProblems: '条故障',
    unitEvents: '次故障',
    noProblems: '当前没有未恢复的故障',
    noEventsInWindow: '这段时间内没有故障事件',
    noisyTitle: '最吵的触发器',
    noisyMeta: '{host} · 触发 {n} 次',
    flapTitle: '抖动最多的接口',
    flapMeta: '{host} · 抖动 {n} 次',
    flapEmpty: '这段时间内没有接口抖动',
    unreachableTitle: '不可达设备',
    unreachableEmpty: '所有设备都可达',
    busyLinksTitle: '高负载链路',
    busyLinksEmpty: '没有超过阈值的链路',
    recentTitle: '最新告警',
    recentSearch: '搜索触发器或设备',
    recentFailed: '最新告警没有刷新成功，下面仍是上次的结果。',
    recentFailedEmpty: '最新告警加载失败。',
    colSeverity: '严重度',
    colTrigger: '触发器',
    colHost: '设备',
    colTime: '时间',
    clearSearch: '清除搜索',
  },
  en: {
    title: 'Network posture',
    pause: 'Pause refresh',
    resume: 'Resume refresh',
    groupLabel: 'Host group',
    groupAll: 'All host groups',
    rangeLabel: 'Window',
    updatedAt: 'Updated at {time}',
    truncated: 'More than 10,000 problem events in this window; the timeline and rankings only count the latest 10,000.',
    secKpi: 'Key metrics',
    secTimeline: 'Problem timeline and severity mix',
    secLists: 'Rankings and latest alerts',
    kpiProblemsTitle: 'Open problems',
    kpiProblemsLabel: '{n} unacknowledged',
    kpiUrgentBadge: '{n} high or above',
    kpiClearBadge: 'No high problems',
    kpiUnreachableTitle: 'Unreachable devices',
    kpiUnreachableLabel: 'Out of {n} monitored devices',
    kpiLinksTitle: 'Busy links',
    kpiLinksLabel: 'Utilization ≥ {pct}% of {n} {n|link|links}',
    kpiLinksNone: 'No interface items with a speed',
    kpiFlapTitle: 'Flapping interfaces',
    kpiFlapLabel: 'Interfaces going down/up repeatedly',
    kpiNeedsWork: 'Needs attention',
    timelineTitle: 'Problem timeline',
    severityMix: 'Open problems by severity',
    unitProblems: 'problems',
    unitEvents: 'problem events',
    noProblems: 'No open problems right now',
    noEventsInWindow: 'No problem events in this window',
    noisyTitle: 'Noisiest triggers',
    noisyMeta: '{host} · fired {n} {n|time|times}',
    flapTitle: 'Most flapping interfaces',
    flapMeta: '{host} · flapped {n} {n|time|times}',
    flapEmpty: 'No interface flapping in this window',
    unreachableTitle: 'Unreachable devices',
    unreachableEmpty: 'All devices are reachable',
    busyLinksTitle: 'Busy links',
    busyLinksEmpty: 'No links above the threshold',
    recentTitle: 'Latest alerts',
    recentSearch: 'Search trigger or device',
    recentFailed: 'Latest alerts did not refresh. The rows below are from the last successful load.',
    recentFailedEmpty: 'Could not load the latest alerts.',
    colSeverity: 'Severity',
    colTrigger: 'Trigger',
    colHost: 'Device',
    colTime: 'Time',
    clearSearch: 'Clear search',
  },
} satisfies Bundle<PostureKey>
