// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** AI 配置页。样板见 `shell.ts` 开头。 */
export type AiSettingsKey =
  | 'title'
  | 'secOverview'
  | 'secRouting'
  | 'secChain'
  | 'chainTitle'
  | 'chainEmpty'
  | 'chainDescOk'
  | 'chainDescFailing'
  | 'chainActive'
  | 'chainLocked'
  | 'chainDescSingle'
  | 'chainStandby'
  | 'chainFailing'
  | 'chainLastOk'
  | 'chainNeverCalled'
  | 'actTitle'
  | 'actCalls'
  | 'actCallsUnit'
  | 'actFailed'
  | 'actAdminOnly'
  | 'actAuditOff'
  | 'actNoCalls'
  | 'secEmbedding'
  // 概览三张卡
  | 'ovLoading'
  | 'ovAvailability'
  | 'ovNoCallsYet'
  | 'ovFailingN'
  | 'ovAllOk'
  | 'ovEnabledOf'
  | 'ovFailoverChain'
  | 'ovChainLevels'
  | 'ovNoChain'
  | 'ovCalls24h'
  | 'ovAuditOff'
  | 'ovFailedN'
  | 'ovNoFailures'
  | 'ovAuditOffDesc'
  | 'ovFromAudit'
  | 'ovP95'
  | 'ovTotalFailures'
  | 'ovHasConsecutive'
  | 'ovNoConsecutive'
  | 'ovTotalDesc'
  | 'ovLastFailure'
  | 'ovNoRecord'
  // 模型路由
  | 'prSaved'
  | 'prConfirmRemove'
  | 'prTitle'
  | 'prDesc'
  | 'prReload'
  | 'prEmpty'
  | 'prAdd'
  | 'prSaving'
  | 'prSaveReload'
  | 'prUnsaved'
  | 'prDisabled'
  | 'prNoKey'
  | 'prFailing'
  | 'prOk'
  | 'prUnnamed'
  | 'prNoModel'
  | 'prNoBaseUrl'
  | 'prEnableAria'
  | 'prThisProvider'
  | 'prCollapse'
  | 'prExpand'
  | 'prRemove'
  | 'prRemoveAria'
  | 'prMoveUp'
  | 'prMoveUpAria'
  | 'prMoveDown'
  | 'prMoveDownAria'
  | 'prFieldKind'
  | 'prKindAria'
  | 'prOpenaiCompatible'
  | 'prFieldApiVersion'
  | 'prFieldDeployment'
  | 'prFieldModel'
  | 'prDeploymentPlaceholder'
  | 'prModelPlaceholder'
  | 'prKeyPasteNew'
  | 'prKeyKeep'
  | 'prKeyRequired'
  | 'prFieldTags'
  | 'prTagsPlaceholder'
  | 'prFieldTimeout'
  | 'prFieldReasoning'
  | 'prReasoningHint'
  | 'prReasoningAuto'
  | 'prReasoningOff'
  | 'prReasoningLow'
  | 'prReasoningHigh'
  | 'prLastError'
  | 'prAddFabric'
  | 'prFabricUrlPlaceholder'
  | 'prFabricUrlHint'
  | 'prFabricModelPlaceholder'
  | 'prFabricKeyPlaceholder'
  | 'prTest'
  | 'prTesting'
  | 'prTestOk'
  | 'prTestOkNoModels'
  | 'prTestModelMissing'
  | 'prPickModel'
  | 'prTestRequestId'
  | 'prFieldCaBundle'
  | 'prCaBundlePlaceholder'
  | 'prCaBundleHint'
  | 'prTlsVerify'
  | 'prTlsSkipWarn'
  // 向量模型
  | 'emEnabled'
  | 'emDisabled'
  | 'emMisconfigured'
  | 'emOkDims'
  | 'emErrTest'
  | 'emSavedDims'
  | 'emTitle'
  | 'emFieldModelId'
  | 'emRequired'
  | 'emReuseChatEndpoint'
  | 'emKeyReuse'
  | 'emKeyKeepWithTail'
  | 'emFieldDims'
  | 'emDimsPlaceholder'
  | 'emFieldEnable'
  | 'emDimsMismatch'
  | 'emCannotSaveYet'
  | 'emTestConnection'
  | 'azureUrlPlaceholder'
  // 反馈 tab（失败用例，仅管理员）
  | 'tabOverview'
  | 'tabFeedback'
  | 'fbTitle'
  | 'fbDesc'
  | 'fbSearch'
  | 'fbFilterAria'
  | 'fbFilterAll'
  | 'fbFilterSuggested'
  | 'fbFilterComment'
  | 'fbExport'
  | 'fbEmpty'
  | 'fbEmptyFiltered'
  | 'fbDelete'
  | 'fbDeleteConfirm'
  | 'fbDeleted'
  | 'fbComment'
  | 'fbGenerated'
  | 'fbSuggested'
  | 'fbEdited'
  | 'fbPrev'
  | 'fbNext'
  | 'fbPage'
  | 'fbShowCall'
  | 'fbHideCall'
  | 'fbNoQuestion'
  | 'fbCount'
  | 'prUntested'
  | 'chainDescUntested'
  | 'ovUntestedN'
  | 'prIdLocked'

export const aiSettingsCopy = {
  zh: {
    title: 'AI 配置',
    secOverview: '模型运行概览',
    secRouting: '模型路由',
    secChain: '故障转移链与调用活动',
    chainTitle: '故障转移链',
    chainEmpty: '还没有配置 provider。',
    chainDescOk: '{n} 个已启用，按顺序故障转移；全部正常。',
    chainDescFailing: '{n} 个已启用，{f} 个正在连续失败。',
    chainActive: '当前在用',
    chainLocked: '企业版才切换',
    chainDescSingle: '{n} 个已启用，但只用第一个；它出错时不会切到备用。',
    chainStandby: '待命 · 不切换',
    chainFailing: '连续失败 {n} 次',
    chainLastOk: '上次成功 {when}',
    chainNeverCalled: '还没调用过',
    actTitle: '调用活动（过去 24 小时）',
    actCalls: '调用',
    actCallsUnit: '次',
    actFailed: '失败',
    actAdminOnly: '仅管理员可见',
    actAuditOff: '审计未开启',
    actNoCalls: '这段时间没有调用',
    secEmbedding: '向量与嵌入',

    ovLoading: '正在读取 provider 状态…',
    ovAvailability: '模型可用率',
    ovNoCallsYet: '本次启动后还没调用',
    ovFailingN: '{n} 个在报错',
    ovAllOk: '全部正常',
    ovEnabledOf: '{enabled} / {total} 个 provider 启用中',
    ovFailoverChain: '故障转移链路',
    ovChainLevels: '{n} 级',
    ovNoChain: '没有可用的',
    ovCalls24h: '调用量（24 小时）',
    ovAuditOff: '审计未开启',
    ovFailedN: '{n} 次失败',
    ovNoFailures: '没有失败',
    ovAuditOffDesc: '在「对外通道 → 审计转发」打开审计后才有这项',
    ovFromAudit: '按审计记录统计',
    ovP95: 'p95 耗时',
    ovTotalFailures: '累计失败',
    ovHasConsecutive: '有 provider 连续失败',
    ovNoConsecutive: '当前无连续失败',
    ovTotalDesc: '网关启动以来的累计值，不随时间窗变',
    ovLastFailure: '最近一次失败',
    ovNoRecord: '没有记录',

    prSaved: '已保存并重载',
    prConfirmRemove: '确定移除该 provider？保存后会从 yaml 中删除。',
    prTitle: '模型路由',
    prDesc: '按列表顺序故障转移',
    prReload: '重载',
    prEmpty:
      '列表为空。保存空列表会让所有 LLM 调用失败，替换 provider 的顺序是：先「新增 provider」把新的填好，再删掉旧的，最后保存。',
    prAdd: '新增 provider',
    prSaving: '保存中',
    prSaveReload: '保存并重载',
    prUnsaved: '未保存',
    prDisabled: '已停用',
    prNoKey: '缺 Key',
    prFailing: '失败 {n}',
    prOk: '正常',
    prUnnamed: '（未命名）',
    prNoModel: '未填模型',
    prNoBaseUrl: '未填 base url',
    prEnableAria: '启用 {name}',
    prThisProvider: '这个 provider',
    prCollapse: '收起设置',
    prExpand: '展开设置',
    prRemove: '移除',
    prRemoveAria: '移除 {name}',
    prMoveUp: '上移',
    prMoveUpAria: '上移 {name}',
    prMoveDown: '下移',
    prMoveDownAria: '下移 {name}',
    prFieldKind: '类型',
    prKindAria: 'provider 类型',
    prOpenaiCompatible: 'openai（含兼容网关）',
    prFieldApiVersion: 'API 版本',
    prFieldDeployment: '部署名（不是模型名）',
    prFieldModel: '模型',
    prDeploymentPlaceholder: 'deployment 名称',
    prModelPlaceholder: 'ark-code-latest 或 endpoint id',
    prKeyPasteNew: '粘贴新 key',
    prKeyKeep: '留空保留现有 key（尾 4 位 {last4}）',
    prKeyRequired: '尚未设置 key，必填',
    prFieldTags: '标签',
    prTagsPlaceholder: 'primary,cloud（逗号分隔）',
    prFieldTimeout: '超时',
    prFieldReasoning: '推理强度',
    prReasoningHint: '思考模型（豆包 / GPT-5 / Claude / Qwen3 等）先推理再作答。「自动」按任务定：起标题、想角度这类不推理，故障调查这类才推理。模型慢得难受选「关」，只要最准选「高」——覆盖所有任务。',
    prReasoningAuto: '自动（推荐）',
    prReasoningOff: '关',
    prReasoningLow: '低',
    prReasoningHigh: '高',
    prLastError: '最后一次调用失败：{err}',
    prAddFabric: '新增 RST AI Fabric（内网 vLLM）',
    prFabricUrlPlaceholder: 'http://<网关地址>:8080/v1',
    prFabricUrlHint: 'RST AI Fabric 的 OpenAI 兼容地址：默认端口 8080，以 /v1 结尾。前面套了 nginx 的写 https。',
    prFabricModelPlaceholder: '平台别名，如 qwen3-32b（点「测试连接」从列表里选）',
    prFabricKeyPlaceholder: 'sk-rst-…（每个产品实例一个 Key）',
    prTest: '测试连接',
    prTesting: '测试中',
    prTestOk: '连接成功：这个 Key 可用 {n} 个模型。',
    prTestOkNoModels: '连接成功，但这个 Key 没有可用的模型。请联系模型平台管理员授权。',
    prTestModelMissing: '当前填的模型 {model} 不在这个 Key 可用的列表里，请从下面选一个。',
    prPickModel: '从可用模型中选择',
    prTestRequestId: 'Request ID：{id}（可在模型平台的调用日志里查）',
    prFieldCaBundle: 'CA 证书路径',
    prCaBundlePlaceholder: '/etc/rst/fabric-ca.pem',
    prCaBundleHint: 'https 网关用自签名或私有 CA 证书时，填网关所在机器上的 PEM 文件路径；留空用系统根证书。',
    prTlsVerify: '校验 TLS 证书',
    prTlsSkipWarn: '已关闭证书校验：连接（包括 API Key）可被中间人窃听或篡改。只用于内网排障，排障后请填写 CA 证书路径并重新打开校验。',

    emEnabled: '知识库已启用',
    emDisabled: '未配置',
    emMisconfigured: '配置有误',
    emOkDims: '连通，维度 {dims}',
    emErrTest: '测试失败',
    emSavedDims: '已保存，维度 {dims}',
    emTitle: '知识库向量模型（Embedding）',
    emFieldModelId: '模型 ID',
    emRequired: '必填',
    emReuseChatEndpoint: '留空复用聊天模型端点',
    emKeyReuse: '留空复用聊天模型 key',
    emKeyKeepWithTail: '留空保留现有 key（尾 4 位 {last4}）',
    emFieldDims: '向量维度',
    emDimsPlaceholder: '测试连接后自动填入',
    emFieldEnable: '启用',
    emDimsMismatch: '现有 KB 索引是 {kbDims} 维，当前模型是 {dims} 维。保存会被服务端拒绝，得先重建索引。',
    emCannotSaveYet: '测试通过前无法保存',
    emTestConnection: '测试连接',
    azureUrlPlaceholder: 'https://<资源名>.openai.azure.com',

    tabOverview: "模型与路由",
    tabFeedback: "反馈",
    fbTitle: "失败用例",
    fbDesc: "用户点了「不对」的查询都会记在这里，作为改提示词时的回归评测集。",
    fbSearch: "搜索问题或备注",
    fbFilterAria: "筛选失败用例",
    fbFilterAll: "全部",
    fbFilterSuggested: "有建议的 API 调用",
    fbFilterComment: "有备注",
    fbExport: "导出 JSON",
    fbEmpty: "还没有失败用例。",
    fbEmptyFiltered: "没有符合条件的失败用例。",
    fbDelete: "删除",
    fbDeleteConfirm: "删除这条失败用例？此操作不可撤销。",
    fbDeleted: "已删除",
    fbComment: "备注",
    fbGenerated: "生成的 API 调用",
    fbSuggested: "建议的 API 调用",
    fbEdited: "用户改过",
    fbPrev: "上一页",
    fbNext: "下一页",
    fbPage: "第 {page} / {pages} 页",
    fbShowCall: "查看 API 调用",
    fbHideCall: "收起",
    fbNoQuestion: "（没有问题文本）",
    fbCount: "{n} 条",
    prUntested: '本次启动后未调用',
    chainDescUntested: '{n} 个已启用，按顺序故障转移；{u} 个自网关本次启动后还没调用过，状态未知。',
    ovUntestedN: '{n} 个本次启动后未调用',
    prIdLocked: '保存后 ID 不能改（已存的 Key 按 ID 找）。要换名字：删掉这一行，再新加一个。',
  },
  en: {
    title: 'AI settings',
    secOverview: 'Model activity',
    secRouting: 'Model routing',
    secChain: 'Failover chain and call activity',
    chainTitle: 'Failover chain',
    chainEmpty: 'No providers configured yet.',
    chainDescOk: '{n} enabled, tried in order; all healthy.',
    chainDescFailing: '{n} enabled, {f} failing consecutively.',
    chainActive: 'In use',
    chainLocked: 'Enterprise only',
    chainDescSingle: '{n} enabled, but only the first is used; no switch to a backup when it fails.',
    chainStandby: 'Standby · no switch',
    chainFailing: '{n} consecutive failures',
    chainLastOk: 'last success {when}',
    chainNeverCalled: 'never called',
    actTitle: 'Call activity (last 24 hours)',
    actCalls: 'Calls',
    actCallsUnit: 'calls',
    actFailed: 'Failed',
    actAdminOnly: 'Admins only',
    actAuditOff: 'Audit is off',
    actNoCalls: 'No calls in this window',
    secEmbedding: 'Vectors and embeddings',

    ovLoading: 'Reading provider status…',
    ovAvailability: 'Model availability',
    ovNoCallsYet: 'No calls since this start',
    ovFailingN: '{n} failing',
    ovAllOk: 'All healthy',
    ovEnabledOf: '{enabled} of {total} {total|provider|providers} enabled',
    ovFailoverChain: 'Failover chain',
    ovChainLevels: '{n} deep',
    ovNoChain: 'none available',
    ovCalls24h: 'Calls (24h)',
    ovAuditOff: 'Auditing is off',
    ovFailedN: '{n} failed',
    ovNoFailures: 'No failures',
    ovAuditOffDesc: 'Turn auditing on under Outbound channels → Audit forwarding to get this figure',
    ovFromAudit: 'Counted from the audit log',
    ovP95: 'p95 latency',
    ovTotalFailures: 'Failures since start',
    ovHasConsecutive: 'A provider is failing repeatedly',
    ovNoConsecutive: 'No consecutive failures',
    ovTotalDesc: 'Cumulative since the gateway started; does not follow the time window',
    ovLastFailure: 'Last failure',
    ovNoRecord: 'no record',

    prSaved: 'Saved and reloaded',
    prConfirmRemove: 'Remove this provider? Saving deletes it from the yaml.',
    prTitle: 'Model routing',
    prDesc: 'Failover follows the list order',
    prReload: 'Reload',
    prEmpty:
      'The list is empty. Saving an empty list makes every LLM call fail. To replace a provider: add the new one first, then delete the old one, then save.',
    prAdd: 'Add a provider',
    prSaving: 'Saving',
    prSaveReload: 'Save and reload',
    prUnsaved: 'unsaved',
    prDisabled: 'disabled',
    prNoKey: 'no key',
    prFailing: '{n} {n|failure|failures}',
    prOk: 'healthy',
    prUnnamed: '(unnamed)',
    prNoModel: 'no model',
    prNoBaseUrl: 'no base url',
    prEnableAria: 'Enable {name}',
    prThisProvider: 'this provider',
    prCollapse: 'Collapse the settings',
    prExpand: 'Expand the settings',
    prRemove: 'Remove',
    prRemoveAria: 'Remove {name}',
    prMoveUp: 'Move up',
    prMoveUpAria: 'Move {name} up',
    prMoveDown: 'Move down',
    prMoveDownAria: 'Move {name} down',
    prFieldKind: 'Kind',
    prKindAria: 'Provider kind',
    prOpenaiCompatible: 'openai (and compatible gateways)',
    prFieldApiVersion: 'API version',
    prFieldDeployment: 'Deployment name (not the model name)',
    prFieldModel: 'Model',
    prDeploymentPlaceholder: 'deployment name',
    prModelPlaceholder: 'ark-code-latest or an endpoint id',
    prKeyPasteNew: 'Paste a new key',
    prKeyKeep: 'Leave empty to keep the current key (ending {last4})',
    prKeyRequired: 'No key set yet — required',
    prFieldTags: 'Tags',
    prTagsPlaceholder: 'primary,cloud (comma-separated)',
    prFieldTimeout: 'Timeout',
    prFieldReasoning: 'Reasoning',
    prReasoningHint: 'Reasoning models (Doubao / GPT-5 / Claude / Qwen3 …) think before answering. "Auto" decides per task: no thinking for titles or angle suggestions, thinking for fault investigation. Pick "Off" if the model is painfully slow, "High" if accuracy is all that matters — either overrides every task.',
    prReasoningAuto: 'Auto (recommended)',
    prReasoningOff: 'Off',
    prReasoningLow: 'Low',
    prReasoningHigh: 'High',
    prLastError: 'Last call failed: {err}',
    prAddFabric: 'Add RST AI Fabric (intranet vLLM)',
    prFabricUrlPlaceholder: 'http://<gateway>:8080/v1',
    prFabricUrlHint: 'The OpenAI-compatible address of RST AI Fabric: port 8080 by default, ending in /v1. Use https if it sits behind nginx.',
    prFabricModelPlaceholder: 'Platform alias, e.g. qwen3-32b (use "Test connection" to pick from the list)',
    prFabricKeyPlaceholder: 'sk-rst-… (one key per product instance)',
    prTest: 'Test connection',
    prTesting: 'Testing',
    prTestOk: 'Connected: this key may use {n} {n|model|models}.',
    prTestOkNoModels: 'Connected, but this key may not use any model. Ask the model platform administrator for access.',
    prTestModelMissing: 'The model {model} is not in the list this key may use; pick one below.',
    prPickModel: 'Pick from the available models',
    prTestRequestId: 'Request ID: {id} (look it up in the model platform call log)',
    prFieldCaBundle: 'CA bundle path',
    prCaBundlePlaceholder: '/etc/rst/fabric-ca.pem',
    prCaBundleHint: 'For an https gateway with a self-signed or private-CA certificate, the PEM file path on the gateway host. Leave empty to use the system roots.',
    prTlsVerify: 'Verify the TLS certificate',
    prTlsSkipWarn: 'Certificate verification is off: the connection, API key included, can be read or altered by a man in the middle. Use this only for intranet troubleshooting, then set the CA bundle path and turn verification back on.',

    emEnabled: 'Runbooks enabled',
    emDisabled: 'Not configured',
    emMisconfigured: 'Misconfigured',
    emOkDims: 'Reachable, {dims} {dims|dimension|dimensions}',
    emErrTest: 'Test failed',
    emSavedDims: 'Saved, {dims} {dims|dimension|dimensions}',
    emTitle: 'Runbook embedding model',
    emFieldModelId: 'Model ID',
    emRequired: 'Required',
    emReuseChatEndpoint: 'Leave empty to reuse the chat model endpoint',
    emKeyReuse: 'Leave empty to reuse the chat model key',
    emKeyKeepWithTail: 'Leave empty to keep the current key (ending {last4})',
    emFieldDims: 'Vector dimensions',
    emDimsPlaceholder: 'Filled in automatically after the test',
    emFieldEnable: 'Enable',
    emDimsMismatch:
      'The existing KB index is {kbDims}-dimensional and this model is {dims}. The server would refuse the save — rebuild the index first.',
    emCannotSaveYet: 'Cannot save until the test passes',
    emTestConnection: 'Test connection',
    azureUrlPlaceholder: 'https://<resource-name>.openai.azure.com',

    tabOverview: "Models and routing",
    tabFeedback: "Feedback",
    fbTitle: "Failed cases",
    fbDesc: "Every query a user marked as wrong lands here; it is the regression set for prompt changes.",
    fbSearch: "Search question or comment",
    fbFilterAria: "Filter failed cases",
    fbFilterAll: "All",
    fbFilterSuggested: "With a suggested API call",
    fbFilterComment: "With a comment",
    fbExport: "Export JSON",
    fbEmpty: "No failed cases yet.",
    fbEmptyFiltered: "No failed cases match.",
    fbDelete: "Delete",
    fbDeleteConfirm: "Delete this failed case? This cannot be undone.",
    fbDeleted: "Deleted",
    fbComment: "Comment",
    fbGenerated: "Generated API call",
    fbSuggested: "Suggested API call",
    fbEdited: "Edited by user",
    fbPrev: "Previous",
    fbNext: "Next",
    fbPage: "Page {page} of {pages}",
    fbShowCall: "Show API call",
    fbHideCall: "Hide",
    fbNoQuestion: "(no question text)",
    fbCount: "{n} {n|case|cases}",
    prUntested: 'not called since start',
    chainDescUntested: '{n} enabled, tried in order; {u} not called since the gateway started, so their health is unknown.',
    ovUntestedN: '{n} not called since start',
    prIdLocked: 'The ID is fixed once saved (the stored key is looked up by ID). To rename, remove this row and add a new one.',
  },
} satisfies Bundle<AiSettingsKey>
