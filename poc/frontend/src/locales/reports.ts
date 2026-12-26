// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 运维报告页（/reports）：运维报告 / SLA / 巡检报告三个页签。 */
export type ReportsKey =
  | 'title'
  | 'tabOps'
  | 'tabSla'
  | 'tabInspection'
  | 'secPeriod'
  | 'periodDaily'
  | 'periodDailyHint'
  | 'periodWeekly'
  | 'periodWeeklyHint'
  | 'periodMonthly'
  | 'periodMonthlyHint'
  | 'selected'
  | 'regenerate'
  | 'emptyPick'
  | 'generating'
  | 'legacyBody'
  | 'reportRange'
  | 'degradedTitle'
  | 'secExec'
  | 'kpiProblems'
  | 'kpiProblemsHint'
  | 'kpiMttr'
  | 'kpiMttrHint'
  | 'kpiAvailability'
  | 'kpiAvailabilityHint'
  | 'kpiBusyLinks'
  | 'kpiBusyLinksHint'
  | 'severityMix'
  | 'centerProblems'
  | 'noProblems'
  | 'topTriggers'
  | 'topHosts'
  | 'times'
  | 'noData'
  | 'linksTitle'
  | 'linksDesc'
  | 'colHost'
  | 'colInterface'
  | 'colSpeed'
  | 'colInP95'
  | 'colOutP95'
  | 'colUtil'
  | 'colDaysLeft'
  | 'linksEmpty'
  | 'forecastTitle'
  | 'forecastDesc'
  | 'forecastEmpty'
  | 'daysLeft'
  | 'availabilityTitle'
  | 'availabilityDesc'
  | 'availabilityAllUp'
  | 'slaTitle'
  | 'colService'
  | 'colSli'
  | 'colSlo'
  | 'colDowntime'
  | 'colMet'
  | 'slaMet'
  | 'slaMissed'
  | 'slaNoSlo'
  | 'slaEmpty'
  | 'slaPeriod'
  | 'slaPicker'
  | 'slaAll'
  | 'slaLoading'
  | 'aiTitle'
  | 'aiCalls'
  | 'aiSuccessRate'
  | 'aiUsers'
  | 'aiAvgDuration'
  | 'aiByAction'
  | 'aiTopUsers'
  | 'markdownTitle'
  | 'downloadMd'
  | 'archiveTitle'
  | 'archiveEmpty'
  | 'archiveLocked'
  | 'archiveCalls'
  | 'readingReport'
  | 'inspectionTitle'
  | 'inspectionEmpty'
  | 'colTask'
  | 'colCreated'
  | 'colStatus'
  | 'colSeverityMax'
  | 'colFindings'
  | 'backToList'
  | 'findings'
  | 'severityMax'
  | 'count'
  | 'licenseLabel'

export const reportsCopy = {
  zh: {
    title: '运维报告',
    tabOps: '运维报告',
    tabSla: 'SLA',
    tabInspection: '巡检报告',
    secPeriod: '选择报告周期',
    periodDaily: '日报',
    periodDailyHint: '过去 24 小时',
    periodWeekly: '周报',
    periodWeeklyHint: '过去 7 天',
    periodMonthly: '月报',
    periodMonthlyHint: '过去 30 天，含 SLA',
    selected: '当前',
    regenerate: '重新生成',
    emptyPick: '选择一个周期，生成链路容量、故障统计、可用性和 AI 用量的运维报告。',
    generating: '正在从 Zabbix 汇总链路、故障和可用性数据…',
    legacyBody: '网关版本较旧，只返回了 AI 用量摘要；完整内容见下方 Markdown 正文。',
    reportRange: '{start} → {end} · 生成于 {generated}',
    degradedTitle: '本报告数据不完整，以下数据源读取失败，相关数字是占位零值：',
    secExec: '执行摘要',
    kpiProblems: '故障数',
    kpiProblemsHint: '{open} 条未恢复 · {ack} 条已确认',
    kpiMttr: '平均恢复时长',
    kpiMttrHint: '平均确认时长 {mtta}',
    kpiAvailability: '平均可用性',
    kpiAvailabilityHint: '基于 ICMP ping，{n} 台设备',
    kpiBusyLinks: '高负载链路',
    kpiBusyLinksHint: 'P95 利用率 ≥ {pct}%，共 {n} 条链路',
    severityMix: '故障严重度',
    centerProblems: '个故障',
    noProblems: '这个周期内没有故障',
    topTriggers: '触发最多的触发器',
    topHosts: '故障最多的设备',
    times: '{n} 次',
    noData: '暂无数据',
    linksTitle: '链路容量 Top {n}',
    linksDesc: '按小时趋势的 P95 计算，取进出方向中较忙的一侧。',
    colHost: '设备',
    colInterface: '接口',
    colSpeed: '速率',
    colInP95: '入向 P95',
    colOutP95: '出向 P95',
    colUtil: '利用率',
    colDaysLeft: '预计跑满',
    linksEmpty: '没有找到带趋势数据的接口流量监控项（net.if.in / net.if.out）',
    forecastTitle: '容量预测',
    forecastDesc: '按线性趋势估算多久后达到 100% 利用率。',
    forecastEmpty: '预测期内没有链路会跑满',
    daysLeft: '{n} 天',
    availabilityTitle: '可用性最差的设备',
    availabilityDesc: 'ICMP ping 在周期内的可达比例。',
    availabilityAllUp: '所有设备在周期内都 100% 可达',
    slaTitle: 'SLA',
    colService: '服务',
    colSli: 'SLI',
    colSlo: 'SLO',
    colDowntime: '停机时长',
    colMet: '达标',
    slaMet: '达标',
    slaMissed: '未达标',
    slaNoSlo: '无目标',
    slaEmpty: 'Zabbix 中还没有配置 SLA（服务 → SLA）',
    slaPeriod: '统计周期',
    slaPicker: 'SLA',
    slaAll: '全部 SLA',
    slaLoading: '正在读取 SLA…',
    aiTitle: 'AI 用量',
    aiCalls: '调用次数',
    aiSuccessRate: '成功率',
    aiUsers: '使用人数',
    aiAvgDuration: '平均耗时',
    aiByAction: '按功能',
    aiTopUsers: '使用最多的人',
    markdownTitle: '报告正文',
    downloadMd: '下载 .md',
    archiveTitle: '定时报告归档',
    archiveEmpty: '还没有归档的定时报告。网关开启报告计划后会自动归档到这里。',
    archiveLocked: '定时生成和推送报告是企业版功能。在本页手动生成不受影响。',
    archiveCalls: '{n} 次调用',
    readingReport: '正在读取报告…',
    inspectionTitle: '巡检报告历史',
    inspectionEmpty: '还没有巡检报告。前往「巡检」手动运行一次，或等待定时任务执行。',
    colTask: '任务',
    colCreated: '生成时间',
    colStatus: '状态',
    colSeverityMax: '最高严重度',
    colFindings: '发现数',
    backToList: '返回列表',
    findings: '发现数',
    severityMax: '最高严重度',
    count: '{n} 条',
    licenseLabel: '授权',
  },
  en: {
    title: 'Reports',
    tabOps: 'Ops report',
    tabSla: 'SLA',
    tabInspection: 'Inspection reports',
    secPeriod: 'Choose a report period',
    periodDaily: 'Daily',
    periodDailyHint: 'Last 24 hours',
    periodWeekly: 'Weekly',
    periodWeeklyHint: 'Last 7 days',
    periodMonthly: 'Monthly',
    periodMonthlyHint: 'Last 30 days, with SLA',
    selected: 'Current',
    regenerate: 'Regenerate',
    emptyPick: 'Pick a period to generate a report on link capacity, problems, availability and AI usage.',
    generating: 'Aggregating link, problem and availability data from Zabbix…',
    legacyBody: 'This gateway is older and only returned the AI usage summary; see the Markdown body below.',
    reportRange: '{start} → {end} · generated {generated}',
    degradedTitle: 'This report is incomplete. These sources failed and their numbers are placeholder zeros:',
    secExec: 'Executive summary',
    kpiProblems: 'Problems',
    kpiProblemsHint: '{open} still open · {ack} acknowledged',
    kpiMttr: 'Mean time to resolve',
    kpiMttrHint: 'Mean time to acknowledge {mtta}',
    kpiAvailability: 'Average availability',
    kpiAvailabilityHint: 'ICMP ping across {n} {n|device|devices}',
    kpiBusyLinks: 'Busy links',
    kpiBusyLinksHint: 'P95 utilization ≥ {pct}% of {n} {n|link|links}',
    severityMix: 'Problem severity',
    centerProblems: 'problems',
    noProblems: 'No problems in this period',
    topTriggers: 'Most frequent triggers',
    topHosts: 'Devices with most problems',
    times: '{n} {n|time|times}',
    noData: 'No data',
    linksTitle: 'Link capacity top {n}',
    linksDesc: 'P95 of hourly trends, busier of the two directions.',
    colHost: 'Device',
    colInterface: 'Interface',
    colSpeed: 'Speed',
    colInP95: 'In P95',
    colOutP95: 'Out P95',
    colUtil: 'Utilization',
    colDaysLeft: 'Full in',
    linksEmpty: 'No interface traffic items with trend data (net.if.in / net.if.out) were found',
    forecastTitle: 'Capacity forecast',
    forecastDesc: 'Linear trend estimate of when each link reaches 100% utilization.',
    forecastEmpty: 'No link is forecast to fill up within the horizon',
    daysLeft: '{n} {n|day|days}',
    availabilityTitle: 'Least available devices',
    availabilityDesc: 'Share of the period the device answered ICMP ping.',
    availabilityAllUp: 'Every device was 100% reachable in this period',
    slaTitle: 'SLA',
    colService: 'Service',
    colSli: 'SLI',
    colSlo: 'SLO',
    colDowntime: 'Downtime',
    colMet: 'Met',
    slaMet: 'Met',
    slaMissed: 'Missed',
    slaNoSlo: 'No target',
    slaEmpty: 'No SLAs are configured in Zabbix yet (Services → SLA)',
    slaPeriod: 'Period',
    slaPicker: 'SLA',
    slaAll: 'All SLAs',
    slaLoading: 'Loading SLAs…',
    aiTitle: 'AI usage',
    aiCalls: 'Calls',
    aiSuccessRate: 'Success rate',
    aiUsers: 'Users',
    aiAvgDuration: 'Average latency',
    aiByAction: 'By feature',
    aiTopUsers: 'Top users',
    markdownTitle: 'Report body',
    downloadMd: 'Download .md',
    archiveTitle: 'Scheduled report archive',
    archiveEmpty: 'No archived reports yet. They appear here once the gateway report schedule is enabled.',
    archiveLocked: 'Generating and sending reports on a schedule is an Enterprise feature. You can still generate reports on this page.',
    archiveCalls: '{n} {n|call|calls}',
    readingReport: 'Loading report…',
    inspectionTitle: 'Inspection report history',
    inspectionEmpty: 'No inspection reports yet. Run one from Inspection, or wait for a scheduled task.',
    colTask: 'Task',
    colCreated: 'Generated',
    colStatus: 'Status',
    colSeverityMax: 'Highest severity',
    colFindings: 'Findings',
    backToList: 'Back to list',
    findings: 'Findings',
    severityMax: 'Highest severity',
    count: '{n} {n|item|items}',
    licenseLabel: 'license',
  },
} satisfies Bundle<ReportsKey>
