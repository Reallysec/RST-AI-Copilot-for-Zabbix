// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 触发器与监控配置页（/detection-rules）：触发器生成 + 监控配置助手四个标签。 */
export type DetectionRuleKey =
  | 'title'
  | 'tabTrigger'
  | 'tabItemKey'
  | 'tabTemplate'
  | 'tabLld'
  | 'tabUnsupported'
  | 'handoffNote'
  | 'errGenerate'
  | 'okSaved'
  | 'errSave'
  | 'secIntent'
  | 'secResult'
  | 'cardIntentTitle'
  | 'fieldIndex'
  | 'fieldIndexPlaceholder'
  | 'fieldIntent'
  | 'intentPlaceholder'
  | 'fieldRuleType'
  | 'ruleTypeAuto'
  | 'ruleType_threshold'
  | 'ruleType_aggregate'
  | 'ruleType_nodata'
  | 'generate'
  | 'generating'
  | 'stop'
  | 'streaming'
  | 'examples'
  | 'ex1'
  | 'ex1q'
  | 'ex2'
  | 'ex2q'
  | 'ex3'
  | 'ex3q'
  | 'savedRules'
  | 'errLoadSaved'
  | 'errDeleteSaved'
  | 'confirmDelete'
  | 'loadFailed'
  | 'noSavedRules'
  | 'untitled'
  | 'exportLibrary'
  | 'cardRuleTitle'
  | 'confidence'
  | 'ragUsed'
  | 'labelTags'
  | 'labelExpression'
  | 'labelRecovery'
  | 'showFullJson'
  | 'copyJson'
  | 'exportJson'
  | 'saveRule'
  | 'showDeploySteps'
  | 'moreActions'
  | 'step1'
  | 'step2'
  | 'step3Strong'
  | 'step3Rest'
  | 'step4'
  | 'statusDisabled'
  | 'disabledTitle'
  | 'refusalTitle'
  | 'suggestLabel'
  | 'suggestBody'
  | 'hostsLabel'
  | 'selectAll'
  | 'selectNone'
  | 'create'
  | 'createConfirm'
  | 'creating'
  | 'created'
  | 'createdOne'
  | 'createdMany'
  | 'createdBody'
  | 'openInZabbix'
  | 'errCreate'
  | 'readOnlyHint'
  // 监控配置助手
  | 'fieldQuestion'
  | 'fieldVendor'
  | 'vendorPlaceholder'
  | 'itemKeyPlaceholder'
  | 'itemKeyRun'
  | 'itemKeyEx1'
  | 'itemKeyEx2'
  | 'itemKeyEx3'
  | 'suggestionsTitle'
  | 'noSuggestions'
  | 'kbVerified'
  | 'kbUnverified'
  | 'lldBadge'
  | 'colKey'
  | 'colOid'
  | 'colType'
  | 'colValueType'
  | 'colUnits'
  | 'colDelay'
  | 'colPreprocessing'
  | 'templateHint'
  | 'fieldHost'
  | 'hostPlaceholder'
  | 'hostsLoading'
  | 'hostsEmpty'
  | 'templateRun'
  | 'templateTitle'
  | 'noTemplates'
  | 'missingInfo'
  | 'lldPlaceholder'
  | 'lldRun'
  | 'lldTitle'
  | 'lldRefused'
  | 'lldDraftOnly'
  | 'lldRule'
  | 'lldFilter'
  | 'lldItemProtos'
  | 'lldTriggerProtos'
  | 'lldLifetime'
  | 'hostOptional'
  | 'allHosts'
  | 'unsupportedRun'
  | 'unsupportedTitle'
  | 'unsupportedNone'
  | 'degradedHint'
  | 'cause'
  | 'fixSteps'
  | 'suggestedKey'
  | 'suggestedOid'
  | 'zabbixError'
  | 'errIndexRequired'
  | 'errHostRequired'

export const detectionRuleCopy = {
  zh: {
    title: '触发器与监控配置',
    tabTrigger: '触发器',
    tabItemKey: '监控项 / OID',
    tabTemplate: '模板推荐',
    tabLld: '自动发现（LLD）',
    tabUnsupported: '不支持监控项',
    handoffNote: '已从对话带入需求，可按需调整。',
    errGenerate: '生成触发器失败',
    okSaved: '已存入触发器库 · 全队可见',
    errSave: '保存失败',
    secIntent: '告警意图',
    secResult: '生成结果',
    cardIntentTitle: '描述告警意图',
    fieldIndex: '主机组',
    fieldIndexPlaceholder: '主机组名，如 Network devices',
    fieldIntent: '告警意图',
    intentPlaceholder: '例如：核心交换机任一接口入方向带宽利用率 5 分钟平均超过 80% 时告警',
    fieldRuleType: '触发器类型',
    ruleTypeAuto: '自动',
    ruleType_threshold: '阈值',
    ruleType_aggregate: '计数聚合',
    ruleType_nodata: '无数据',
    generate: '生成触发器',
    generating: '生成中…',
    stop: '停止',
    streaming: '模型输出中 · 已接收 {n} 字',
    examples: '示例',
    ex1: '接口 5 分钟平均利用率超过 80%',
    ex1q: '当设备任一接口 net.if.in 5 分钟平均速率超过接口带宽 80% 时告警',
    ex2: '10 分钟内接口 up/down 抖动 ≥ 3 次',
    ex2q: '当同一接口的 ifOperStatus 在 10 分钟内变化 3 次及以上时告警（链路抖动）',
    ex3: '设备 5 分钟无 ICMP 响应',
    ex3q: '当设备 icmpping 连续 5 分钟没有数据或全部为 0 时告警，提示设备可能离线',
    savedRules: '触发器库',
    errLoadSaved: '加载失败',
    errDeleteSaved: '删除失败',
    confirmDelete: '从触发器库删除「{name}」？此操作不可撤销。',
    loadFailed: '加载失败：{err}',
    noSavedRules: '触发器库还是空的',
    untitled: '（未命名）',
    exportLibrary: '导出整库',
    cardRuleTitle: '生成的触发器',
    confidence: '置信度 {level}',
    ragUsed: '参考了 {n} 篇知识库文档',
    labelTags: '标签',
    labelExpression: '触发器表达式',
    labelRecovery: '恢复表达式',
    showFullJson: '查看完整触发器 JSON',
    copyJson: '复制 JSON 到剪贴板',
    exportJson: '下载 JSON 文件',
    saveRule: '存入团队触发器库',
    showDeploySteps: '显示在 Zabbix 手工部署的步骤',
    moreActions: '更多',
    step1: '进入 Zabbix → 数据采集 → 主机 → 选择设备 → 触发器 → 创建触发器',
    step2: '粘贴触发器表达式与恢复表达式，设置名称与严重性',
    step3Strong: '保留「已禁用」状态',
    step3Rest: '，先观察一段时间是否误报',
    step4: '确认误报率可接受后再启用',
    statusDisabled: 'disabled',
    disabledTitle: '运维评审后再手动启用',
    refusalTitle: '模型没有生成触发器',
    suggestLabel: '建议：',
    suggestBody: '把触发条件、时间窗和监控项 key 写清楚（例如 net.if.in[ifHCInOctets.1] / icmpping），或用上方示例作为模板。',
    hostsLabel: '在哪些设备上创建（{n}/{total}）',
    selectAll: '全选',
    selectNone: '清空',
    create: '在 Zabbix 创建（禁用状态）',
    createConfirm: '确认创建？再点一次',
    creating: '创建中…',
    created: '已创建',
    createdOne: '触发器已创建（禁用状态）',
    createdMany: '已在 {n} 台设备创建触发器（禁用状态）',
    createdBody: '当前均为 disabled，请在 Zabbix 评审后手动启用。',
    openInZabbix: '在 Zabbix 中查看',
    errCreate: '创建失败：{err}',
    readOnlyHint: '查看者：可以生成和查看，不能写入 Zabbix 或触发器库。',

    fieldQuestion: '需求',
    fieldVendor: '厂商 / 型号（可选）',
    vendorPlaceholder: '如 Huawei S5700、Cisco IOS-XE、H3C',
    itemKeyPlaceholder: '例如：采集交换机每个接口的入方向流量（bps）',
    itemKeyRun: '给出监控项',
    itemKeyEx1: '每个接口的入/出流量（bps）',
    itemKeyEx2: '设备 CPU 利用率',
    itemKeyEx3: '光模块收光功率',
    suggestionsTitle: '建议的监控项',
    noSuggestions: '模型没有给出可用的监控项，换个说法再试。',
    kbVerified: '知识库已核对',
    kbUnverified: '未核对，请先在测试设备上验证',
    lldBadge: 'LLD 原型',
    colKey: 'Key',
    colOid: 'SNMP OID',
    colType: '类型',
    colValueType: '值类型',
    colUnits: '单位',
    colDelay: '间隔',
    colPreprocessing: '预处理',
    templateHint: '官方模板可能已覆盖：{name}',
    fieldHost: '设备',
    hostPlaceholder: '选择设备',
    hostsLoading: '正在读取设备…',
    hostsEmpty: '这个主机组下没有设备',
    templateRun: '推荐模板',
    templateTitle: '推荐的模板',
    noTemplates: '没有合适的模板。',
    missingInfo: '还需要的信息：{text}',
    lldPlaceholder: '例如：自动发现交换机所有 up 状态的物理接口，采集出入流量和错包',
    lldRun: '生成 LLD 草稿',
    lldTitle: '发现规则草稿',
    lldRefused: '模型没有生成发现规则',
    lldDraftOnly: '这是草稿，请在 Zabbix 模板里手工创建并在测试设备上验证。',
    lldRule: '发现规则',
    lldFilter: '过滤条件（{op}）',
    lldItemProtos: '监控项原型（{n}）',
    lldTriggerProtos: '触发器原型（{n}）',
    lldLifetime: '保留 {v}',
    hostOptional: '设备（可选）',
    allHosts: '整个主机组',
    unsupportedRun: '诊断',
    unsupportedTitle: '不支持的监控项（{n}）',
    unsupportedNone: '没有不支持的监控项。',
    degradedHint: '模型不可用，以下仅按错误文本做了初步分类。',
    cause: '原因',
    fixSteps: '修复步骤',
    suggestedKey: '建议 key',
    suggestedOid: '建议 OID',
    zabbixError: 'Zabbix 错误',
    errIndexRequired: '请填写主机组',
    errHostRequired: '请选择设备',
  },
  en: {
    title: 'Triggers & items',
    tabTrigger: 'Trigger',
    tabItemKey: 'Item key / OID',
    tabTemplate: 'Templates',
    tabLld: 'Discovery (LLD)',
    tabUnsupported: 'Unsupported items',
    handoffNote: 'Brought over from the chat — adjust as needed.',
    errGenerate: 'Could not generate the trigger',
    okSaved: 'Saved to the trigger library · visible to the whole team',
    errSave: 'Save failed',
    secIntent: 'Alert intent',
    secResult: 'Result',
    cardIntentTitle: 'Describe the alert',
    fieldIndex: 'Host group',
    fieldIndexPlaceholder: 'Host group name, e.g. Network devices',
    fieldIntent: 'Alert intent',
    intentPlaceholder: 'e.g. alert when any core-switch interface averages over 80% inbound utilisation for 5 minutes',
    fieldRuleType: 'Trigger type',
    ruleTypeAuto: 'Auto',
    ruleType_threshold: 'Threshold',
    ruleType_aggregate: 'Count / aggregate',
    ruleType_nodata: 'No data',
    generate: 'Generate trigger',
    generating: 'Generating…',
    stop: 'Stop',
    streaming: 'Model is writing · {n} {n|character|characters}',
    examples: 'Examples',
    ex1: 'Interface over 80% for 5 minutes',
    ex1q: 'Alert when any interface net.if.in 5-minute average exceeds 80% of the interface bandwidth',
    ex2: 'Interface flaps ≥ 3 times in 10 minutes',
    ex2q: 'Alert when the same interface ifOperStatus changes 3 or more times within 10 minutes (link flapping)',
    ex3: 'No ICMP reply for 5 minutes',
    ex3q: 'Alert when icmpping has no data or is all 0 for 5 minutes, meaning the device may be down',
    savedRules: 'Trigger library',
    errLoadSaved: 'Could not load',
    errDeleteSaved: 'Could not delete',
    confirmDelete: 'Delete "{name}" from the trigger library? This cannot be undone.',
    loadFailed: 'Could not load: {err}',
    noSavedRules: 'The trigger library is empty',
    untitled: '(untitled)',
    exportLibrary: 'Export all',
    cardRuleTitle: 'Generated trigger',
    confidence: 'Confidence {level}',
    ragUsed: 'Used {n} knowledge-base documents',
    labelTags: 'Tags',
    labelExpression: 'Trigger expression',
    labelRecovery: 'Recovery expression',
    showFullJson: 'Show the full trigger JSON',
    copyJson: 'Copy JSON to clipboard',
    exportJson: 'Download JSON file',
    saveRule: 'Save to team library',
    showDeploySteps: 'Show steps to deploy it in Zabbix by hand',
    moreActions: 'More',
    step1: 'Zabbix → Data collection → Hosts → pick the device → Triggers → Create trigger',
    step2: 'Paste the expression and recovery expression, set the name and severity',
    step3Strong: 'Keep it disabled',
    step3Rest: ' and watch for false alarms for a while',
    step4: 'Enable it once the false-alarm rate is acceptable',
    statusDisabled: 'disabled',
    disabledTitle: 'Enable it by hand after review',
    refusalTitle: 'The model did not produce a trigger',
    suggestLabel: 'Suggestion: ',
    suggestBody: 'State the condition, time window and item key (e.g. net.if.in[ifHCInOctets.1] / icmpping), or start from an example above.',
    hostsLabel: 'Create on which devices ({n}/{total})',
    selectAll: 'All',
    selectNone: 'None',
    create: 'Create in Zabbix (disabled)',
    createConfirm: 'Create it? Click again',
    creating: 'Creating…',
    created: 'Created',
    createdOne: 'Trigger created (disabled)',
    createdMany: 'Trigger created on {n} {n|device|devices} (disabled)',
    createdBody: 'They are disabled. Review them in Zabbix and enable by hand.',
    openInZabbix: 'Open in Zabbix',
    errCreate: 'Create failed: {err}',
    readOnlyHint: 'Viewer: you can generate and view, but not write to Zabbix or the library.',

    fieldQuestion: 'Requirement',
    fieldVendor: 'Vendor / model (optional)',
    vendorPlaceholder: 'e.g. Huawei S5700, Cisco IOS-XE, H3C',
    itemKeyPlaceholder: 'e.g. collect inbound traffic (bps) on every switch interface',
    itemKeyRun: 'Suggest items',
    itemKeyEx1: 'In/out traffic per interface (bps)',
    itemKeyEx2: 'Device CPU utilisation',
    itemKeyEx3: 'Optical receive power',
    suggestionsTitle: 'Suggested items',
    noSuggestions: 'The model gave no usable item. Try rephrasing.',
    kbVerified: 'Checked against the knowledge base',
    kbUnverified: 'Unverified — test it on a lab device first',
    lldBadge: 'LLD prototype',
    colKey: 'Key',
    colOid: 'SNMP OID',
    colType: 'Type',
    colValueType: 'Value type',
    colUnits: 'Units',
    colDelay: 'Interval',
    colPreprocessing: 'Preprocessing',
    templateHint: 'An official template may already cover this: {name}',
    fieldHost: 'Device',
    hostPlaceholder: 'Pick a device',
    hostsLoading: 'Loading devices…',
    hostsEmpty: 'No devices in this host group',
    templateRun: 'Recommend templates',
    templateTitle: 'Recommended templates',
    noTemplates: 'No suitable template.',
    missingInfo: 'Still needed: {text}',
    lldPlaceholder: 'e.g. discover every physical interface that is up and collect in/out traffic and errors',
    lldRun: 'Draft LLD rule',
    lldTitle: 'Discovery rule draft',
    lldRefused: 'The model did not produce a discovery rule',
    lldDraftOnly: 'This is a draft. Create it in a Zabbix template by hand and test it on a lab device.',
    lldRule: 'Discovery rule',
    lldFilter: 'Filter ({op})',
    lldItemProtos: 'Item prototypes ({n})',
    lldTriggerProtos: 'Trigger prototypes ({n})',
    lldLifetime: 'keep {v}',
    hostOptional: 'Device (optional)',
    allHosts: 'Whole host group',
    unsupportedRun: 'Diagnose',
    unsupportedTitle: 'Unsupported items ({n})',
    unsupportedNone: 'No unsupported items.',
    degradedHint: 'The model is unavailable; items are only classified by their error text.',
    cause: 'Cause',
    fixSteps: 'Fix steps',
    suggestedKey: 'Suggested key',
    suggestedOid: 'Suggested OID',
    zabbixError: 'Zabbix error',
    errIndexRequired: 'Enter a host group',
    errHostRequired: 'Pick a device',
  },
} satisfies Bundle<DetectionRuleKey>
