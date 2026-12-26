// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 告警收敛页（/triage）。处置状态（未处置 / 已处置 / 误报 / 升级）在 `common.ts`。 */
export type TriageKey =
  | 'title'
  | 'syncScopeStatus'
  | 'confirmEscalate'
  | 'okDispatched'
  | 'warnNoChannel'
  | 'errEscalate'
  | 'handoffReceived'
  | 'truncateNote'
  | 'errIndexRequired'
  | 'errQueryJson'
  | 'errRequest'
  | 'promptSaveNote'
  | 'okSaved'
  | 'errSave'
  | 'secSubmit'
  | 'cardSubmitTitle'
  | 'switchToEs'
  | 'fieldIndex'
  | 'fieldIndexPlaceholder'
  | 'allGroups'
  | 'fieldQuery'
  | 'fieldWindow'
  | 'windowHintHandoff'
  | 'windowHintEs'
  | 'fieldMaxAlerts'
  | 'fieldMaxClusters'
  | 'start'
  | 'running'
  | 'cancel'
  | 'secResult'
  | 'ragUsed'
  | 'degradedFallback'
  | 'truncatedClusters'
  | 'sevMix'
  | 'centerClusters'
  | 'sevMixEmpty'
  | 'saveRun'
  | 'exportCsv'
  | 'countAll'
  | 'countFiltered'
  | 'filterBySeverity'
  | 'sevAll'
  | 'sevOption'
  | 'filterByStatus'
  | 'statusAll'
  | 'noMatchingClusters'
  | 'emptyTitle'
  | 'emptyDesc'
  | 'kpiTotalLabel'
  | 'kpiTotal'
  | 'kpiScoredLabel'
  | 'kpiScored'
  | 'kpiUrgentLabel'
  | 'kpiUrgent'
  | 'kpiCollapsed'
  | 'kpiCollapsedLabel'
  | 'likelyFp'
  | 'dispositionLabel'
  | 'colSeverity'
  | 'colIntent'
  | 'colSubject'
  | 'colCount'
  | 'colSpan'
  | 'colActions'
  | 'queueTitle'
  | 'queueDesc'
  | 'bulkSelected'
  | 'bulkHint'
  | 'clearSelection'
  | 'recommendation'
  | 'alertIdsLabel'
  | 'addToCompareTitle'
  | 'compare'
  | 'investigateTitle'
  | 'investigate'
  | 'loadingLine'
  | 'loadingSlowHint'
  | 'streamChars'
  | 'secCompare'
  | 'compareHeading'
  | 'clearCompare'
  | 'removeFromCompare'
  | 'pastRuns'
  | 'errLoadRuns'
  | 'loadFailed'
  | 'noSavedRuns'
  | 'noNote'
  | 'runMeta'
  | 'problems'
  | 'rootCause'
  | 'rootCauseOf'
  | 'readOnlyHint'
  // 风暴收敛 / 根因
  | 'secIncidents'
  | 'incidentsTitle'
  | 'incidentsDesc'
  | 'incRootDevice'
  | 'incBasis'
  | 'basis_dependency'
  | 'basis_lldp'
  | 'basis_group'
  | 'incConfidence'
  | 'incHostsAffected'
  | 'incCollapsed'
  | 'incEvents'
  | 'incSymptomHosts'
  | 'incAtRisk'
  | 'incAtRiskHint'
  | 'incGroups'
  | 'incRootProblems'
  | 'incWindow'
  | 'incShowRootCluster'
  | 'incMore'
  | 'investigateNoGroup'

export const triageCopy = {
  zh: {
    title: '告警收敛',
    syncScopeStatus: '处置状态',
    confirmEscalate: '标记为升级，并推送给值班渠道？取消则不改状态。',
    okDispatched: '已推送给 {n} 个值班渠道',
    warnNoChannel: '没有匹配的值班渠道，未推送（可在「对外通道」里配置）',
    errEscalate: '升级推送失败：{err}',
    handoffReceived: '已接收 {n} 条故障',
    truncateNote: '收到 {got} 条，超出上限 {max}，仅处理前 {max} 条。',
    errIndexRequired: '请填写主机组',
    errQueryJson: '参数 JSON 解析失败：{err}',
    errRequest: '请求失败',
    promptSaveNote: '给这次收敛结果加个备注（可选）',
    okSaved: '已保存到服务端 · 全队可见',
    errSave: '保存失败',

    secSubmit: '提交故障',
    cardSubmitTitle: '收敛哪些故障',
    switchToEs: '改为从 Zabbix 拉取',
    fieldIndex: '主机组',
    fieldIndexPlaceholder: '主机组名，如 Network devices',
    allGroups: '所有可访问的主机组（跨组风暴收敛到根因）',
    fieldQuery: 'event.get 覆盖参数（可选）',
    fieldWindow: '时间窗',
    windowHintHandoff: '「深入调查」围绕设备拉取上下文的时间窗。',
    windowHintEs: '从 Zabbix 拉取故障事件的时间窗（窗口之前开始、仍未恢复的故障也会带上），同时用于「深入调查」。',
    fieldMaxAlerts: '最多处理条数',
    fieldMaxClusters: '送模型评分的分组上限',
    start: '开始收敛',
    running: '收敛中…',
    cancel: '停止',

    secResult: '收敛结果',
    ragUsed: '评分参考了 {n} 篇知识库文档',
    degradedFallback: 'AI 评分不可用：以下是未评分的结果，告警风暴（根因设备、已收敛问题、影响范围）照常识别，分组按 Zabbix 严重度和故障数排序，没有 AI 建议。模型恢复后重新提交即可。',
    truncatedClusters: '有 {n} 个分组超出单批评分上限（{max}），可在「高级」里调高分组上限后重新提交。',
    sevMix: '分组严重度',
    centerClusters: '分组',
    sevMixEmpty: '这次没有评出严重度',
    saveRun: '保存此次结果',
    exportCsv: '导出 CSV',
    countAll: '{n} 个分组，按优先级排序',
    countFiltered: '{shown} / {total} 个分组',
    filterBySeverity: '按严重度筛选',
    sevAll: '严重度：全部 {n}',
    sevOption: '{name} {n}',
    filterByStatus: '按处置状态筛选',
    statusAll: '处置：全部',
    noMatchingClusters: '没有符合条件的分组。',
    emptyTitle: '时间窗内没有故障',
    emptyDesc: '这个主机组在所选时间窗里没有待处理的故障事件。可以放宽时间窗再试。',

    kpiTotalLabel: '归成 {n} 组',
    kpiTotal: '故障事件',
    kpiScoredLabel: '共 {n} 组',
    kpiScored: '已评分',
    kpiUrgentLabel: '共 {n} 组',
    kpiUrgent: '高及以上',
    kpiCollapsed: '已收敛',
    kpiCollapsedLabel: '{n} 起风暴',

    likelyFp: '疑似误报',
    dispositionLabel: '处置',
    colSeverity: '严重度',
    colIntent: '故障 / 设备',
    colSubject: '设备',
    colCount: '故障数',
    colSpan: '时间跨度',
    colActions: '操作',
    queueTitle: '处置队列',
    queueDesc: '{n} 个分组，按优先级排序',
    bulkSelected: '已选 {n} 个分组',
    bulkHint: '一次改它们的处置状态',
    clearSelection: '清除选择',
    recommendation: '处置建议',
    alertIdsLabel: '事件 ID（{n}）',
    addToCompareTitle: '加入底部并排对比',
    compare: '对比',
    investigateTitle: '围绕该设备拉取上下文做深入调查',
    investigate: '深入调查',
    loadingLine: 'AI 正在收敛… 已运行 {secs}s',
    loadingSlowHint: ' · 分组较多时偏慢，可在「高级」里降低分组上限',
    streamChars: '已接收 {n} 字',

    secCompare: '并排对比',
    compareHeading: '并排对比 · {n}',
    clearCompare: '清空对比',
    removeFromCompare: '移出对比',

    pastRuns: '历史结果',
    errLoadRuns: '加载失败',
    loadFailed: '加载失败：{err}',
    noSavedRuns: '还没有保存的结果',
    noNote: '（无备注）',
    runMeta: '{time} · {n} 组',
    problems: '{n} 条故障',
    rootCause: '根因',
    rootCauseOf: '根因 · 下游 {n} 台',
    readOnlyHint: '查看者：可以查看，不能改处置状态或保存结果。',

    secIncidents: '告警风暴',
    incidentsTitle: '告警风暴与根因',
    incidentsDesc: '{n} 起风暴；下游设备的 {m} 个分组已收进根因，不单独列出',
    incRootDevice: '根因设备',
    incBasis: '依据',
    basis_dependency: '触发器依赖',
    basis_lldp: 'LLDP/CDP 邻居',
    basis_group: '同组同时段',
    incConfidence: '置信度 {pct}%',
    incHostsAffected: '影响设备',
    incCollapsed: '收敛故障',
    incEvents: '事件',
    incSymptomHosts: '下游设备（{n}）',
    incAtRisk: '风险邻居（{n}）',
    incAtRiskHint: '与根因设备直连、尚未出故障的设备',
    incGroups: '主机组',
    incRootProblems: '根因设备上的故障',
    incWindow: '时间',
    incShowRootCluster: '定位到根因分组',
    incMore: '+{n}',
    investigateNoGroup: '这批结果定不出主机组（跨全部组收敛、且该分组不属于任何风暴），无法调查。选一个主机组重新收敛后再调查。',
  },
  en: {
    title: 'Alert correlation',
    syncScopeStatus: 'Disposition',
    confirmEscalate: 'Mark as escalated and push it to the on-call channel? Cancel leaves the status unchanged.',
    okDispatched: 'Pushed to {n} on-call channels',
    warnNoChannel: 'No matching on-call channel is configured, so nothing was pushed (set one up under Outbound channels)',
    errEscalate: 'Escalation push failed: {err}',
    handoffReceived: 'Received {n} {n|problem|problems}',
    truncateNote: 'Received {got}, over the cap of {max} — processing the first {max}.',
    errIndexRequired: 'Enter a host group',
    errQueryJson: 'Could not parse the parameter JSON: {err}',
    errRequest: 'Request failed',
    promptSaveNote: 'Add a note for this run (optional)',
    okSaved: 'Saved on the server · visible to the whole team',
    errSave: 'Save failed',

    secSubmit: 'Submit problems',
    cardSubmitTitle: 'Which problems to correlate',
    switchToEs: 'Pull from Zabbix instead',
    fieldIndex: 'Host group',
    fieldIndexPlaceholder: 'Host group name, e.g. Network devices',
    allGroups: 'All host groups I can access (collapses storms that span groups)',
    fieldQuery: 'event.get overrides (optional)',
    fieldWindow: 'Time window',
    windowHintHandoff: 'The window an investigation uses to gather context around the device.',
    windowHintEs: 'The window problem events are pulled from (problems that started earlier and are still open are included too), and the one an investigation uses for context.',
    fieldMaxAlerts: 'Maximum problems',
    fieldMaxClusters: 'Maximum groups sent to the model',
    start: 'Correlate',
    running: 'Correlating…',
    cancel: 'Stop',

    secResult: 'Correlation result',
    ragUsed: 'Scoring used {n} knowledge-base documents',
    degradedFallback:
      'AI scoring unavailable: these results are unscored. Alert storms (root device, collapsed problems, blast radius) are still correlated; groups are ordered by Zabbix severity and problem count, with no AI recommendation. Submit again once the model is back.',
    truncatedClusters: '{n} {n|group|groups} were over the per-batch scoring cap ({max}). Raise the cap under Advanced and submit again.',
    sevMix: 'Group severity',
    centerClusters: 'groups',
    sevMixEmpty: 'This run produced no severities',
    saveRun: 'Save this run',
    exportCsv: 'Export CSV',
    countAll: '{n} {n|group|groups}, highest priority first',
    countFiltered: '{shown} of {total} {total|group|groups}',
    filterBySeverity: 'Filter by severity',
    sevAll: 'Severity: all {n}',
    sevOption: '{name} {n}',
    filterByStatus: 'Filter by disposition',
    statusAll: 'Disposition: all',
    noMatchingClusters: 'No group matches.',
    emptyTitle: 'No problems in the window',
    emptyDesc: 'This host group had no open problem events in the selected window. Widen the window and try again.',

    kpiTotalLabel: 'in {n} {n|group|groups}',
    kpiTotal: 'Problem events',
    kpiScoredLabel: 'of {n} {n|group|groups}',
    kpiScored: 'Scored',
    kpiUrgentLabel: 'of {n} {n|group|groups}',
    kpiUrgent: 'High and above',
    kpiCollapsed: 'Collapsed',
    kpiCollapsedLabel: '{n} {n|storm|storms}',

    likelyFp: 'Likely false positive',
    dispositionLabel: 'Disposition',
    colSeverity: 'Severity',
    colIntent: 'Problem / device',
    colSubject: 'Device',
    colCount: 'Problems',
    colSpan: 'Time span',
    colActions: 'Actions',
    queueTitle: 'Work queue',
    queueDesc: '{n} {n|group|groups} by priority',
    bulkSelected: '{n} {n|group|groups} selected',
    bulkHint: 'Set their disposition in one step',
    clearSelection: 'Clear selection',
    recommendation: 'Recommendation',
    alertIdsLabel: 'Event IDs ({n})',
    addToCompareTitle: 'Add to the side-by-side comparison below',
    compare: 'Compare',
    investigateTitle: 'Pull context around this device and investigate',
    investigate: 'Investigate',
    loadingLine: 'Correlating… {secs}s elapsed',
    loadingSlowHint: ' · many groups run slower; lower the group cap under Advanced',
    streamChars: '{n} {n|character|characters} received',

    secCompare: 'Side-by-side comparison',
    compareHeading: 'Side by side · {n}',
    clearCompare: 'Clear',
    removeFromCompare: 'Remove from the comparison',

    pastRuns: 'Past runs',
    errLoadRuns: 'Could not load',
    loadFailed: 'Could not load: {err}',
    noSavedRuns: 'No saved runs yet',
    noNote: '(no note)',
    runMeta: '{time} · {n} {n|group|groups}',
    problems: '{n} {n|problem|problems}',
    rootCause: 'Root cause',
    rootCauseOf: 'Root cause · {n} downstream',
    readOnlyHint: 'Viewer: you can view, but not change dispositions or save runs.',

    secIncidents: 'Alert storms',
    incidentsTitle: 'Alert storms and root causes',
    incidentsDesc: '{n} {n|storm|storms}; {m} {m|group|groups} on downstream devices are folded into their root cause',
    incRootDevice: 'Root-cause device',
    incBasis: 'Basis',
    basis_dependency: 'Trigger dependency',
    basis_lldp: 'LLDP/CDP neighbour',
    basis_group: 'Same group, same time',
    incConfidence: 'Confidence {pct}%',
    incHostsAffected: 'Devices affected',
    incCollapsed: 'Problems collapsed',
    incEvents: 'Events',
    incSymptomHosts: 'Downstream devices ({n})',
    incAtRisk: 'At-risk neighbours ({n})',
    incAtRiskHint: 'Directly connected to the root device and not failing yet',
    incGroups: 'Host groups',
    incRootProblems: 'Problems on the root device',
    incWindow: 'Time',
    incShowRootCluster: 'Open the root-cause group',
    incMore: '+{n}',
    investigateNoGroup: 'No host group can be determined for this result (it ran across all groups and this group is not part of a storm), so it cannot be investigated. Re-run triage on one host group first.',
  },
} satisfies Bundle<TriageKey>
