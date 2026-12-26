// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 分析记录页（/analysis）：故障调查与告警收敛的归档。 */
export type AnalysisKey =
  | 'title'
  | 'kindAll'
  | 'kindInvestigation'
  | 'kindTriage'
  | 'secFilter'
  | 'searchPlaceholder'
  | 'searchAria'
  | 'countMatched'
  | 'countTotal'
  | 'emptyFilteredTitle'
  | 'emptyFilteredDesc'
  | 'emptyTitle'
  | 'emptyDesc'
  | 'secList'
  | 'loadMore'
  | 'detailTriage'
  | 'detailInvestigation'
  | 'detailFallbackTitle'
  | 'askAboutSubject'
  | 'push'
  | 'pushing'
  | 'pushTitle'
  | 'okPushed'
  | 'warnNoTarget'
  | 'errPush'
  | 'followUpQuestion'
  | 'kindOther'
  | 'kindResultExplain'
  | 'detailNoRenderer'

export const analysisCopy = {
  zh: {
    title: '分析记录',
    kindAll: '全部',
    kindInvestigation: '调查',
    kindTriage: '收敛',
    secFilter: '筛选与搜索',
    searchPlaceholder: '搜索标题、摘要与设备…',
    searchAria: '搜索分析记录',
    countMatched: '匹配 {n} 条',
    countTotal: '共 {n} 条分析记录',
    emptyFilteredTitle: '没有匹配的记录',
    emptyFilteredDesc: '换个关键词，或把分类切回「全部」。',
    emptyTitle: '暂无分析记录',
    emptyDesc: '跑一次故障调查或告警收敛后出现。',
    secList: '记录列表',
    loadMore: '加载更多（还有 {n} 条）',
    detailTriage: '告警收敛',
    detailInvestigation: '故障调查',
    detailFallbackTitle: '分析记录',
    askAboutSubject: '追问这台设备',
    push: '推送',
    pushing: '推送中…',
    pushTitle: '把这条调查结论推给已配置的通知渠道',
    okPushed: '已推送到 {n} 个渠道',
    warnNoTarget: '没有满足严重度门槛的通知渠道，未推送（可在「对外通道」里配置）',
    errPush: '推送失败',
    followUpQuestion: '{value} 最近 24 小时有哪些问题',
    kindOther: '其他分析',
    kindResultExplain: '结果解读',
    detailNoRenderer: '这类记录没有专门的展示，下面是原始内容。',
  },
  en: {
    title: 'Investigations',
    kindAll: 'All',
    kindInvestigation: 'Investigation',
    kindTriage: 'Correlation',
    secFilter: 'Filter and search',
    searchPlaceholder: 'Search titles, summaries and devices…',
    searchAria: 'Search investigations',
    countMatched: '{n} matching',
    countTotal: '{n} {n|record|records}',
    emptyFilteredTitle: 'Nothing matches',
    emptyFilteredDesc: 'Try another term, or switch the category back to "All".',
    emptyTitle: 'No records yet',
    emptyDesc: 'One appears after you run a problem investigation or an alert correlation.',
    secList: 'Records',
    loadMore: 'Load more ({n} left)',
    detailTriage: 'Alert correlation',
    detailInvestigation: 'Problem investigation',
    detailFallbackTitle: 'Record',
    askAboutSubject: 'Ask about this device',
    push: 'Push',
    pushing: 'Pushing…',
    pushTitle: 'Send this finding to the configured notification channels',
    okPushed: 'Pushed to {n} {n|channel|channels}',
    warnNoTarget: 'No notification channel meets the severity threshold, so nothing was sent (set one up under Outbound channels)',
    errPush: 'Push failed',
    followUpQuestion: 'What problems has {value} had in the last 24 hours',
    kindOther: 'Other analysis',
    kindResultExplain: 'Result explanation',
    detailNoRenderer: 'This kind of record has no dedicated view; the raw content is shown below.',
  },
} satisfies Bundle<AnalysisKey>
