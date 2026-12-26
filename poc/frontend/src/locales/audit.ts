// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 调用审计页。样板见 `shell.ts` 开头。 */
export type AuditKey =
  | 'title'
  | 'descCount'
  | 'kpiCalls'
  | 'kpiCallsUnit'
  | 'kpiFailed'
  | 'kpiLatency'
  | 'secOverview'
  | 'chartVolume'
  | 'unitCalls'
  | 'auditOff'
  | 'noCallsInWindow'
  | 'actionMix'
  | 'centerCalls'
  | 'secEvents'
  | 'gridEmptyOn'
  | 'cardEventsTitle'
  | 'auditOffTitle'
  | 'auditOffBodyPrefix'
  | 'auditOffLink'
  | 'auditOffBodySuffix'
  | 'paginationInfo'
  | 'colTime'
  | 'colHostGroup'
  | 'viewDetail'
  | 'userPlaceholder'
  | 'filters'
  | 'clearFilters'
  | 'filterAction'
  | 'filterOutcome'
  | 'filterUser'
  | 'filterIndex'
  | 'exportCsv'
  | 'exportTerms'
  | 'exportTermsHint'
  | 'indexPlaceholder'
  | 'querying'
  | 'query'
  | 'detailTitle'
  | 'hideRawJson'
  | 'showRawJson'
  | 'copyJson'
  // 后端 action 名的页面说法
  | 'actGenerate'
  | 'actLogin'
  | 'actLogout'
  | 'actPasswordChange'
  | 'actExecute'
  | 'actExplainLog'
  | 'actExplainResult'
  | 'actInvestigateAlert'
  | 'actTriageBatch'
  | 'actDetectionRuleGenerate'
  | 'actTriggerCreate'
  | 'actProblemAck'
  | 'actMaintenanceDraft'
  | 'actMaintenanceApply'
  | 'actMaintenanceCancel'
  | 'actPlatformCheckup'
  | 'actPlatformInterpret'
  | 'actFieldDict'
  | 'actZabbixLink'
  | 'actIncidentReport'
  | 'actAssetImport'
  | 'actEmbeddingSave'
  | 'actLicenseDeactivate'
  | 'actUserCreate'
  | 'actUserUpdate'
  | 'actUserDelete'
  | 'actContentApply'
  | 'actContentRollback'
  | 'actReleaseStaged'
  | 'actFeedback'
  | 'auditOffAskAdmin'

export const auditCopy = {
  zh: {
    title: '调用审计',
    descCount: '{n} 条 · 存储 {index}',


    kpiCalls: '调用',
    kpiCallsUnit: '次',
    kpiFailed: '失败',
    kpiLatency: '耗时 P50 / P95',

    secOverview: '调用概览',
    chartVolume: '调用量',
    unitCalls: '次',
    auditOff: '审计未启用',
    noCallsInWindow: '这个时间窗里没有调用',
    actionMix: '动作分布',
    centerCalls: '调用',

    secEvents: '事件列表',
    gridEmptyOn: '审计已启用，但当前时间窗内没有事件。',
    cardEventsTitle: '事件列表',
    auditOffTitle: '审计未启用',
    auditOffBodyPrefix: '前往',
    auditOffLink: '对外通道 → 审计转发',
    auditOffBodySuffix: '开启。',
    paginationInfo: '{from} - {to} / 共 {count} 条',

    colTime: '时间',
    colHostGroup: '主机组',
    viewDetail: '查看详情',
    userPlaceholder: '用户名（精确）',
    filters: '筛选',
    clearFilters: '清除',
    filterAction: '动作',
    filterOutcome: '结果',
    filterUser: '用户',
    filterIndex: '主机组',
    exportCsv: '导出本页 CSV',
    exportTerms: '协议同意记录',
    exportTermsHint: '导出激活许可证时的商业许可同意记录，含以往的 EULA 记录（CSV：账号、版本、时间、IP、浏览器）',
    indexPlaceholder: '主机组名（精确）',
    querying: '查询中',
    query: '查询',

    detailTitle: '审计事件详情',
    hideRawJson: '收起完整 JSON',
    showRawJson: '查看完整 JSON',
    copyJson: '复制 JSON',

    actGenerate: '生成查询',
    actLogin: '登录',
    actLogout: '退出登录',
    actPasswordChange: '修改密码',
    actExecute: '执行查询',
    actExplainLog: '数据解读',
    actExplainResult: '结果解读',
    actInvestigateAlert: '故障调查',
    actTriageBatch: '告警收敛',
    actDetectionRuleGenerate: '生成触发器',
    actTriggerCreate: '创建触发器',
    actProblemAck: '确认故障',
    actMaintenanceDraft: '维护窗口草稿',
    actMaintenanceApply: '创建维护窗口',
    actMaintenanceCancel: '取消维护窗口',
    actPlatformCheckup: '平台体检',
    actPlatformInterpret: '体检解读',
    actFieldDict: '监控项字典',
    actZabbixLink: 'Zabbix 跳转',
    actIncidentReport: '故障调查报告',
    actAssetImport: '资产导入',
    actEmbeddingSave: '向量模型保存',
    actLicenseDeactivate: '许可停用',
    actUserCreate: '新建用户',
    actUserUpdate: '修改用户',
    actUserDelete: '删除用户',
    actContentApply: '内容包生效',
    actContentRollback: '内容包回滚',
    actReleaseStaged: '版本暂存',
    actFeedback: '反馈',
    auditOffAskAdmin: '审计开关由管理员在「对外通道 → 审计转发」里打开，请联系管理员。',
  },
  en: {
    title: 'Audit log',
    descCount: '{n} {n|event|events} · store {index}',


    kpiCalls: 'Calls',
    kpiCallsUnit: 'calls',
    kpiFailed: 'Failed',
    kpiLatency: 'Latency P50 / P95',

    secOverview: 'Call overview',
    chartVolume: 'Call volume',
    unitCalls: 'calls',
    auditOff: 'Auditing is off',
    noCallsInWindow: 'No calls in this window',
    actionMix: 'By action',
    centerCalls: 'calls',

    secEvents: 'Events',
    gridEmptyOn: 'Auditing is on, but there are no events in this window.',
    cardEventsTitle: 'Events',
    auditOffTitle: 'Auditing is off',
    auditOffBodyPrefix: 'Turn it on under',
    auditOffLink: 'Outbound channels → Audit forwarding',
    auditOffBodySuffix: '.',
    paginationInfo: '{from} - {to} of {count}',

    colTime: 'Time',
    colHostGroup: 'Host group',
    viewDetail: 'View details',
    userPlaceholder: 'username (exact)',
    filters: 'Filters',
    clearFilters: 'Clear',
    filterAction: 'Action',
    filterOutcome: 'Outcome',
    filterUser: 'User',
    filterIndex: 'Host group',
    exportCsv: 'Export this page (CSV)',
    exportTerms: 'License acceptances',
    exportTermsHint: 'Download who accepted the commercial license at activation, plus earlier EULA records (CSV: account, version, time, IP, browser)',
    indexPlaceholder: 'host group (exact)',
    querying: 'Querying',
    query: 'Query',

    detailTitle: 'Audit event',
    hideRawJson: 'Hide the raw JSON',
    showRawJson: 'Show the raw JSON',
    copyJson: 'Copy JSON',

    actGenerate: 'Generate query',
    actLogin: 'Sign in',
    actLogout: 'Sign out',
    actPasswordChange: 'Change password',
    actExecute: 'Run query',
    actExplainLog: 'Explain data',
    actExplainResult: 'Explain a result',
    actInvestigateAlert: 'Problem investigation',
    actTriageBatch: 'Alert correlation',
    actDetectionRuleGenerate: 'Generate a trigger',
    actTriggerCreate: 'Create a trigger',
    actProblemAck: 'Acknowledge a problem',
    actMaintenanceDraft: 'Maintenance draft',
    actMaintenanceApply: 'Create maintenance',
    actMaintenanceCancel: 'Cancel maintenance',
    actPlatformCheckup: 'Platform checkup',
    actPlatformInterpret: 'Checkup readout',
    actFieldDict: 'Item dictionary',
    actZabbixLink: 'Zabbix hand-off',
    actIncidentReport: 'Investigation report',
    actAssetImport: 'Asset import',
    actEmbeddingSave: 'Embedding model saved',
    actLicenseDeactivate: 'License deactivated',
    actUserCreate: 'User created',
    actUserUpdate: 'User changed',
    actUserDelete: 'User deleted',
    actContentApply: 'Content pack applied',
    actContentRollback: 'Content pack rolled back',
    actReleaseStaged: 'Release staged',
    actFeedback: 'Feedback',
    auditOffAskAdmin: 'An administrator turns auditing on under Outbound channels → Audit forwarding. Ask an administrator.',
  },
} satisfies Bundle<AuditKey>

/** 后端 `audit.write_event(...)` 的第一个实参 → 文案键。缺的按原样显示。 */
export const ACTION_KEY: Record<string, AuditKey> = {
  login: 'actLogin',
  logout: 'actLogout',
  password_change: 'actPasswordChange',
  generate: 'actGenerate',
  execute: 'actExecute',
  explain_log: 'actExplainLog',
  explain_result: 'actExplainResult',
  investigate_alert: 'actInvestigateAlert',
  triage_batch: 'actTriageBatch',
  detection_rule_generate: 'actDetectionRuleGenerate',
  trigger_create: 'actTriggerCreate',
  problem_ack: 'actProblemAck',
  maintenance_draft: 'actMaintenanceDraft',
  maintenance_apply: 'actMaintenanceApply',
  maintenance_cancel: 'actMaintenanceCancel',
  platform_checkup: 'actPlatformCheckup',
  platform_interpret: 'actPlatformInterpret',
  field_dict: 'actFieldDict',
  zabbix_link: 'actZabbixLink',
  incident_report: 'actIncidentReport',
  asset_import: 'actAssetImport',
  embedding_save: 'actEmbeddingSave',
  license_deactivate: 'actLicenseDeactivate',
  user_create: 'actUserCreate',
  user_update: 'actUserUpdate',
  user_delete: 'actUserDelete',
  content_apply: 'actContentApply',
  content_rollback: 'actContentRollback',
  release_staged: 'actReleaseStaged',
  feedback: 'actFeedback',
}

/** 筛选里列出的动作（按 ACTION_KEY 的顺序）。 */
export const AUDIT_ACTIONS = Object.keys(ACTION_KEY)
