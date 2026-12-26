// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/*
 * 故障调查弹窗（InvestigationDialog，查询页 / 实时故障 / 告警收敛三处打开，分析记录页
 * 复用正文）和单行解读弹窗（ExplainLogDialog，查询结果表的「解读」）。
 * 字段对应 backend/investigate.py 与 backend/explain.py 的 _normalize 输出。
 */
export type AiDialogsKey =
  // 共用
  | 'close'
  | 'retry'
  // 故障调查
  | 'invTitle'
  | 'invFailed'
  | 'invLoading'
  | 'likelyFalsePositive'
  | 'agenticRounds'
  | 'contextCount'
  | 'secFalsePositive'
  | 'secTimeline'
  | 'secImpactChain'
  | 'secAffected'
  | 'secActions'
  | 'secTrace'
  | 'traceFailed'
  | 'traceHits'
  | 'degradedTitle'
  | 'degradedBody'
  | 'reportPending'
  | 'reportDone'
  | 'exportFailed'
  | 'exporting'
  | 'exportReport' | 'invBasicOnly'
  // 单行解读
  | 'expTitle'
  | 'expFallbackTitle'
  | 'expFailed'
  | 'expLoading'
  | 'openInInvestigation'
  | 'secKeyFields'
  | 'secIndicators'
  | 'secNextChecks'
  | 'labelConfidence'
  | 'labelAgentic'
  | 'labelFalsePositive'
  | 'invNoGroup'

export const aiDialogsCopy = {
  zh: {
    close: '关闭',
    retry: '重试',

    invTitle: '故障调查',
    invFailed: '调查失败',
    invLoading: 'AI 正在分析问题并拉取上下文（可能要 30-60 秒）…',
    likelyFalsePositive: '疑似误报',
    agenticRounds: '{n} 轮',
    contextCount: '上下文 {n} 条',
    secFalsePositive: '误报判定',
    secTimeline: '时间线',
    secImpactChain: '影响链',
    secAffected: '受影响对象',
    secActions: '处置建议',
    secTrace: '检索过程（agentic）',
    traceFailed: '失败',
    traceHits: '命中 {n} 条',
    degradedTitle: 'AI 结果降级',
    degradedBody: '这次没有拿到可用的模型结果，下方为占位内容，原因见第一段。',
    reportPending: '正在生成报告…',
    reportDone: '已下载 {size}',
    exportFailed: '导出失败',
    exporting: '导出中…',
    exportReport: '导出故障调查报告（Markdown）',
    invBasicOnly: '这是基础调查，只取一轮上下文。企业版由 AI 自主多轮取证。',

    expTitle: 'AI 解读',
    expFallbackTitle: '记录解读',
    expFailed: '解读失败',
    expLoading: 'AI 正在分析这条记录…',
    openInInvestigation: '在故障调查中打开',
    secKeyFields: '关键字段',
    secIndicators: '关注点',
    secNextChecks: '排查建议',
    labelConfidence: '置信度',
    labelAgentic: '智能体',
    labelFalsePositive: '误报',
    invNoGroup: '没有可用的主机组，无法调查。',
  },
  en: {
    close: 'Close',
    retry: 'Retry',

    invTitle: 'Problem investigation',
    invFailed: 'The investigation failed',
    invLoading: 'AI is analysing the problem and pulling context (this can take 30–60 s)…',
    likelyFalsePositive: 'Likely false positive',
    agenticRounds: '{n} {n|round|rounds}',
    contextCount: '{n} context {n|record|records}',
    secFalsePositive: 'False-positive verdict',
    secTimeline: 'Timeline',
    secImpactChain: 'Impact chain',
    secAffected: 'Affected objects',
    secActions: 'Recommended actions',
    secTrace: 'Lookup steps (agentic)',
    traceFailed: 'Failed',
    traceHits: '{n} {n|hit|hits}',
    degradedTitle: 'AI result degraded',
    degradedBody: 'No usable model result this time, so a placeholder is shown below. The first paragraph says why.',
    reportPending: 'Generating the report…',
    reportDone: 'Downloaded {size}',
    exportFailed: 'Export failed',
    exporting: 'Exporting…',
    exportReport: 'Export investigation report (Markdown)',
    invBasicOnly: 'This is a basic investigation with one round of context. In Enterprise the AI gathers evidence over several rounds.',

    expTitle: 'AI explanation',
    expFallbackTitle: 'Record explanation',
    expFailed: 'The explanation failed',
    expLoading: 'AI is analysing this record…',
    openInInvestigation: 'Open in problem investigation',
    secKeyFields: 'Key fields',
    secIndicators: 'Worth noting',
    secNextChecks: 'Next checks',
    labelConfidence: 'CONFIDENCE',
    labelAgentic: 'AGENTIC',
    labelFalsePositive: 'FALSE POSITIVE',
    invNoGroup: 'No host group is available, so this cannot be investigated.',
  },
} satisfies Bundle<AiDialogsKey>
