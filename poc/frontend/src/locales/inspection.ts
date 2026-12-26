// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 巡检页。样板见 `shell.ts` 开头。 */
export type InspectionKey =
  | 'title'
  | 'loadFailed'
  | 'retry'
  | 'tabTasks'
  | 'tabChecks'
  | 'tabTemplates'
  | 'tabChannels'
  | 'tabHistory'
  | 'unsaved'
  | 'discard'
  | 'saveApply'
  | 'saving'
  | 'saved'
  | 'saveFailed'
  // tasks
  | 'scheduleCard'
  | 'scheduleLocked'
  | 'timezone'
  | 'timezoneHint'
  | 'addTask'
  | 'noTasksTitle'
  | 'noTasksDesc'
  | 'untitledTask'
  | 'taskName'
  | 'taskNamePlaceholder'
  | 'cron'
  | 'cronHint'
  | 'cronInvalid'
  | 'hostGroup'
  | 'allHostGroups'
  | 'template'
  | 'checks'
  | 'notifyTo'
  | 'notifyToHint'
  | 'noneAvailable'
  | 'notifyMissing'
  | 'taskEnabled'
  | 'runNow'
  | 'running'
  | 'runNeedsSave'
  | 'runFailed'
  | 'deleteTask'
  | 'confirmDeleteTask'
  | 'enabled'
  | 'disabled'
  // checks
  | 'checksCard'
  | 'addCheck'
  | 'noChecks'
  | 'colId'
  | 'colType'
  | 'colItemKey'
  | 'colHostGroup'
  | 'colComparator'
  | 'colThreshold'
  | 'colSeverity'
  | 'colEnabled'
  | 'typeMetric'
  | 'typeHost'
  | 'typeProblem'
  | 'typeMetricDesc'
  | 'typeHostDesc'
  | 'typeProblemDesc'
  | 'deleteCheck'
  | 'confirmDeleteCheck'
  | 'newCheckTitle'
  | 'newCheckDesc'
  | 'checkId'
  | 'checkType'
  | 'checkHostGroupHint'
  | 'itemKey'
  | 'loadKeys'
  | 'loadingKeys'
  | 'keysLoaded'
  | 'comparator'
  | 'threshold'
  | 'severity'
  | 'add'
  | 'cancel'
  | 'errIdRequired'
  | 'errIdExists'
  | 'errItemKeyRequired'
  | 'errThresholdNaN'
  // templates
  | 'templatePick'
  | 'addTemplate'
  | 'deleteTemplate'
  | 'confirmDeleteTemplate'
  | 'templateCard'
  | 'templateTitle'
  | 'sections'
  | 'secOverview'
  | 'secTrend'
  | 'secFindings'
  | 'secProblems'
  | 'secSuggestion'
  | 'alertSeverity'
  | 'alertSeverityHint'
  | 'aiTone'
  | 'aiToneHint'
  | 'newTemplateTitle'
  | 'defaultTone'
  // channels
  | 'targetsCard'
  | 'targetsCardHint'
  | 'targetsEmpty'
  | 'targetsFailed'
  | 'manageTargets'
  | 'inlineCard'
  | 'inlineCardHint'
  | 'addInline'
  | 'noInline'
  | 'webhookUrl'
  | 'webhookSet'
  | 'secret'
  | 'secretHint'
  | 'secretSet'
  | 'secretUnset'
  | 'clearSecret'
  | 'test'
  | 'testing'
  | 'testSent'
  | 'testFailed'
  | 'deleteChannel'
  | 'confirmDeleteChannel'
  // history
  | 'historyCard'
  | 'historyEmptyTitle'
  | 'historyEmptyDesc'
  | 'historyFailed'
  | 'colTime'
  | 'colTask'
  | 'colStatus'
  | 'colSeverityMax'
  | 'colFindings'
  | 'colSummary'
  | 'view'
  | 'paginationInfo'
  | 'stOk'
  | 'stDegraded'
  | 'stFail'
  // report dialog
  | 'reportTitle'
  | 'findingsCount'
  | 'copy'
  | 'copied'
  | 'copyFailed'
  | 'download'
  | 'openReportFailed'

export const inspectionCopy = {
  zh: {
    title: '巡检',
    loadFailed: '读取巡检配置失败',
    retry: '重试',
    tabTasks: '巡检任务',
    tabChecks: '检查项',
    tabTemplates: '报告模板',
    tabChannels: '通知渠道',
    tabHistory: '报告历史',
    unsaved: '有未保存的修改',
    discard: '放弃',
    saveApply: '保存并生效',
    saving: '保存中…',
    saved: '巡检配置已保存，调度已重载',
    saveFailed: '保存失败',

    scheduleCard: '调度',
    scheduleLocked: '按计划自动巡检是企业版功能，下面的 cron 目前不会触发。手动运行不受影响。',
    timezone: '时区',
    timezoneHint: 'cron 按这个时区解析。北京时间填 Asia/Shanghai；留空即 UTC，会和北京时间差 8 小时。',
    addTask: '新增任务',
    noTasksTitle: '还没有巡检任务',
    noTasksDesc: '新增一个任务：选主机组和检查项，按 cron 定时巡检，超阈值生成报告并推送。',
    untitledTask: '未命名任务',
    taskName: '名称',
    taskNamePlaceholder: '例如：核心网络每日巡检',
    cron: 'cron',
    cronHint: '5 段 cron，例如 0 8 * * * 是每天 8 点。留空 = 只手动跑。',
    cronInvalid: 'cron 必须是 5 段',
    hostGroup: '主机组',
    allHostGroups: '全部主机组',
    template: '报告模板',
    checks: '检查项',
    notifyTo: '通知到',
    notifyToHint: '「对外通道」页里配的目标（飞书 / 钉钉 / 企业微信 / Teams / Slack / 邮件）和下面的巡检自带飞书 webhook 都可以选。',
    noneAvailable: '暂无可选项',
    notifyMissing: '已不存在',
    taskEnabled: '启用定时',
    runNow: '立即巡检',
    running: '巡检中…',
    runNeedsSave: '先保存，再对新任务立即巡检',
    runFailed: '巡检失败：{msg}',
    deleteTask: '删除任务',
    confirmDeleteTask: '删除任务「{name}」？保存后生效。',
    enabled: '已启用',
    disabled: '已停用',

    checksCard: '检查项',
    addCheck: '新增检查项',
    noChecks: '还没有检查项。',
    colId: 'ID',
    colType: '类型',
    colItemKey: '监控项 key',
    colHostGroup: '主机组',
    colComparator: '比较',
    colThreshold: '阈值',
    colSeverity: '级别',
    colEnabled: '启用',
    typeMetric: '指标阈值',
    typeHost: '主机可用性',
    typeProblem: '故障汇总',
    typeMetricDesc: '按监控项 key 比阈值',
    typeHostDesc: '主机的接口全部不可达时报出',
    typeProblemDesc: '列出当前未恢复的故障',
    deleteCheck: '删除检查项 {id}',
    confirmDeleteCheck: '删除检查项「{id}」？引用它的任务会跳过它。保存后生效。',
    newCheckTitle: '新增检查项',
    newCheckDesc: '加进来后在任务里勾选它才会被执行。',
    checkId: 'ID',
    checkType: '类型',
    checkHostGroupHint: '可选，留空 = 沿用任务的主机组',
    itemKey: '监控项 key',
    loadKeys: '拉取候选',
    loadingKeys: '拉取中…',
    keysLoaded: '已拉取 {n} 个 key，输入框里可下拉选择',
    comparator: '比较',
    threshold: '阈值',
    severity: '级别',
    add: '添加',
    cancel: '取消',
    errIdRequired: '请填写 ID',
    errIdExists: '这个 ID 已经存在',
    errItemKeyRequired: '指标阈值必须填写监控项 key',
    errThresholdNaN: '阈值必须是数字',

    templatePick: '选择模板',
    addTemplate: '新增模板',
    deleteTemplate: '删除该模板',
    confirmDeleteTemplate: '删除模板「{name}」？引用它的任务会回落到第一个模板。保存后生效。',
    templateCard: '模板内容',
    templateTitle: '报告标题',
    sections: '包含章节',
    secOverview: '概览',
    secTrend: '环比',
    secFindings: '异常指标',
    secProblems: '故障',
    secSuggestion: 'AI 处置建议',
    alertSeverity: '告警阈值',
    alertSeverityHint: '有异常且最高级别 ≥ 这一档时，报告标记为失败，推送卡片转红。',
    aiTone: 'AI 语气',
    aiToneHint: '生成处置建议时的 system prompt。',
    newTemplateTitle: '新模板',
    defaultTone: '你是资深网络运维工程师，语气务实简洁，面向运维主管。',

    targetsCard: '通知目标',
    targetsCardHint: '来自「对外通道」页。任务的「通知到」可以直接选这些目标，推送走统一的投递队列（失败重试、可在投递记录里查）。',
    targetsEmpty: '还没有通知目标，去「对外通道」页添加。',
    targetsFailed: '读取通知目标失败：{msg}',
    manageTargets: '管理通知目标',
    inlineCard: '巡检自带飞书 webhook',
    inlineCardHint: '早期版本的飞书机器人配置，仍然可用。新配置建议放到「对外通道」页。',
    addInline: '新增 webhook',
    noInline: '没有巡检自带的 webhook。',
    webhookUrl: '飞书 webhook URL',
    secret: '签名密钥',
    webhookSet: '已设置（{host}），留空不改',
    secretHint: '可选。已保存的密钥不回显，留空即保留原值。',
    secretSet: '已设置 — 留空不改',
    secretUnset: '未设置',
    clearSecret: '清除已设置的密钥（改为无签名）',
    test: '测试',
    testing: '发送中…',
    testSent: '测试消息已发出',
    testFailed: '测试失败：{msg}',
    deleteChannel: '删除 webhook {id}',
    confirmDeleteChannel: '删除 webhook「{id}」？引用它的任务将不再推送到这里。保存后生效。',

    historyCard: '巡检报告',
    historyEmptyTitle: '还没有巡检报告',
    historyEmptyDesc: '任务按 cron 跑过，或点「立即巡检」之后，报告会出现在这里。',
    historyFailed: '读取报告历史失败：{msg}',
    colTime: '时间',
    colTask: '任务',
    colStatus: '结果',
    colSeverityMax: '最高级别',
    colFindings: '异常',
    colSummary: '摘要',
    view: '查看',
    paginationInfo: '{from} - {to} / 共 {count} 份报告',
    stOk: '正常',
    stDegraded: '部分失败',
    stFail: '超阈值',

    reportTitle: '巡检报告',
    findingsCount: '{n} 项异常',
    copy: '复制 Markdown',
    copied: '已复制',
    copyFailed: '复制失败',
    download: '下载 .md',
    openReportFailed: '打开报告失败：{msg}',
  },
  en: {
    title: 'Inspections',
    loadFailed: 'Could not load the inspection config',
    retry: 'Retry',
    tabTasks: 'Tasks',
    tabChecks: 'Checks',
    tabTemplates: 'Report templates',
    tabChannels: 'Notifications',
    tabHistory: 'Report history',
    unsaved: 'Unsaved changes',
    discard: 'Discard',
    saveApply: 'Save and apply',
    saving: 'Saving…',
    saved: 'Inspection config saved and the scheduler reloaded',
    saveFailed: 'Save failed',

    scheduleCard: 'Schedule',
    scheduleLocked: 'Running inspections on a schedule is an Enterprise feature, so the cron below does not fire now. You can still run them by hand.',
    timezone: 'Time zone',
    timezoneHint: 'Cron expressions are read in this zone. Leave it empty for UTC.',
    addTask: 'New task',
    noTasksTitle: 'No inspection tasks yet',
    noTasksDesc: 'Add a task: pick a host group and checks, run it on a cron schedule, and push a report when thresholds are crossed.',
    untitledTask: 'Untitled task',
    taskName: 'Name',
    taskNamePlaceholder: 'For example: Daily core network check',
    cron: 'Cron',
    cronHint: 'Five-field cron, e.g. 0 8 * * * runs daily at 08:00. Empty = manual only.',
    cronInvalid: 'Cron needs exactly five fields',
    hostGroup: 'Host group',
    allHostGroups: 'All host groups',
    template: 'Report template',
    checks: 'Checks',
    notifyTo: 'Notify',
    notifyToHint: 'Pick targets from the Outbound channels page (Feishu, DingTalk, WeCom, Teams, Slack, email) or the inspection-only Feishu webhooks below.',
    noneAvailable: 'Nothing to pick yet',
    notifyMissing: 'no longer exists',
    taskEnabled: 'Scheduled',
    runNow: 'Run now',
    running: 'Running…',
    runNeedsSave: 'Save first to run a new task',
    runFailed: 'Inspection failed: {msg}',
    deleteTask: 'Delete task',
    confirmDeleteTask: 'Delete task "{name}"? Takes effect when you save.',
    enabled: 'Enabled',
    disabled: 'Disabled',

    checksCard: 'Checks',
    addCheck: 'New check',
    noChecks: 'No checks yet.',
    colId: 'ID',
    colType: 'Type',
    colItemKey: 'Item key',
    colHostGroup: 'Host group',
    colComparator: 'Compare',
    colThreshold: 'Threshold',
    colSeverity: 'Severity',
    colEnabled: 'Enabled',
    typeMetric: 'Metric threshold',
    typeHost: 'Host availability',
    typeProblem: 'Problem summary',
    typeMetricDesc: 'Compares an item key with a threshold',
    typeHostDesc: 'Flags hosts whose interfaces are all unreachable',
    typeProblemDesc: 'Lists unresolved problems',
    deleteCheck: 'Delete check {id}',
    confirmDeleteCheck: 'Delete check "{id}"? Tasks that use it will skip it. Takes effect when you save.',
    newCheckTitle: 'New check',
    newCheckDesc: 'A task runs it only once you tick it in that task.',
    checkId: 'ID',
    checkType: 'Type',
    checkHostGroupHint: 'Optional; empty = use the task’s host group',
    itemKey: 'Item key',
    loadKeys: 'Load keys',
    loadingKeys: 'Loading…',
    keysLoaded: 'Loaded {n} {n|key|keys} — pick one from the input’s suggestions',
    comparator: 'Compare',
    threshold: 'Threshold',
    severity: 'Severity',
    add: 'Add',
    cancel: 'Cancel',
    errIdRequired: 'Enter an ID',
    errIdExists: 'That ID already exists',
    errItemKeyRequired: 'A metric threshold needs an item key',
    errThresholdNaN: 'The threshold must be a number',

    templatePick: 'Template',
    addTemplate: 'New template',
    deleteTemplate: 'Delete this template',
    confirmDeleteTemplate: 'Delete template "{name}"? Tasks using it fall back to the first template. Takes effect when you save.',
    templateCard: 'Template',
    templateTitle: 'Report title',
    sections: 'Sections',
    secOverview: 'Overview',
    secTrend: 'Change since last run',
    secFindings: 'Findings',
    secProblems: 'Problems',
    secSuggestion: 'AI suggestions',
    alertSeverity: 'Alert level',
    alertSeverityHint: 'When there are findings at or above this level, the report is marked failed and the card turns red.',
    aiTone: 'AI tone',
    aiToneHint: 'System prompt used when writing the suggestions.',
    newTemplateTitle: 'New template',
    defaultTone: 'You are a senior network operations engineer; be practical and concise, writing for the operations lead.',

    targetsCard: 'Notification targets',
    targetsCardHint: 'From the Outbound channels page. Tasks can notify these directly; delivery goes through the shared outbox (retries, delivery log).',
    targetsEmpty: 'No notification targets yet — add them on the Outbound channels page.',
    targetsFailed: 'Could not read notification targets: {msg}',
    manageTargets: 'Manage targets',
    inlineCard: 'Inspection-only Feishu webhooks',
    inlineCardHint: 'Legacy Feishu bot settings, still supported. New setups belong on the Outbound channels page.',
    addInline: 'New webhook',
    noInline: 'No inspection-only webhooks.',
    webhookUrl: 'Feishu webhook URL',
    secret: 'Signing secret',
    webhookSet: 'Set ({host}) — leave empty to keep it',
    secretHint: 'Optional. A saved secret is never shown; leave empty to keep it.',
    secretSet: 'Set — leave empty to keep it',
    secretUnset: 'Not set',
    clearSecret: 'Clear the stored secret (switch to unsigned)',
    test: 'Test',
    testing: 'Sending…',
    testSent: 'Test message sent',
    testFailed: 'Test failed: {msg}',
    deleteChannel: 'Delete webhook {id}',
    confirmDeleteChannel: 'Delete webhook "{id}"? Tasks will stop posting to it. Takes effect when you save.',

    historyCard: 'Inspection reports',
    historyEmptyTitle: 'No inspection reports yet',
    historyEmptyDesc: 'Reports show up here after a task runs on schedule or you press Run now.',
    historyFailed: 'Could not read report history: {msg}',
    colTime: 'Time',
    colTask: 'Task',
    colStatus: 'Result',
    colSeverityMax: 'Top severity',
    colFindings: 'Findings',
    colSummary: 'Summary',
    view: 'View',
    paginationInfo: '{from} - {to} of {count} {count|report|reports}',
    stOk: 'OK',
    stDegraded: 'Partly failed',
    stFail: 'Over threshold',

    reportTitle: 'Inspection report',
    findingsCount: '{n} {n|finding|findings}',
    copy: 'Copy Markdown',
    copied: 'Copied',
    copyFailed: 'Could not copy',
    download: 'Download .md',
    openReportFailed: 'Could not open the report: {msg}',
  },
} satisfies Bundle<InspectionKey>
