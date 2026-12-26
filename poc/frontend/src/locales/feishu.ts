// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * 飞书相关的文案：登录页的扫码面板、回调错误、我的账户里的绑定卡、设置页的应用配置。
 * 散在四个页面里，但说的是同一件事，放一张表里免得同一个词四种译法。
 */
import type { Bundle } from '@/lib/i18n'

export type FeishuKey =
  // 登录页
  | 'or' | 'scanButton' | 'scanTitle' | 'scanHint' | 'scanLoading' | 'scanFallback'
  | 'scanOpenAuthorize' | 'backToPassword' | 'startFailed'
  // 回调错误（?feishu_error=）
  | 'err_state_invalid' | 'err_denied' | 'err_not_enabled' | 'err_exchange_failed'
  | 'err_tenant_mismatch' | 'err_not_bound' | 'err_provision_failed'
  | 'err_disabled' | 'err_already_bound' | 'err_bind_failed'
  // 我的账户
  | 'accountTitle' | 'accountDesc' | 'accountBound' | 'accountBoundAt' | 'accountUnbound'
  | 'accountBind' | 'accountRebind' | 'accountUnbind' | 'accountUnbindConfirm'
  | 'accountUnbindBody' | 'accountBoundToast' | 'accountUnboundToast' | 'accountNotConfigured'
  // 用户管理
  | 'usersColumn' | 'usersUnbind' | 'usersNotBound'
  // 设置页
  | 'settingsTitle' | 'statusNotConfigured' | 'appId' | 'appSecret' | 'appSecretKeep' | 'domain'
  | 'domainFeishu' | 'domainLark' | 'loginEnabled' | 'loginEnabledHint' | 'loginLocked' | 'autoProvision'
  | 'autoProvisionHint' | 'defaultRole' | 'tenantKey' | 'tenantKeyHint' | 'publicUrl'
  | 'publicUrlHint' | 'callbackUrl' | 'callbackHint' | 'copy' | 'copied' | 'test' | 'testing'
  | 'testOk' | 'testFailed' | 'testFailedShort' | 'save' | 'saved' | 'sourceEnv' | 'boundUsers' | 'consoleSteps'
  | 'step1' | 'step2' | 'step3' | 'singleUserWarn'
  // 通知渠道
  | 'dmChannel' | 'dmRecipients' | 'dmRecipientsHint'
  | 'appSecretClear' | 'appSecretUndoClear' | 'appSecretWillClear'

export const feishuCopy: Bundle<FeishuKey> = {
  zh: {
    or: '或',
    scanButton: '飞书扫码登录',
    scanTitle: '飞书扫码登录',
    scanHint: '打开飞书 App，扫描二维码并确认登录',
    scanLoading: '正在加载二维码…',
    scanFallback: '二维码加载不出来（内网可能访问不了飞书 CDN），可以跳转到飞书授权页登录。',
    scanOpenAuthorize: '在飞书授权页登录',
    backToPassword: '用账号密码登录',
    startFailed: '无法发起飞书登录：{reason}',
    err_state_invalid: '飞书登录已过期或不是从本页发起的，请重新扫码。',
    err_denied: '你在飞书里取消了授权。',
    err_not_enabled: '管理员没有启用飞书扫码登录。',
    err_exchange_failed: '向飞书换取身份失败，请稍后重试；多次失败请联系管理员检查飞书应用配置。',
    err_tenant_mismatch: '这个飞书账号不属于本系统允许的企业。',
    err_not_bound: '这个飞书账号还没有绑定本系统的账号。请先用账号密码登录，在「账号 → 个人资料」里绑定飞书。',
    err_provision_failed: '自动创建账号失败，请联系管理员。',
    err_disabled: '对应的账号已被停用，请联系管理员。',
    err_already_bound: '这个飞书账号已经绑定了另一个账号。',
    err_bind_failed: '绑定飞书失败，请重试。',
    accountTitle: '飞书',
    accountDesc: '绑定后可以飞书扫码登录，告警也能私信到你的飞书。',
    accountBound: '已绑定',
    accountBoundAt: '绑定于 {time}',
    accountUnbound: '未绑定',
    accountBind: '绑定飞书',
    accountRebind: '换绑',
    accountUnbind: '解绑',
    accountUnbindConfirm: '解绑飞书？',
    accountUnbindBody: '解绑后不能再用这个飞书账号扫码登录本账号，发给你的飞书私信告警也会停止。',
    accountBoundToast: '已绑定飞书',
    accountUnboundToast: '已解绑飞书',
    accountNotConfigured: '管理员还没有配置飞书应用。',
    usersColumn: '飞书',
    usersUnbind: '解绑飞书',
    usersNotBound: '未绑定',
    settingsTitle: '飞书应用',
    statusNotConfigured: '未配置',
    appId: 'App ID',
    appSecret: 'App Secret',
    appSecretKeep: '已保存，留空则不修改',
    domain: '版本',
    domainFeishu: '飞书（中国）',
    domainLark: 'Lark（国际）',
    loginEnabled: '飞书扫码登录',
    loginEnabledHint: '登录页显示「飞书扫码登录」。',
    loginLocked: '飞书扫码登录是企业版功能，这个开关目前不生效。绑定账号和私信推送照常可用。',
    autoProvision: '首次扫码自动建号',
    autoProvisionHint: '没绑定过的飞书用户第一次扫码时自动创建账号；关掉则只有已绑定的人能扫码登录。',
    defaultRole: '自动建号的角色',
    tenantKey: '限定企业（tenant_key）',
    tenantKeyHint: '只允许这个企业的飞书用户扫码；留空则以自建应用的可用范围为准。',
    publicUrl: '对外访问地址',
    publicUrlHint: '用户浏览器访问本系统的地址，例如 https://copilot.example.com；留空按当前请求推断。',
    callbackUrl: '重定向 URL',
    callbackHint: '复制到飞书开放平台 → 你的应用 → 安全设置 → 重定向 URL。',
    copy: '复制',
    copied: '已复制',
    test: '测试连接',
    testing: '测试中…',
    testOk: '连接正常（已获取 tenant_access_token）',
    testFailed: '连接失败：{reason}',
    testFailedShort: '连接失败',
    save: '保存',
    saved: '已保存',
    sourceEnv: '当前使用环境变量 RST_FEISHU_APP_ID / RST_FEISHU_APP_SECRET；在这里保存后以此处为准。',
    boundUsers: '已有 {n} 个账号绑定飞书',
    consoleSteps: '飞书开放平台需要做的配置',
    step1: '创建企业自建应用，把 App ID / App Secret 填到上面。',
    step2: '安全设置 → 重定向 URL：加入上面的地址。',
    step3: '权限管理：开通「获取用户基本信息」（登录）、「以应用的身份发消息」并启用机器人能力（私信）、「创建及编辑新版文档」（报告文档），然后发布版本。',
    singleUserWarn: '当前是单账号部署（未启用账号登录），扫码登录和私信要在多账号模式下才可用。',
    dmChannel: '飞书私信',
    dmRecipients: '收件账号',
    dmRecipientsHint: '本系统的账号名，逗号分隔；发送时按各自绑定的飞书私信，未绑定的会跳过。',
    appSecretClear: '清除',
    appSecretUndoClear: '撤销清除',
    appSecretWillClear: '保存后清除已存的 App Secret',
  },
  en: {
    or: 'or',
    scanButton: 'Sign in with Feishu',
    scanTitle: 'Scan with Feishu',
    scanHint: 'Open the Feishu app, scan the code and confirm.',
    scanLoading: 'Loading the QR code…',
    scanFallback: 'The QR code did not load (the Feishu CDN may be blocked on this network). Sign in on the Feishu authorization page instead.',
    scanOpenAuthorize: 'Continue on Feishu',
    backToPassword: 'Sign in with a password',
    startFailed: 'Could not start Feishu sign-in: {reason}',
    err_state_invalid: 'The Feishu sign-in expired or was not started from this page. Scan again.',
    err_denied: 'You cancelled the authorization in Feishu.',
    err_not_enabled: 'Feishu sign-in is not enabled by your administrator.',
    err_exchange_failed: 'Feishu did not confirm your identity. Try again; if it keeps failing, ask an administrator to check the Feishu app settings.',
    err_tenant_mismatch: 'This Feishu account is not in an organization allowed here.',
    err_not_bound: 'This Feishu account is not linked to an account here yet. Sign in with your password and link Feishu under Account → Profile.',
    err_provision_failed: 'Creating your account failed. Contact an administrator.',
    err_disabled: 'The linked account is suspended. Contact an administrator.',
    err_already_bound: 'This Feishu account is already linked to another account.',
    err_bind_failed: 'Linking Feishu failed. Try again.',
    accountTitle: 'Feishu',
    accountDesc: 'Once linked you can sign in by scanning with Feishu, and alerts can reach you as Feishu DMs.',
    accountBound: 'Linked',
    accountBoundAt: 'Linked {time}',
    accountUnbound: 'Not linked',
    accountBind: 'Link Feishu',
    accountRebind: 'Relink',
    accountUnbind: 'Unlink',
    accountUnbindConfirm: 'Unlink Feishu?',
    accountUnbindBody: 'You will no longer be able to sign in to this account with this Feishu account, and Feishu DM alerts to you will stop.',
    accountBoundToast: 'Feishu linked',
    accountUnboundToast: 'Feishu unlinked',
    accountNotConfigured: 'Your administrator has not configured a Feishu app yet.',
    usersColumn: 'Feishu',
    usersUnbind: 'Unlink Feishu',
    usersNotBound: 'Not linked',
    settingsTitle: 'Feishu app',
    statusNotConfigured: 'Not configured',
    appId: 'App ID',
    appSecret: 'App Secret',
    appSecretKeep: 'Saved; leave blank to keep it',
    domain: 'Edition',
    domainFeishu: 'Feishu (China)',
    domainLark: 'Lark (international)',
    loginEnabled: 'Feishu QR sign-in',
    loginEnabledHint: 'Show "Sign in with Feishu" on the sign-in page.',
    loginLocked: 'Feishu QR sign-in is an Enterprise feature, so this switch has no effect now. Binding accounts and direct messages still work.',
    autoProvision: 'Create accounts on first scan',
    autoProvisionHint: 'A Feishu user who has never linked gets an account on first scan. Off: only linked people can sign in with Feishu.',
    defaultRole: 'Role for new accounts',
    tenantKey: 'Restrict to organization (tenant_key)',
    tenantKeyHint: 'Only Feishu users of this organization may sign in. Blank: the custom app’s availability scope decides.',
    publicUrl: 'Public URL',
    publicUrlHint: 'The address users’ browsers use, e.g. https://copilot.example.com. Blank: inferred from the request.',
    callbackUrl: 'Redirect URL',
    callbackHint: 'Copy into Feishu Open Platform → your app → Security settings → Redirect URLs.',
    copy: 'Copy',
    copied: 'Copied',
    test: 'Test connection',
    testing: 'Testing…',
    testOk: 'Connected (tenant_access_token obtained)',
    testFailed: 'Connection failed: {reason}',
    testFailedShort: 'Connection failed',
    save: 'Save',
    saved: 'Saved',
    sourceEnv: 'Currently using the RST_FEISHU_APP_ID / RST_FEISHU_APP_SECRET environment variables; once saved here, these settings take over.',
    boundUsers: '{n} account(s) linked to Feishu',
    consoleSteps: 'What to configure on the Feishu Open Platform',
    step1: 'Create a custom (in-house) app and enter its App ID / App Secret above.',
    step2: 'Security settings → Redirect URLs: add the address above.',
    step3: 'Permissions: grant "Read basic user info" (sign-in), "Send messages as the app" and enable the bot capability (DMs), "Create and edit docs" (report docs), then publish a version.',
    singleUserWarn: 'This is a single-account deployment (account sign-in is off); QR sign-in and DMs need multi-account mode.',
    dmChannel: 'Feishu DM',
    dmRecipients: 'Recipient accounts',
    dmRecipientsHint: 'Account names here, comma-separated. Each is DMed through their linked Feishu; unlinked accounts are skipped.',
    appSecretClear: 'Clear',
    appSecretUndoClear: 'Undo clear',
    appSecretWillClear: 'The saved App Secret will be cleared on save',
  },
}

/** ?feishu_error=<code> → 文案键。 */
export const FEISHU_ERROR_KEY = {
  state_invalid: 'err_state_invalid', denied: 'err_denied', not_enabled: 'err_not_enabled',
  exchange_failed: 'err_exchange_failed', tenant_mismatch: 'err_tenant_mismatch',
  not_bound: 'err_not_bound', provision_failed: 'err_provision_failed',
  disabled: 'err_disabled', already_bound: 'err_already_bound', bind_failed: 'err_bind_failed',
} as const satisfies Record<string, FeishuKey>
