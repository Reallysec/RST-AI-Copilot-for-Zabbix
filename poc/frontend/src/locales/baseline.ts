// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 监控健康度基线页（/baseline）：覆盖 / 卫生检查 + 设备 EOL/固件。 */
export type BaselineKey =
  | 'title'
  | 'runNow'
  | 'running'
  | 'errLoad'
  | 'errRun'
  | 'tabResults'
  | 'tabEol'
  | 'tabRules'
  | 'tabRuns'
  | 'verdictPass'
  | 'verdictFail'
  | 'verdictError'
  | 'verdictManualReview'
  | 'secSummary'
  | 'secTrend'
  | 'trendTitle'
  | 'unitScore'
  | 'trendEmpty'
  | 'verdictMix'
  | 'unitResults'
  | 'verdictMixEmpty'
  | 'secFilter'
  | 'filterByVerdict'
  | 'verdictAll'
  | 'countHostsResults'
  | 'secResults'
  | 'secHostScores'
  | 'hostScoresTitle'
  | 'hostScoresDesc'
  | 'hostScoreMeta'
  | 'notScored'
  | 'kpiScore'
  | 'kpiScoreLabel'
  | 'kpiPass'
  | 'kpiPassLabel'
  | 'kpiFail'
  | 'kpiFailLabel'
  | 'kpiOther'
  | 'kpiOtherLabel'
  | 'emptyTitle'
  | 'emptyDesc'
  | 'emptyFiltered'
  | 'colHost'
  | 'colRule'
  | 'colCategory'
  | 'colSeverity'
  | 'colVerdict'
  | 'colActual'
  | 'colClass'
  | 'fieldRemediation'
  | 'expandRow'
  | 'classNetwork'
  | 'classServer'
  | 'classAll'
  // EOL
  | 'eolTitle'
  | 'eolDesc'
  | 'eolKpiFail'
  | 'eolKpiFailLabel'
  | 'eolKpiManual'
  | 'eolKpiManualLabel'
  | 'eolKpiPass'
  | 'eolKpiPassLabel'
  | 'eolColDevice'
  | 'eolUnverified'
  | 'eolUnverifiedHint'
  | 'eolEmpty'
  | 'eolNoRun'
  | 'eolOldRun'
  | 'eolCatalogNote'
  // rules
  | 'rulesCountAll'
  | 'rulesCountFiltered'
  | 'rulesFilterPlaceholder'
  | 'rulesFilterAria'
  | 'newRule'
  | 'colRuleId'
  | 'colTitle'
  | 'colCheck'
  | 'colApplies'
  | 'colEnabled'
  | 'colSource'
  | 'colActions'
  | 'ruleEnabled'
  | 'ruleDisabled'
  | 'srcBuiltin'
  | 'srcCustom'
  | 'confirmDelete'
  | 'rulesEmpty'
  | 'errLoadRules'
  | 'errDelete'
  | 'errSave'
  | 'dlgCreateRule'
  | 'dlgEditRule'
  | 'fieldRuleId'
  | 'fieldTitle'
  | 'fieldCheck'
  | 'fieldApplies'
  | 'fieldParams'
  | 'fieldRemediationTpl'
  | 'enableThisRule'
  | 'errRuleIdRequired'
  | 'errTitleRequired'
  | 'errParamsJson'
  // runs
  | 'colFinishedAt'
  | 'colRunId'
  | 'colScore'
  | 'colPassFail'
  | 'colHostsRules'
  | 'colTrigger'
  | 'runsEmpty'
  | 'errLoadRuns'
  | 'errLoadResults'
  | 'backToRuns'
  | 'runSummary'
  | 'openRun'

export const baselineCopy = {
  zh: {
    title: '监控健康度',
    runNow: '立即检查',
    running: '检查中…',
    errLoad: '加载基线结果失败',
    errRun: '基线检查失败',
    tabResults: '检查结果',
    tabEol: '设备 EOL / 固件',
    tabRules: '规则',
    tabRuns: '历史轮次',
    verdictPass: '通过',
    verdictFail: '未通过',
    verdictError: '出错',
    verdictManualReview: '待人工',
    secSummary: '健康度概览',
    secTrend: '健康度趋势',
    trendTitle: '健康分趋势',
    unitScore: '分',
    trendEmpty: '跑过两轮以上才有趋势',
    verdictMix: '判定分布',
    unitResults: '条结果',
    verdictMixEmpty: '还没有结果',
    secFilter: '筛选',
    filterByVerdict: '按判定筛选',
    verdictAll: '全部判定',
    countHostsResults: '{hosts} 台设备 · {results} 条结果',
    secResults: '检查结果',
    secHostScores: '设备评分',
    hostScoresTitle: '设备评分（最差在前）',
    hostScoresDesc: '通过 ÷（通过 + 未通过）。出错和待人工不计入。',
    hostScoreMeta: '通过 {pass} · 未通过 {fail}',
    notScored: '未评分',
    kpiScore: '健康分',
    kpiScoreLabel: '{hosts} 台设备 × {rules} 条规则',
    kpiPass: '通过',
    kpiPassLabel: '已评 {n} 项',
    kpiFail: '未通过',
    kpiFailLabel: '缺监控、监控项不支持、无数据等',
    kpiOther: '待人工 / 出错',
    kpiOtherLabel: '规则要求人看，或判定本身出错',
    emptyTitle: '还没有跑过基线检查',
    emptyDesc: '跑完第一轮后按计划自动执行。',
    emptyFiltered: '没有符合筛选条件的结果',
    colHost: '设备',
    colRule: '规则',
    colCategory: '分类',
    colSeverity: '严重度',
    colVerdict: '判定',
    colActual: '实测',
    colClass: '设备类型',
    fieldRemediation: '整改建议',
    expandRow: '展开整改建议',
    classNetwork: '网络设备',
    classServer: '服务器',
    classAll: '全部',
    eolTitle: '设备 EOL / 固件',
    eolDesc: '按资产清单和 SNMP sysDescr 识别厂商、型号、软件版本，对照本地 EOL 目录判定。不访问厂商网站。',
    eolKpiFail: '已过支持期',
    eolKpiFailLabel: '硬件或软件版本已 EOL',
    eolKpiManual: '待人工核对',
    eolKpiManualLabel: '识别不出厂商，或目录里没有这款',
    eolKpiPass: '仍受支持',
    eolKpiPassLabel: '匹配到的条目都还在支持期内',
    eolColDevice: '识别结果',
    eolUnverified: '目录待核实',
    eolUnverifiedHint: '这条判定用到的 EOL 目录条目还没有对照厂商公告核实过，请先到厂商 EOL 页面确认日期。',
    eolEmpty: '所有网络设备都仍受支持',
    eolNoRun: '跑过一轮基线检查后才有 EOL 结果',
    eolOldRun: '这一轮是旧版本跑的，没有设备识别明细；重新检查一次即可。',
    eolCatalogNote: 'EOL 目录是种子数据，条目默认「待核实」。可用 RST_EOL_CATALOG 指向你核实过的目录文件。',
    rulesCountAll: '共 {n} 条规则',
    rulesCountFiltered: '{shown} / {total} 条规则',
    rulesFilterPlaceholder: '按 ID、标题、分类、检查筛选',
    rulesFilterAria: '筛选规则',
    newRule: '新建规则',
    colRuleId: '规则 ID',
    colTitle: '标题',
    colCheck: '检查',
    colApplies: '适用',
    colEnabled: '状态',
    colSource: '来源',
    colActions: '操作',
    ruleEnabled: '启用',
    ruleDisabled: '停用',
    srcBuiltin: '内置',
    srcCustom: '自定义',
    confirmDelete: '确认删除',
    rulesEmpty: '没有规则',
    errLoadRules: '加载规则失败',
    errDelete: '删除失败',
    errSave: '保存失败',
    dlgCreateRule: '新建规则',
    dlgEditRule: '编辑规则',
    fieldRuleId: '规则 ID',
    fieldTitle: '标题',
    fieldCheck: '检查',
    fieldApplies: '适用设备',
    fieldParams: '参数（JSON）',
    fieldRemediationTpl: '整改建议',
    enableThisRule: '启用这条规则',
    errRuleIdRequired: '规则 ID 必填',
    errTitleRequired: '标题必填',
    errParamsJson: '参数不是合法的 JSON 对象',
    colFinishedAt: '完成时间',
    colRunId: '轮次 ID',
    colScore: '健康分',
    colPassFail: '通过 / 未通过',
    colHostsRules: '设备 × 规则',
    colTrigger: '触发',
    runsEmpty: '还没有历史轮次',
    errLoadRuns: '加载历史轮次失败',
    errLoadResults: '加载这一轮的结果失败',
    backToRuns: '返回轮次列表',
    runSummary: '健康分 {score} · 通过 {pass} · 未通过 {fail} · {results} 条结果',
    openRun: '查看轮次 {id}',
  },
  en: {
    title: 'Monitoring health',
    runNow: 'Check now',
    running: 'Checking…',
    errLoad: 'Could not load baseline results',
    errRun: 'Baseline check failed',
    tabResults: 'Results',
    tabEol: 'Device EOL / firmware',
    tabRules: 'Rules',
    tabRuns: 'Run history',
    verdictPass: 'Pass',
    verdictFail: 'Fail',
    verdictError: 'Error',
    verdictManualReview: 'Manual review',
    secSummary: 'Health overview',
    secTrend: 'Health trend',
    trendTitle: 'Health score trend',
    unitScore: 'score',
    trendEmpty: 'A trend needs at least two runs',
    verdictMix: 'Verdicts',
    unitResults: 'results',
    verdictMixEmpty: 'No results yet',
    secFilter: 'Filter',
    filterByVerdict: 'Filter by verdict',
    verdictAll: 'All verdicts',
    countHostsResults: '{hosts} {hosts|device|devices} · {results} {results|result|results}',
    secResults: 'Results',
    secHostScores: 'Device scores',
    hostScoresTitle: 'Device scores (worst first)',
    hostScoresDesc: 'pass ÷ (pass + fail). Errors and manual reviews are excluded.',
    hostScoreMeta: '{pass} pass · {fail} fail',
    notScored: 'Not scored',
    kpiScore: 'Health score',
    kpiScoreLabel: '{hosts} {hosts|device|devices} × {rules} {rules|rule|rules}',
    kpiPass: 'Pass',
    kpiPassLabel: '{n} assessed',
    kpiFail: 'Fail',
    kpiFailLabel: 'Missing monitoring, unsupported items, no data…',
    kpiOther: 'Manual / error',
    kpiOtherLabel: 'Needs a human, or the check itself failed',
    emptyTitle: 'No baseline check has run yet',
    emptyDesc: 'Later runs follow the schedule.',
    emptyFiltered: 'No results match the filter',
    colHost: 'Device',
    colRule: 'Rule',
    colCategory: 'Category',
    colSeverity: 'Severity',
    colVerdict: 'Verdict',
    colActual: 'Observed',
    colClass: 'Device class',
    fieldRemediation: 'Remediation',
    expandRow: 'Show remediation',
    classNetwork: 'Network',
    classServer: 'Server',
    classAll: 'All',
    eolTitle: 'Device EOL / firmware',
    eolDesc: 'Vendor, model and software version come from the inventory and SNMP sysDescr, judged against a local EOL catalog. No vendor site is contacted.',
    eolKpiFail: 'Past end of support',
    eolKpiFailLabel: 'Hardware or software train is EOL',
    eolKpiManual: 'Needs manual check',
    eolKpiManualLabel: 'Vendor not recognised, or model not in the catalog',
    eolKpiPass: 'Supported',
    eolKpiPassLabel: 'Every matching entry is still supported',
    eolColDevice: 'Identified as',
    eolUnverified: 'Catalog unverified',
    eolUnverifiedHint: 'The catalog entry behind this verdict has not been checked against the vendor notice. Confirm the date on the vendor EOL page first.',
    eolEmpty: 'Every network device is still supported',
    eolNoRun: 'EOL results appear after the first baseline run',
    eolOldRun: 'This run predates device identification details; run the check again.',
    eolCatalogNote: 'The EOL catalog is seed data and its entries default to “unverified”. Point RST_EOL_CATALOG at a catalog file you have verified.',
    rulesCountAll: '{n} {n|rule|rules}',
    rulesCountFiltered: '{shown} / {total} {total|rule|rules}',
    rulesFilterPlaceholder: 'Filter by ID, title, category, check',
    rulesFilterAria: 'Filter rules',
    newRule: 'New rule',
    colRuleId: 'Rule ID',
    colTitle: 'Title',
    colCheck: 'Check',
    colApplies: 'Applies to',
    colEnabled: 'Status',
    colSource: 'Source',
    colActions: 'Actions',
    ruleEnabled: 'Enabled',
    ruleDisabled: 'Disabled',
    srcBuiltin: 'Built-in',
    srcCustom: 'Custom',
    confirmDelete: 'Confirm delete',
    rulesEmpty: 'No rules',
    errLoadRules: 'Could not load rules',
    errDelete: 'Delete failed',
    errSave: 'Save failed',
    dlgCreateRule: 'New rule',
    dlgEditRule: 'Edit rule',
    fieldRuleId: 'Rule ID',
    fieldTitle: 'Title',
    fieldCheck: 'Check',
    fieldApplies: 'Applies to',
    fieldParams: 'Parameters (JSON)',
    fieldRemediationTpl: 'Remediation',
    enableThisRule: 'Enable this rule',
    errRuleIdRequired: 'Rule ID is required',
    errTitleRequired: 'Title is required',
    errParamsJson: 'Parameters must be a JSON object',
    colFinishedAt: 'Finished',
    colRunId: 'Run ID',
    colScore: 'Score',
    colPassFail: 'Pass / fail',
    colHostsRules: 'Devices × rules',
    colTrigger: 'Trigger',
    runsEmpty: 'No runs yet',
    errLoadRuns: 'Could not load run history',
    errLoadResults: 'Could not load this run’s results',
    backToRuns: 'Back to runs',
    runSummary: 'Score {score} · {pass} pass · {fail} fail · {results} {results|result|results}',
    openRun: 'Open run {id}',
  },
} satisfies Bundle<BaselineKey>
