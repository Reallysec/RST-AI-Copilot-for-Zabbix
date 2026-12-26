// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 设置页（+ 通知页里的审计转发卡）。样板见 `shell.ts` 开头。 */
export type SettingsKey =
  | 'title'
  | 'secZabbix'
  | 'secFeishu'
  | 'secDataAccess'
  | 'secVersion'
  | 'secContent'
  | 'secRbac'
  | 'cardRbacTitle'
  | 'rbacDesc'
  | 'rbacAnalyst'
  | 'rbacViewer'
  | 'permProblemAck'
  | 'permTriggerCreate'
  | 'permMaintenanceApply'
  | 'permScriptExecute'
  | 'permAiUse'
  | 'fieldSod'
  | 'sodDesc'
  | 'sodEnvLocked'
  | 'sodNeedsEnterprise'
  | 'fwdLocked'
  | 'fwdLockedAction'
  | 'cardDataTitle'
  | 'fieldWhitelist'
  | 'whitelistDesc'
  | 'fieldMasking'
  | 'maskCloud'
  | 'maskPrivate'
  | 'maskAirgapped'
  | 'maskingBlocked'
  // Zabbix 连接
  | 'cardZabbixTitle'
  | 'zabbixEnvNote'
  | 'fieldZabbixUrl'
  | 'zabbixUrlDesc'
  | 'connOk'
  | 'connOkVersion'
  | 'connFail'
  | 'connTesting'
  | 'connUnverified'
  | 'connUnsupported'
  | 'connUnsupportedBody'
  | 'currentConfig'
  | 'testing'
  | 'testConnection'
  | 'fieldAuth'
  | 'authToken'
  | 'authPassword'
  | 'fieldToken'
  | 'tokenDesc'
  | 'fieldUser'
  | 'fieldPassword'
  | 'errConnect'
  | 'zabbixNotSet'
  | 'saveConnection'
  | 'savingConnection'
  | 'connectionSaved'
  | 'secretKept'
  // 审计卡
  | 'auditCardTitle'
  | 'auditEnable'
  | 'auditIndex'
  | 'auditIndexDesc'
  | 'syslogDesc'
  | 'webhookDesc'
  | 'keepCurrent'
  | 'tlsVerify'
  | 'tlsVerifyDesc'
  | 'tlsDefault'
  | 'tlsOn'
  | 'tlsOff'
  // 在线更新
  | 'updateStaged'
  | 'updateCardTitle'
  | 'updateReady'
  | 'updateCurrentVersion'
  | 'updateFound'
  | 'updateStagedPending'
  | 'updateLatest'
  | 'updateUnchecked'
  | 'updateUncheckedShort'
  | 'updateDownloadTitle'
  | 'updateDownloading'
  | 'updateDownload'
  | 'updateStagedShort'
  | 'updateCheckNow'
  | 'updateChecking'
  // 内容包
  | 'contentCardTitle'
  | 'contentActive'
  | 'contentNone'
  | 'contentAppliedBy'
  | 'contentAssets'
  | 'contentImportTitle'
  | 'contentImportDesc'
  | 'contentTokenPlaceholder'
  | 'contentImport'
  | 'contentImporting'
  | 'contentImported'
  | 'contentRollbackTitle'
  | 'contentRollback'
  | 'contentRolledBack'
  | 'contentConfirmRollback'
  | 'contentCurrent'
  // 保存浮条
  | 'unsavedChanges'
  | 'discard'
  | 'saveAndApply'
  | 'auditSyslogUrl'
  | 'auditWebhookUrl'
  | 'auditWebhookHeaders'

export const settingsCopy = {
  zh: {
    title: '设置',
    secZabbix: 'Zabbix 连接',
    secFeishu: '飞书应用',
    secDataAccess: '数据访问范围与脱敏',
    secVersion: '版本与更新',
    secContent: '内容包',
    secRbac: '权限',
    cardRbacTitle: '角色权限',
    rbacDesc: '只能收紧：关掉的动作，对应角色在界面和接口上都会被拒绝。管理员的权限不受影响。',
    rbacAnalyst: '分析员',
    rbacViewer: '查看者',
    permProblemAck: '确认 / 关闭 Zabbix 问题',
    permTriggerCreate: '在 Zabbix 创建触发器',
    permMaintenanceApply: '创建维护窗口',
    permScriptExecute: '远程 ping / traceroute',
    permAiUse: '使用 AI 分析（调查、解释、收敛）',
    fieldSod: '三员分立',
    sodDesc: '开启后审计日志只有审计员能看，管理员看不到（等保 2.0）。开关本身的改动会记入审计。',
    sodEnvLocked: '已由部署环境变量 {env} 固定开启，这里不能关闭 —— 要改，请在部署配置里修改该变量并重启网关。',
    sodNeedsEnterprise: '企业版',
    fwdLocked: '转发到外部 SIEM（Syslog / Webhook）属于企业版；当前许可下只写本地审计日志，下面的地址不会生效。',
    fwdLockedAction: '查看如何解锁',
    cardDataTitle: '数据访问',
    fieldWhitelist: '主机组白名单',
    whitelistDesc: '逗号分隔，支持 * 通配；留空 = 不限制（仅建议测试环境）',
    fieldMasking: '字段脱敏模式',
    /* 档位名括号里留英文 —— 要和后端设置里的值对得上，排障截图也是同一个词。 */
    maskCloud: '云端（cloud）',
    maskPrivate: '私有（private）',
    maskAirgapped: '离线（airgapped）',
    maskingBlocked: '当前 license 不允许「{mode}」，可用：{available}',

    cardZabbixTitle: 'Zabbix 连接',
    zabbixEnvNote:
      '先测试，连通后才能保存。保存后立即生效，不用重启；token 和密码加密存在网关的数据卷里，不会再显示出来。',
    fieldZabbixUrl: 'Zabbix 地址',
    zabbixUrlDesc: 'Zabbix 前端地址，或 api_jsonrpc.php 的完整地址',
    connOk: '已连接',
    connOkVersion: '已连接 · Zabbix {version}',
    connFail: '连不上',
    connTesting: '测试中',
    connUnverified: '未验证',
    connUnsupported: '无法测试',
    connUnsupportedBody: '这个版本的网关还没有连接测试接口。请看网关日志或 /readyz 确认 Zabbix 是否可达。',
    currentConfig: '当前生效的配置',
    testing: '测试中',
    testConnection: '测试连接',
    fieldAuth: '认证方式',
    authToken: 'API token',
    authPassword: '用户名 / 密码',
    fieldToken: 'API token',
    tokenDesc: 'Zabbix 6.0+ 在「用户设置 → API tokens」里生成；推荐用只读账号的 token',
    fieldUser: '用户名',
    fieldPassword: '密码',
    errConnect: '连接失败',
    zabbixNotSet: '还没配置',
    saveConnection: '保存',
    savingConnection: '保存中',
    connectionSaved: 'Zabbix 连接已保存',
    secretKept: '已保存，留空表示不改',

    auditCardTitle: '审计 + 多通道转发',
    auditEnable: '启用审计',
    auditIndex: '审计存储名',
    auditIndexDesc: '默认 .rst_copilot_audit',
    syslogDesc: '可选；RFC 5424，udp:// tcp:// tls://',
    webhookDesc: '可选；POST JSON',
    keepCurrent: '留空保留现值',
    tlsVerify: 'TLS 校验',
    tlsVerifyDesc: '作用于 webhook 和 tls:// syslog 转发',
    tlsDefault: '默认（校验）',
    tlsOn: '校验',
    tlsOff: '不校验',

    updateStaged: '镜像已下载并暂存',
    updateCardTitle: '在线更新',
    updateReady: '镜像已就绪（暂存版本 {version}）。请运维在宿主机执行 ./rst-update.sh 完成安装。',
    updateCurrentVersion: '当前版本',
    updateFound: '发现新版本 {version}',
    updateStagedPending: '已暂存 {version} · 待安装',
    updateLatest: '已是最新',
    updateUnchecked: '还没连上更新源（每天自动检查一次；离线环境用离线包升级）',
    updateUncheckedShort: '未检查',
    updateDownloadTitle: '下载并暂存',
    updateDownloading: '下载并暂存中',
    updateDownload: '下载并暂存',
    updateStagedShort: '已暂存',
    updateCheckNow: '立即检查',
    updateChecking: '检查中…',

    contentCardTitle: '内容包',
    contentActive: '生效版本',
    contentNone: '内置默认',
    contentAppliedBy: '{by} · {when}',
    contentAssets: '{n} 项提示词 / 模板',
    contentImportTitle: '导入内容包',
    contentImportDesc: '粘贴签名内容包令牌（离线渠道获得）。验签失败或版本比当前旧会被拒绝。',
    contentTokenPlaceholder: '粘贴内容包令牌…',
    contentImport: '验签并导入',
    contentImporting: '导入中',
    contentImported: '内容包 {version} 已生效',
    contentRollbackTitle: '回滚',
    contentRollback: '回滚到此版本',
    contentRolledBack: '已回滚到 {version}',
    contentConfirmRollback: '确定回滚到内容包 {version}？',
    contentCurrent: '当前',

    unsavedChanges: '有未保存的更改',
    discard: '撤销',
    saveAndApply: '保存并应用',
    auditSyslogUrl: 'Syslog 地址',
    auditWebhookUrl: 'Webhook 地址',
    auditWebhookHeaders: 'Webhook 请求头',
  },
  en: {
    title: 'Settings',
    secZabbix: 'Zabbix connection',
    secFeishu: 'Feishu app',
    secDataAccess: 'Data scope and masking',
    secVersion: 'Version and updates',
    secContent: 'Content pack',
    secRbac: 'Permissions',
    cardRbacTitle: 'Role permissions',
    rbacDesc: 'Tighten only: a switched-off action is refused for that role in the UI and the API. Administrators are not affected.',
    rbacAnalyst: 'Analyst',
    rbacViewer: 'Viewer',
    permProblemAck: 'Acknowledge / close Zabbix problems',
    permTriggerCreate: 'Create triggers in Zabbix',
    permMaintenanceApply: 'Create maintenance windows',
    permScriptExecute: 'Remote ping / traceroute',
    permAiUse: 'Use AI analysis (investigate, explain, triage)',
    fieldSod: 'Separation of duties',
    sodDesc: 'When on, only auditors can read the audit log; administrators cannot. Changing this switch is itself audited.',
    sodEnvLocked: 'Pinned on by the deployment environment variable {env}; it cannot be turned off here. Change that variable in the deployment config and restart the gateway.',
    sodNeedsEnterprise: 'Enterprise',
    fwdLocked: 'Forwarding to an external SIEM (syslog / webhook) is an Enterprise feature. With the current license only the local audit log is written; the addresses below have no effect.',
    fwdLockedAction: 'How to unlock',
    cardDataTitle: 'Data access',
    fieldWhitelist: 'Host group allowlist',
    whitelistDesc: 'Comma-separated, * wildcards allowed; empty = no limit (test setups only)',
    fieldMasking: 'Field masking',
    maskCloud: 'Cloud',
    maskPrivate: 'Private',
    maskAirgapped: 'Air-gapped',
    maskingBlocked: 'This license does not allow "{mode}". Available: {available}',

    cardZabbixTitle: 'Zabbix connection',
    zabbixEnvNote:
      'Test first; you can save once the connection works. Saving takes effect immediately, no restart. The token and password are stored encrypted on the gateway volume and never shown again.',
    fieldZabbixUrl: 'Zabbix URL',
    zabbixUrlDesc: 'The Zabbix frontend URL or the full api_jsonrpc.php URL',
    connOk: 'Connected',
    connOkVersion: 'Connected · Zabbix {version}',
    connFail: 'Unreachable',
    connTesting: 'Testing',
    connUnverified: 'Not verified',
    connUnsupported: 'Cannot test',
    connUnsupportedBody: 'This gateway has no connection test endpoint yet. Check the gateway log or /readyz to see whether Zabbix is reachable.',
    currentConfig: 'Active configuration',
    testing: 'Testing',
    testConnection: 'Test connection',
    fieldAuth: 'Authentication',
    authToken: 'API token',
    authPassword: 'Username / password',
    fieldToken: 'API token',
    tokenDesc: 'Zabbix 6.0+: User settings → API tokens. A read-only account is recommended.',
    fieldUser: 'Username',
    fieldPassword: 'Password',
    errConnect: 'Connection failed',
    zabbixNotSet: 'Not set up',
    saveConnection: 'Save',
    savingConnection: 'Saving',
    connectionSaved: 'Zabbix connection saved',
    secretKept: 'Saved; leave empty to keep it',

    auditCardTitle: 'Audit and forwarding',
    auditEnable: 'Enable auditing',
    auditIndex: 'Audit store name',
    auditIndexDesc: 'Defaults to .rst_copilot_audit',
    syslogDesc: 'Optional; RFC 5424, udp:// tcp:// tls://',
    webhookDesc: 'Optional; POSTs JSON',
    keepCurrent: 'Leave empty to keep the current value',
    tlsVerify: 'TLS verification',
    tlsVerifyDesc: 'Applies to webhook and tls:// syslog forwarding',
    tlsDefault: 'Default (verify)',
    tlsOn: 'Verify',
    tlsOff: "Don't verify",

    updateStaged: 'Image downloaded and staged',
    updateCardTitle: 'Online update',
    updateReady:
      'The image is ready (staged version {version}). Ops runs ./rst-update.sh on the host to install it.',
    updateCurrentVersion: 'Current version',
    updateFound: 'Version {version} available',
    updateStagedPending: '{version} staged · not installed',
    updateLatest: 'Up to date',
    updateUnchecked: 'Not connected to the update source yet (checked daily; offline hosts upgrade with the bundle)',
    updateUncheckedShort: 'Not checked',
    updateDownloadTitle: 'Download and stage',
    updateDownloading: 'Downloading',
    updateDownload: 'Download and stage',
    updateStagedShort: 'Staged',
    updateCheckNow: 'Check now',
    updateChecking: 'Checking…',

    contentCardTitle: 'Content pack',
    contentActive: 'Active version',
    contentNone: 'Built-in defaults',
    contentAppliedBy: '{by} · {when}',
    contentAssets: '{n} prompts / templates',
    contentImportTitle: 'Import a content pack',
    contentImportDesc: 'Paste a signed content pack token (from the offline channel). A bad signature or an older version is rejected.',
    contentTokenPlaceholder: 'Paste the content pack token…',
    contentImport: 'Verify and import',
    contentImporting: 'Importing',
    contentImported: 'Content pack {version} is active',
    contentRollbackTitle: 'Roll back',
    contentRollback: 'Roll back to this version',
    contentRolledBack: 'Rolled back to {version}',
    contentConfirmRollback: 'Roll back to content pack {version}?',
    contentCurrent: 'Current',

    unsavedChanges: 'Unsaved changes',
    discard: 'Discard',
    saveAndApply: 'Save and apply',
    auditSyslogUrl: 'Syslog URL',
    auditWebhookUrl: 'Webhook URL',
    auditWebhookHeaders: 'Webhook headers',
  },
} satisfies Bundle<SettingsKey>
