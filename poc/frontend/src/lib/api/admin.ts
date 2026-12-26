// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * 管理与账号这一块的接口：用户、密码、模型路由、向量模型、审计、通知、在线更新、
 * 内容包、Zabbix 连接测试。共用 lib/api.ts 的 request()（admin token 重试、401 跳
 * 登录、许可 403 广播都在那里）。形状照 poc/backend 的路由。
 */
import { request } from '@/lib/api'

// ── 用户（auth_routes.py）────────────────────────────────────────────────
export type UserRole = 'admin' | 'analyst' | 'viewer' | 'auditor'

export interface UserAccount {
  username: string
  role: UserRole
  disabled: boolean
  /** 绑定的飞书身份；未绑定为 null。 */
  feishu?: { name: string; avatar_url: string; bound_at: string } | null
}

/** 四个用户接口返回的都是这同一份全量快照 —— 改完不用再拉一次。 */
export interface UsersPayload {
  users: UserAccount[]
  roles: UserRole[]
  /** 用户表没启用时为 false：这时只有 .env 里那个 admin。 */
  multi_user: boolean
}

// ── 一键在线更新（upgrade.py ↔ 宿主机 rst-zabbix-updater）──────────────────
export interface UpdateStatus {
  enabled: boolean
  current: string
  latest: string
  update_available: boolean
  published_at?: string | null
  min_upgrade_from: string
  direct_upgrade: boolean
  checked_at?: string | null
  error: string
  error_code: string
  notes: ReleaseNotes
}

/** 更新说明（update_notes.py 的 view）：before = 各版本的「升级前请注意」，versions = 其余内容，新的在前。 */
export interface ReleaseNotes {
  before: Array<{ version: string; notes: string }>
  versions: Array<{ version: string; published_at: string; notes: string }>
}
/** 回滚到 2.2.3 及更早时，开着的页面会收到旧格式（字符串或没有这一项）。 */
export const asNotes = (n: unknown): ReleaseNotes =>
  n && typeof n === 'object' ? (n as ReleaseNotes) : { before: [], versions: [] }
export interface UpdateRecord {
  id: string
  source: 'online' | 'offline' | 'installer' | 'cli'
  from: string
  to: string
  state: 'succeeded' | 'failed' | 'rolled_back' | 'rollback_failed' | 'interrupted'
  by: string
  started_at: string
  finished_at: string
  error: string
  /** 这次更新之后运行的版本；空 = 不确定。 */
  running: string
  notes: ReleaseNotes
}
export interface UpdateHistory {
  current: string
  updates: UpdateRecord[]
  /** 没有更新记录时：最近三个版本的说明。 */
  versions: ReleaseNotes
}
export interface UpdateNotice { id: string; from: string; to: string; notes: ReleaseNotes }

export type UpgradeStepKey = 'verify' | 'download' | 'load' | 'backup' | 'switch' | 'health' | 'rollback'
export interface UpgradeStep {
  key: UpgradeStepKey
  state: 'pending' | 'running' | 'done' | 'failed' | 'skipped'
  detail?: string
  started_at?: string
  finished_at?: string
}
export interface UpgradeJob {
  id: string
  source: 'online' | 'offline'
  from: string
  to: string
  requested_by: string
  state: 'running' | 'succeeded' | 'failed' | 'rolled_back' | 'rollback_failed' | 'interrupted'
  steps: UpgradeStep[]
  error?: string
  backup?: string
  downloaded?: number
  started_at: string
  finished_at?: string | null
}
export interface UpgradeSnapshot {
  /** 网关里挂载了升级助手的共享目录。 */
  configured: boolean
  updater: { available: boolean; version: string; heartbeat_at: string } | null
  job: UpgradeJob | null
  pending: boolean
  upload: { version: string; arch: string; size: number; uploaded_at: string; uploaded_by: string; notes: ReleaseNotes } | null
  current: string
  online: { version: string; direct: boolean } | null
}

// ── 飞书自建应用（feishu_app.py）────────────────────────────────────────
export interface FeishuSettings {
  configured: boolean
  source: 'settings' | 'env' | 'none'
  app_id: string
  app_secret_set: boolean
  domain: 'feishu' | 'lark'
  login_enabled: boolean
  /** 扫码登录随单点登录（企业版）；false 时开关存得下但不生效。 */
  login_entitled?: boolean
  auto_provision: boolean
  default_role: UserRole
  tenant_key: string
  public_url: string
  /** 填到飞书开放平台「重定向 URL」里的地址。 */
  callback_url: string
  multi_user: boolean
  bound_users: number
}

export interface FeishuSettingsInput {
  app_id: string
  /** null = 沿用已存的，'' = 清空 */
  app_secret: string | null
  domain: 'feishu' | 'lark'
  login_enabled: boolean
  auto_provision: boolean
  default_role: UserRole
  tenant_key: string
  public_url: string
}

// ── 模型路由（llm_router.status()）────────────────────────────────────────
export interface LlmProviderStatus {
  id: string
  model: string
  base_url: string
  enabled: boolean
  tags: string[]
  api_key_last4?: string
  timeout_s?: number
  /** auto | off | low | high */
  reasoning?: string
  /** 网关机上的 CA 证书（PEM）路径；空 = 系统根证书。 */
  ca_bundle?: string
  /** false = 不校验 TLS 证书（仅内网排障）。 */
  tls_verify?: boolean
  consec_failures?: number
  total_calls?: number
  total_failures?: number
  /** epoch 秒，不是 ISO 串；用 toMs() 归一。 */
  last_ok_at?: number | string | null
  last_fail_at?: number | string | null
  last_error?: string | null
}

// ── 审计（main.py /api/audit/events）──────────────────────────────────────
export interface AuditEvent {
  '@timestamp'?: string
  action?: string
  user?: { username?: string; roles?: string[] } | null
  index?: string | null
  license_status?: string | null
  prompt_version?: string | null
  duration_ms?: number | null
  outcome?: string
  error?: string | null
  source_ip?: string | null
  extra?: Record<string, unknown> | null
}

export interface AuditSummary {
  over_time: { ts: string; count: number; failed: number }[]
  by_action: { key: string; count: number }[]
  by_outcome: { key: string; count: number }[]
  by_user: { key: string; count: number }[]
  duration_p50_ms: number | null
  duration_p95_ms: number | null
}

export interface AuditResponse {
  total: number
  audit_index: string
  audit_enabled?: boolean
  /** 审计关着时后端不带它。 */
  summary?: AuditSummary
  events: AuditEvent[]
}

export interface AuditQuery {
  from_ts?: string
  to_ts?: string
  action?: string
  user?: string
  target_index?: string
  outcome?: string
  size?: number
  offset?: number
}

// ── 通知（notify_routes.py）──────────────────────────────────────────────
export type NotifyChannel = 'feishu' | 'feishu_dm' | 'dingtalk' | 'wecom' | 'teams' | 'slack' | 'email'

export interface NotifyTarget {
  id: string
  channel: NotifyChannel
  name: string
  /** channel≠email 才有：webhook 的主机名，仅供辨认。 */
  webhook_host?: string
  webhook_set?: boolean
  recipients?: string[]
  periods: string[]
  alert_severity_threshold: string
  enabled: boolean
  secret_set: boolean
  /** 密文在、这台网关解不开（重装 / 换了 state 卷）：要重填。 */
  secret_stale?: boolean
  created_at?: string
  updated_at?: string
}

export interface NotifyTargetInput {
  id?: string
  channel: NotifyChannel
  name: string
  webhook_url?: string
  recipients?: string[]
  secret?: string
  clear_secret?: boolean
  periods: string[]
  alert_severity_threshold: string
  enabled: boolean
}

export interface NotifySmtp {
  host?: string
  port?: number
  security?: 'none' | 'starttls' | 'ssl'
  username?: string
  from_addr?: string
  from_name?: string
  password_set?: boolean
  password_stale?: boolean
}

export interface NotifySmtpInput {
  host: string
  port: number
  security: 'none' | 'starttls' | 'ssl'
  username?: string
  password?: string
  clear_password?: boolean
  from_addr: string
  from_name?: string
}

export type EgressKind = 'feishu' | 'wecom' | 'dingtalk' | 'teams' | 'slack'

export interface NotifyConfig {
  schedule: { periods: string[]; hour: number; tz: string }
  alert_severity_threshold: string
  targets: NotifyTarget[]
  smtp?: NotifySmtp
  /** 私有化 IM：每个渠道在官方域名之外额外允许的主机名 / IP / 网段。 */
  egress?: Partial<Record<EgressKind, string[]>>
}

export interface NotifyDelivery {
  id: string
  /** 生产者，不是渠道。 */
  kind: 'report' | 'alert'
  channel?: NotifyChannel
  ref: string
  target_id: string
  target_name?: string
  status: 'queued' | 'sending' | 'sent' | 'failed' | 'dead'
  attempts: number
  last_error?: string
  updated_at?: string
  sent_at?: string
}

// ── 在线更新 / 内容包（update_routes.py）─────────────────────────────────
export interface ReleaseStatus {
  running_version: string
  updater_version: number
  staged_version: string | null
  artifacts: Array<{ kind?: string; sha256?: string; size?: number }>
  staged_at: string | null
  min_updater_version?: number
  available: { version: string; manifest_url?: string; artifacts?: unknown[] } | null
  /** false = 还没问过更新源，「已是最新」无从谈起。 */
  checked?: boolean
  checked_at?: string | number | null
}

export interface ContentStatus {
  active_version: string | null
  applied_at?: string | null
  applied_by?: string | null
  source?: string | null
  asset_count: number
  available_versions: string[]
  signed?: boolean
}

// ── Zabbix 连接测试（be-compat-signals 的 POST /api/settings/zabbix/test）──
export interface ZabbixTestRequest {
  url?: string
  token?: string
  user?: string
  password?: string
}

export interface ZabbixTestResult {
  ok: boolean
  version?: string
  error?: string
}

/** GET /api/settings/zabbix：当前生效的连接。密钥只回「有没有」，从不回值。 */
export interface ZabbixConnection {
  url: string
  user: string
  token_set: boolean
  password_set: boolean
}

/** 保存用：密钥字段不传 = 沿用已保存的（只对同一地址有效），传 '' = 清掉。 */
export interface ZabbixSaveRequest extends ZabbixTestRequest {
  url: string
}

function qs(params: object | undefined): string {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(params ?? {})) {
    if (v !== undefined && v !== null && v !== '') q.set(k, String(v))
  }
  const s = q.toString()
  return s ? `?${s}` : ''
}

const json = (method: string, body?: unknown) => ({
  method,
  ...(body === undefined ? {} : { body: JSON.stringify(body) }),
})

export const adminApi = {
  // 用户
  // 用户 / 审计都是 require_admin：带 admin 标记，ops-token 部署才会弹框要 token 而不是直接 403。
  /** `promptToken=false`：顺带读一下（许可页的用户数），不值得为它弹 token 框。 */
  usersList: (promptToken = true) => request<UsersPayload>('/api/users', { admin: promptToken }),
  userCreate: (body: { username: string; password: string; role: UserRole }) =>
    request<UsersPayload>('/api/users', { ...json('POST', body), admin: true }),
  /** 只发要改的字段：后端按「给了才改」处理。 */
  userUpdate: (username: string, body: { password?: string; role?: UserRole; disabled?: boolean }) =>
    request<UsersPayload>(`/api/users/${encodeURIComponent(username)}`, { ...json('PATCH', body), admin: true }),
  userDelete: (username: string) =>
    request<UsersPayload>(`/api/users/${encodeURIComponent(username)}`, { ...json('DELETE'), admin: true }),
  userUnbindFeishu: (username: string) =>
    request<UsersPayload>(`/api/users/${encodeURIComponent(username)}/feishu`, { ...json('DELETE'), admin: true }),

  // 一键在线更新
  updateStatus: () => request<UpdateStatus>('/api/admin/update', { admin: true }),
  updateCheck: () => request<UpdateStatus>('/api/admin/update/check', { ...json('POST'), admin: true }),
  upgradeSnapshot: () => request<UpgradeSnapshot>('/api/admin/upgrade', { admin: true }),
  updateHistory: () => request<UpdateHistory>('/api/admin/upgrade/history', { admin: true }),
  updateNotice: () => request<{ notice: UpdateNotice | null }>('/api/admin/upgrade/notice', { admin: true }),
  updateNoticeAck: (id: string) => request<{ notice: null }>('/api/admin/upgrade/notice', { ...json('POST', { id }), admin: true }),
  upgradeStart: (body: { source: 'online' | 'offline'; version: string }) =>
    request<UpgradeSnapshot>('/api/admin/upgrade', { ...json('POST', body), admin: true }),
  upgradeDeletePackage: () =>
    request<UpgradeSnapshot>('/api/admin/upgrade/package', { ...json('DELETE'), admin: true }),

  // 飞书自建应用（feishu_app.py）
  feishuSettings: () => request<FeishuSettings>('/api/settings/feishu', { admin: true }),
  feishuSave: (body: FeishuSettingsInput) =>
    request<FeishuSettings>('/api/settings/feishu', { ...json('POST', body), admin: true }),
  feishuTest: (body: { app_id?: string; app_secret?: string | null }) =>
    request<{ ok: boolean; error?: string }>('/api/settings/feishu/test', { ...json('POST', body), admin: true }),

  /* 改自己的密码：后端验当前密码、新密码至少 8 位，改完踢掉这个账号的其他会话。 */
  changePassword: (body: { current_password: string; new_password: string }) =>
    request<{ ok: boolean }>('/api/auth/password', json('POST', body)),

  // 模型路由 / 向量模型
  llmProviders: () =>
    request<{ strategy?: string; providers: LlmProviderStatus[] }>('/api/llm/providers'),
  llmReload: () =>
    request<{ providers: LlmProviderStatus[] }>('/api/llm/reload', { method: 'POST', admin: true }),
  llmProvidersSave: (req: {
    providers: Array<{
      id: string
      base_url: string
      api_key: string // 空 = 保留原来的
      model: string
      enabled: boolean
      tags: string[]
      timeout_s: number
      reasoning?: string
      ca_bundle?: string
      tls_verify?: boolean
    }>
  }) =>
    request<{ providers: LlmProviderStatus[] }>('/api/llm/providers/save', {
      ...json('POST', req),
      admin: true,
    }),
  /** 测试连接：GET {base_url}/models，不写盘。api_key 空 = 用同 id、同主机的已存 Key。 */
  llmProviderTest: (body: {
    id: string
    base_url: string
    api_key: string
    model: string
    ca_bundle: string
    tls_verify: boolean
    timeout_s: number
  }) =>
    request<{
      ok: boolean
      models?: string[]
      /** 填了模型时：它在不在列表里；没填为 null。 */
      model_available?: boolean | null
      error?: string
      code?: string
      params?: Record<string, unknown>
      request_id?: string
    }>('/api/llm/providers/test', { ...json('POST', body), admin: true }),

  embeddingConfig: () =>
    request<{
      model: string
      base_url: string
      api_key_set: boolean
      api_key_last4: string
      dims: number
      enabled: boolean
      status: 'enabled' | 'disabled' | 'misconfigured'
      kb_index_dims: number | null
    }>('/api/embedding/config'),
  embeddingTest: (body: { model: string; base_url: string; api_key: string; dims?: number }) =>
    request<{ ok: boolean; dims?: number; error?: string }>('/api/embedding/test', {
      ...json('POST', body),
      admin: true,
    }),
  embeddingSave: (body: { model: string; base_url: string; api_key: string; dims: number; enabled: boolean }) =>
    request<{ ok: boolean; dims: number; status: string }>('/api/embedding/save', {
      ...json('POST', body),
      admin: true,
    }),

  // 审计
  auditEvents: (params?: AuditQuery) => request<AuditResponse>(`/api/audit/events${qs(params)}`, { admin: true }),

  // 通知
  notifyConfig: () => request<NotifyConfig>('/api/notify/config'),
  notifySaveSchedule: (schedule: { periods: string[]; hour: number; tz?: string; alert_severity_threshold?: string }) =>
    request<NotifyConfig>('/api/notify/schedule', { ...json('PUT', schedule), admin: true }),
  notifyUpsertTarget: (target: NotifyTargetInput) =>
    request<NotifyConfig>('/api/notify/targets', { ...json('POST', target), admin: true }),
  notifyDeleteTarget: (id: string) =>
    request<NotifyConfig>(`/api/notify/targets/${encodeURIComponent(id)}`, { method: 'DELETE', admin: true }),
  notifyTestTarget: (id: string) =>
    request<{ ok: boolean; error?: string }>(`/api/notify/targets/${encodeURIComponent(id)}/test`, {
      method: 'POST',
      admin: true,
    }),
  notifySaveEgress: (egress: Record<EgressKind, string>) =>
    request<{ egress: Record<EgressKind, string[]> }>('/api/notify/egress', { ...json('PUT', egress), admin: true }),
  notifySaveSmtp: (smtp: NotifySmtpInput) =>
    request<NotifyConfig>('/api/notify/smtp', { ...json('PUT', smtp), admin: true }),
  notifyRetryDelivery: (id: string) =>
    request<{ ok: boolean }>(`/api/notify/deliveries/${encodeURIComponent(id)}/retry`, {
      method: 'POST',
      admin: true,
    }),
  notifyDeliveries: (params?: { kind?: string; status?: string; limit?: number }) =>
    request<{ deliveries: NotifyDelivery[] }>(`/api/notify/deliveries${qs(params)}`),

  // 在线更新 / 内容包（全部 require_admin）
  releaseStatus: () => request<ReleaseStatus>('/api/admin/release/status', { admin: true }),
  releaseCheck: () =>
    request<ReleaseStatus & { check_ok: boolean }>('/api/admin/release/check', { method: 'POST', admin: true }),
  releaseDownload: () => request<ReleaseStatus>('/api/admin/release/download', { method: 'POST', admin: true }),
  contentStatus: () => request<ContentStatus>('/api/admin/content/status', { admin: true }),
  contentImport: (token: string) =>
    request<ContentStatus>('/api/admin/content/import', { ...json('POST', { token }), admin: true }),
  contentRollback: (version: string) =>
    request<ContentStatus>(`/api/admin/content/rollback/${encodeURIComponent(version)}`, {
      method: 'POST',
      admin: true,
    }),

  /* 拨一次 Zabbix，不保存。`{}` = 测当前生效的那套配置。连不上是正常答案（ok:false），
     不是异常；网关还没有这条路由时是 404，调用方按「不支持」降级。 */
  zabbixTest: (req: ZabbixTestRequest) =>
    request<ZabbixTestResult>('/api/settings/zabbix/test', { ...json('POST', req), admin: true }),

  zabbixConnection: () => request<ZabbixConnection>('/api/settings/zabbix'),

  /* 写进网关的 settings.yml（密钥加密），立即生效，不用重启。 */
  zabbixSave: (req: ZabbixSaveRequest) =>
    request<ZabbixConnection>('/api/settings/zabbix', { ...json('POST', req), admin: true }),
}
