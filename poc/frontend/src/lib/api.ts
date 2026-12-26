// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * Typed API client for the RST AI Copilot for Zabbix gateway.
 * Paths are absolute — Vite dev server proxies /api/* to :8000;
 * in prod the gateway serves both /api and /v2 from the same origin.
 */

import { translate, uiLocale } from '@/lib/i18n'
import { apiErrorMessage } from '@/locales/errors'
import { libCopy } from '@/locales/lib'
import { TZ_HEADERS } from '@/lib/tz'

export interface GenerateRequest {
  question: string
  index: string
  conversation_id?: string | null
  time_range?: string | null
  host?: string | null
  tag?: string | null
}

export interface GenerateResponse {
  dsl: Record<string, unknown> | null
  explanation: string
  confidence: 'low' | 'medium' | 'high'
  confidence_reason?: string | null
  prompt_version: string
  conversation_id?: string | null
}

export interface ExecuteRequest {
  index: string
  dsl: Record<string, unknown>
  time_range?: string | null
  host?: string | null
  tag?: string | null
}

export interface ExecuteResponse {
  hits?: {
    total?: { value?: number; relation?: string } | number
    hits?: Array<{ _id?: string; _source?: Record<string, unknown> }>
  }
  aggregations?: Record<string, unknown>
  took?: number
  _zabbix?: {
    method?: string
    groupids?: string[]
    items?: Record<string, { key?: string; name?: string; host?: string }>
  }
  _repaired?: boolean
  _repaired_dsl?: Record<string, unknown>
  /** Set when the gateway capped the result set; more rows exist server-side. */
  truncated?: boolean
  _max_rows?: number
  /** The chosen method ignores the UI time range (e.g. problem.get = current). */
  _time_range_ignored?: boolean
  /** 实际生效的时间窗：question = 选择器「自动」时问题里的时间；added / replaced = 选择器。 */
  _time_window?: { mode?: string; time_from?: number | null; time_till?: number | null }
  /** history.get dropped these item keys due to a value-type mismatch. */
  _dropped_item_keys?: string[]
  [k: string]: unknown
}

export interface InvestigateRequest {
  index: string
  alert: Record<string, unknown>
  window_minutes?: number
}

export interface AnalysisSummary {
  id: string
  kind: 'investigation' | 'triage'
  created_at: number
  title: string
  summary: string | null
  severity: string
  subject?: { type: string; value: string } | null
}

export interface AnalysisRecord extends AnalysisSummary {
  owner?: string | null
  masking_mode?: string
  degraded?: boolean
  payload: Record<string, unknown>
}

export interface InvestigateResponse {
  summary: string
  alert_type: string
  severity: 'info' | 'low' | 'medium' | 'high' | 'critical'
  is_likely_false_positive: boolean
  false_positive_reason: string
  timeline: { time: string; event: string }[]
  /** Legacy key name: the cause → impact → recovery chain of a network problem. */
  attack_chain: { phase: string; evidence: string }[]
  affected_assets: { type: string; id: string }[]
  recommended_actions: string[]
  confidence: 'low' | 'medium' | 'high'
  context_count: number
  /** True when the model call failed or its output couldn't be parsed; `summary` says which. */
  degraded?: boolean
  degraded_reason?: 'model_unavailable' | 'unparseable' | 'timeout'
  /** True when the agentic tool-use loop produced this result (RST_AGENTIC_INVESTIGATE). */
  agentic?: boolean
  /** Number of zabbix_call rounds the agentic loop ran. */
  agentic_steps?: number
  /** Per-round agentic tool calls (method/params/hit-count/error) for transparency. */
  tool_trace?: { tool: string; args: string; hit_count: number; error?: string | null }[]
}

export interface ApiError extends Error {
  status: number
  body?: unknown
  /** Set when the license gate hard-failed the call; AppShell's banner explains it. */
  licenseBlocked?: boolean
}

export interface SettingsResponse {
  settings: Record<string, string>
  /** UI key → env var: pinned by the deployment environment, shown locked. */
  env_locked?: Record<string, string>
  /** Separation of duties / auditor role (gated with sso_oidc, Enterprise). */
  sod_entitled?: boolean
}

export type Edition = 'community' | 'trial' | 'enterprise'

/** 企业版功能 id —— 与后端 license_state.ENTERPRISE_FEATURES 一一对应。其余功能都免费，不设门。 */
export type PaidFeature =
  | 'agentic_investigation' | 'incident_report' | 'scheduled_reports'
  | 'sso_oidc' | 'audit_forwarding' | 'llm_failover' | 'offline_issuance'

export interface LicenseStatus {
  status: string
  license_id?: string | null
  license_type?: string | null
  email?: string | null
  expiry_date?: string | null
  max_users?: number | null
  features?: string[]
  loaded_at?: string | null
  last_heartbeat_ok_at?: string | null
  /** 网关还不带这两个字段时 useEntitlements 按「全放行」处理，交给后端 403 兜底。 */
  edition?: Edition
  entitled?: Partial<Record<PaidFeature, boolean>>
  /** false = 这份构建不含企业版模块，没有可激活的东西。老网关没有这个字段，按能激活算。 */
  can_activate?: boolean
}

/* 企业版功能被许可挡下（403 + feature_needs_enterprise）。广播出去，由 AppShell 弹升级框。 */
export const UPGRADE_NEEDED_EVENT = 'rst:upgrade-needed'

export interface UpgradeNeededDetail {
  code?: string
  feature?: string
}

/** Returns true when this response is a paid-feature 403 (and broadcasts it). */
export function emitUpgradeNeeded(status: number, body: unknown): boolean {
  if (status !== 403 || typeof body !== 'object' || !body) return false
  const code = String((body as { code?: unknown }).code ?? '')
  if (code !== 'feature_needs_enterprise') return false
  const params = (body as { params?: Record<string, unknown> }).params
  const feature = typeof params?.feature === 'string' ? params.feature : undefined
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent<UpgradeNeededDetail>(UPGRADE_NEEDED_EVENT, { detail: { code, feature } }))
  }
  return true
}

// ── Inspection (定期巡检) ────────────────────────────────────────────────
export type InspectionCheckType = 'metric_threshold' | 'host_availability' | 'problem_summary'
export type InspectionComparator = 'gt' | 'ge' | 'lt' | 'le' | 'eq' | 'ne'
export type InspectionSeverity = 'critical' | 'high' | 'medium' | 'low'
export type InspectionSection = 'overview' | 'trend' | 'findings' | 'problems' | 'suggestion'

export interface InspectionCheck {
  id: string
  type: InspectionCheckType
  item_key: string
  comparator: InspectionComparator
  threshold: number
  host_group: string
  enabled: boolean
  severity: InspectionSeverity
}

export interface InspectionTask {
  id: string
  name: string
  cron: string
  enabled: boolean
  host_group: string
  checks: string[]
  template: string
  channels: string[]
}

export interface InspectionTemplate {
  id: string
  title: string
  sections: InspectionSection[]
  ai_tone_prompt: string
  /** severity_max ≥ 此级别且有异常 → 报告 status=fail（卡片红）。默认 high。 */
  alert_severity: InspectionSeverity
}

export interface InspectionChannel {
  id: string
  type: 'feishu'
  /** Never echoed by the server (always ""); blank on save keeps the stored URL. */
  webhook_url: string
  /** Never echoed by the server (always ""); blank on save keeps the stored secret. */
  secret: string
  webhook_set?: boolean
  webhook_host?: string
  secret_set?: boolean
  /** Save-time flag: wipe the stored secret (switch to unsigned). */
  clear_secret?: boolean
}

export interface InspectionConfig {
  checks: InspectionCheck[]
  tasks: InspectionTask[]
  templates: InspectionTemplate[]
  channels: InspectionChannel[]
  timezone: string
}

export interface InspectionReportRow {
  id: string
  task_id: string
  task_name: string
  created_at: string
  status: string
  severity_max: InspectionSeverity | string
  findings_count: number
  summary: string
}

export interface InspectionReport extends InspectionReportRow {
  markdown: string
  payload_json: string
}

// ── Admin token (X-RST-Admin-Token) ─────────────────────────────────────
// Admin operations (LLM provider save / settings save / LLM reload) require
// the admin token unless SSO+RBAC grants the user admin server-side.
// Token lives in memory and is sent only on admin-flagged calls. First
// admin call with no token (or rejected token) → window.prompt asks
// the operator to paste it; we keep it and retry once.
const ADMIN_TOKEN_HEADER = 'X-RST-Admin-Token'

/* 只驻内存，不进 localStorage：SSO 关闭时 RST_ADMIN_TOKEN 等价于 admin，放进
   localStorage 等于给这个源上任何一段 JS 留了一份可长期读取的管理员凭据。代价是
   刷新页面要重输一次。 */
let adminTokenInMemory = ''

// 旧版把 token 存在 localStorage 的 `rst.adminToken`；升级后不再读它，顺手删掉残留。
try {
  localStorage.removeItem('rst.adminToken')
} catch {
  /* 没有 localStorage（单测 / 隐私模式） */
}

function getAdminToken(): string {
  return adminTokenInMemory
}
function setAdminToken(t: string): void {
  adminTokenInMemory = t
}
function clearAdminToken(): void {
  adminTokenInMemory = ''
}
export const adminToken = {
  get: getAdminToken,
  set: setAdminToken,
  clear: clearAdminToken,
}

type RequestOptions = RequestInit & { admin?: boolean }

export async function request<T>(path: string, init?: RequestOptions): Promise<T> {
  const wantAdmin = init?.admin === true

  const doFetch = (token: string) =>
    fetch(path, {
      ...init,
      headers: {
        'Content-Type': 'application/json',
        ...TZ_HEADERS,
        'Accept-Language': uiLocale(), // 界面语言，不是浏览器语言
        ...(token ? { [ADMIN_TOKEN_HEADER]: token } : {}),
        ...(init?.headers || {}),
      },
    })

  let r = await doFetch(wantAdmin ? getAdminToken() : '')

  // Admin retry: if server says we need an admin token, prompt + retry once.
  if (wantAdmin && r.status === 403) {
    const peek = await r
      .clone()
      .json()
      .catch(() => null as unknown as { detail?: string; code?: string } | null)
    // 认码不认字：code 是契约的一部分；detail 匹配留给还没带 code 的老网关。
    const detail = typeof peek?.detail === 'string' ? peek.detail : ''
    if (peek?.code === 'admin_session_or_token_required' || detail.includes('RST_ADMIN_TOKEN')) {
      clearAdminToken() // any stored token was rejected
      const fresh =
        typeof window !== 'undefined'
          ? window.prompt(translate(libCopy, 'adminTokenPrompt'))
          : null
      if (fresh && fresh.trim()) {
        setAdminToken(fresh.trim())
        r = await doFetch(fresh.trim())
      }
    }
  }

  if (!r.ok) {
    let body: unknown = undefined
    try {
      body = await r.json()
    } catch {
      try {
        body = await r.text()
      } catch {
        // ignore
      }
    }
    // Session expired mid-session: the middleware answers 401 {code:"login_required"}.
    // Bounce to the login form (skip when already there — a failed login isn't this).
    if (
      r.status === 401 &&
      typeof body === 'object' && body && 'code' in body &&
      (body as { code?: unknown }).code === 'login_required' &&
      typeof window !== 'undefined' &&
      !window.location.pathname.endsWith('/login')
    ) {
      window.location.assign('/v2/login')
    }
    // 英文界面下按 code 取英文文案；中文（和没带码的老错误）用后端的 detail 原文。
    const detail = apiErrorMessage(
      body,
      typeof body === 'string' && body ? body : `HTTP ${r.status}`,
    )
    const err = new Error(detail) as ApiError
    err.status = r.status
    err.body = body
    emitUpgradeNeeded(r.status, body)
    throw err
  }
  return (await r.json()) as T
}

export const api = {
  health: () => request<{ status: string }>('/healthz'),

  // SSO identity — who is logged in (from the forward-auth proxy) and whether
  // SSO is enabled for this deployment.
  me: () =>
    request<{
      authenticated: boolean
      user: { username?: string; roles?: string[]; source?: string } | null
      sso_enabled: boolean
      is_admin: boolean
      logout_url: string
    }>('/api/me'),

  licenseStatus: () =>
    request<LicenseStatus>('/api/license/status'),

  generate: (req: GenerateRequest) =>
    request<GenerateResponse>('/api/generate', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  execute: (req: ExecuteRequest) =>
    request<ExecuteResponse>('/api/execute', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  investigate: (req: InvestigateRequest) =>
    request<InvestigateResponse>('/api/investigate-alert', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  explainLog: (req: { index?: string; doc: Record<string, unknown> }) =>
    request<Record<string, unknown>>('/api/explain-log', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  // v1.0.3 — incident report
  reportIncident: (req: {
    index: string
    alert?: Record<string, unknown>
    alert_id?: string
    investigation?: Record<string, unknown>
    window_minutes?: number
    include_evidence?: boolean
    evidence_limit?: number
  }) =>
    request<{
      title: string
      generated_at: string
      markdown: string
      exec_summary: string
      investigation: Record<string, unknown>
      evidence_count: number
      metadata: Record<string, unknown>
    }>('/api/report/incident', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  // v1.0.4 — detection rule
  detectionRule: (req: {
    index: string
    question: string
    rule_type_hint?: string
  }) =>
    request<{
      rule: Record<string, unknown> | null
      explanation: string
      confidence: string
      confidence_reason?: string
      rule_type: string | null
    }>('/api/detection-rule/generate', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  // Hosts in a host group (trigger host-picker + query drill-down)
  hosts: (index: string) =>
    request<{ total: number; hosts: Array<{ hostid: string; name: string }> }>(
      `/api/hosts?index=${encodeURIComponent(index)}`,
    ),

  // Create a generated trigger in Zabbix (disabled status), optionally on
  // specific hosts (one trigger per host).
  triggerCreate: (req: { index: string; rule: Record<string, unknown>; hosts?: string[] }) =>
    request<{
      triggerid: string | null
      host: string
      hostid?: string
      expression: string
      status: string
      created_count: number
      host_count: number
      url: string
    }>('/api/trigger/create', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  // Acknowledge / close Zabbix problem events
  problemAck: (req: { eventids: string[]; close?: boolean; message?: string | null }) =>
    request<{ eventids: string[]; acknowledged: number; closed: boolean }>(
      '/api/problem/ack',
      { method: 'POST', body: JSON.stringify(req) },
    ),

  // Zabbix problems/latest-data deep link
  zabbixLink: (req: { index: string; dsl: Record<string, unknown> }) =>
    request<{ url: string; hostgroup_id?: string | null }>('/api/zabbix-link', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  // Feedback (👍 / 👎 / corrected Zabbix API 调用)
  feedback: (req: {
    question: string
    index: string
    dsl?: Record<string, unknown> | null
    correct: boolean
    comment?: string | null
    suggested_dsl?: Record<string, unknown> | null
    prompt_version?: string | null
    dsl_was_edited?: boolean | null
  }) =>
    request<{ status: string }>('/api/feedback', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  // Conversation history (multi-turn)
  conversation: (id: string) =>
    request<{
      id: string
      created_at: string
      updated_at: string
      turns: Array<{
        question: string
        dsl?: Record<string, unknown> | null
        explanation?: string
      }>
    }>(`/api/conversations/${encodeURIComponent(id)}`),

  conversationDelete: (id: string) =>
    request<{ ok: boolean }>(`/api/conversations/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    }),

  // Field masking mode info
  maskingInfo: () =>
    request<{
      current_mode: string
      available_modes: string[]
    }>('/api/masking/info'),

  // LLM router status / reload / save
  llmProviders: () =>
    request<{
      strategy?: string
      providers: Array<{
        id: string
        model: string
        base_url: string
        enabled: boolean
        tags: string[]
        api_key_last4?: string
        timeout_s?: number
        consec_failures?: number
        last_ok_at?: string | null
        last_error?: string | null
      }>
    }>('/api/llm/providers'),

  llmReload: () =>
    request<{
      providers: Array<{ id: string; model: string; base_url: string; enabled: boolean }>
    }>('/api/llm/reload', { method: 'POST', admin: true }),

  llmProvidersSave: (req: {
    providers: Array<{
      id: string
      base_url: string
      api_key: string  // empty = keep existing
      model: string
      enabled: boolean
      tags: string[]
      timeout_s: number
    }>
  }) =>
    request<{
      providers: Array<{
        id: string
        model: string
        base_url: string
        enabled: boolean
        api_key_last4?: string
      }>
    }>('/api/llm/providers/save', {
      method: 'POST',
      body: JSON.stringify(req),
      admin: true,
    }),

  // Audit log viewer (Round 6)
  auditEvents: (params?: {
    from_ts?: string
    to_ts?: string
    action?: string
    user?: string
    target_index?: string
    outcome?: string
    size?: number
    offset?: number
  }) => {
    const qs = new URLSearchParams()
    if (params) {
      for (const [k, v] of Object.entries(params)) {
        if (v !== undefined && v !== null && v !== '') qs.set(k, String(v))
      }
    }
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{
      total: number
      audit_index: string
      audit_enabled?: boolean
      events: Array<{
        '@timestamp'?: string
        action?: string
        user?: { username?: string; roles?: string[] } | null
        index?: string
        license_status?: string
        prompt_version?: string | null
        duration_ms?: number
        outcome?: string
        error?: string
        extra?: Record<string, unknown>
      }>
    }>(`/api/audit/events${suffix}`, { admin: true })
  },

  // Server-side conversations list (Round 6)
  conversationsList: (params?: { limit?: number; offset?: number }) => {
    const qs = new URLSearchParams()
    if (params?.limit) qs.set('limit', String(params.limit))
    if (params?.offset) qs.set('offset', String(params.offset))
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{
      total: number
      conversations: Array<{
        id: string
        created_at: number
        last_at: number
        turn_count: number
        first_question: string | null
      }>
    }>(`/api/conversations${suffix}`)
  },

  // Failed cases / negative feedback (Round 6)
  failedCases: (params?: { limit?: number; offset?: number; q?: string; filter?: string }) => {
    const qs = new URLSearchParams()
    // limit may be 0 ("all") — send it explicitly, so guard on undefined not falsy.
    if (params?.limit !== undefined) qs.set('limit', String(params.limit))
    if (params?.offset) qs.set('offset', String(params.offset))
    if (params?.q?.trim()) qs.set('q', params.q.trim())
    if (params?.filter && params.filter !== 'all') qs.set('filter', params.filter)
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{
      total: number
      cases: Array<{
        id?: string
        timestamp?: string
        question?: string
        index?: string
        dsl?: Record<string, unknown> | null
        correct?: boolean
        comment?: string | null
        suggested_dsl?: Record<string, unknown> | null
        prompt_version?: string | null
        dsl_was_edited?: boolean | null
      }>
    }>(`/api/feedback/failed-cases${suffix}`, { admin: true })
  },

  failedCaseDelete: (caseId: string) =>
    request<{ ok: boolean; remaining: number }>(
      `/api/feedback/failed-cases/${encodeURIComponent(caseId)}`,
      { method: 'DELETE', admin: true },
    ),

  // Dashboards (Round 6)
  dashboardsList: () =>
    request<{
      panels: Array<{
        id: string
        title: string
        description?: string
        index: string
        type: 'count' | 'table'
        dsl: Record<string, unknown>
        auto_refresh_seconds: number
      }>
    }>('/api/dashboards'),

  dashboardsSave: (panels: Array<{
    id: string
    title: string
    description?: string
    index: string
    type: 'count' | 'table'
    dsl: Record<string, unknown>
    auto_refresh_seconds?: number
  }>) =>
    request<{ panels: Array<unknown> }>('/api/dashboards', {
      method: 'POST',
      body: JSON.stringify({ panels }),
    }),

  // Reports (Round 6)
  reportGenerate: (period: 'daily' | 'weekly' | 'monthly') =>
    request<{
      period: string
      label: string
      generated_at: string
      start_at: string
      end_at: string
      markdown: string
      summary: {
        total: number
        success: number
        fail: number
        success_rate: number
        unique_users: number
        unique_indexes: number
        avg_duration_ms: number | null
        by_action: Array<{ action: string; count: number; success: number; fail: number }>
        top_indexes: Array<{ index: string; count: number }>
        top_users: Array<{ user: string; count: number }>
      }
      license_status?: string
    }>('/api/reports/generate', {
      method: 'POST',
      body: JSON.stringify({ period }),
    }),

  // Archived scheduled reports (Task: report scheduling)
  reportsHistory: (params?: { period?: string; limit?: number; offset?: number }) => {
    const qs = new URLSearchParams()
    if (params?.period) qs.set('period', params.period)
    if (params?.limit) qs.set('limit', String(params.limit))
    if (params?.offset) qs.set('offset', String(params.offset))
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<
      Array<{
        id: string
        period: string
        generated_at: string
        start_at: string
        end_at: string
        license_status?: string | null
        summary?: { total: number; success_rate: number } | null
      }>
    >(`/api/reports/history${suffix}`)
  },

  reportHistoryItem: (id: string) =>
    request<{
      id: string
      period: string
      generated_at: string
      start_at: string
      end_at: string
      license_status?: string | null
      markdown: string
      summary?: Record<string, unknown> | null
    }>(`/api/reports/history/${encodeURIComponent(id)}`),

  // Analysis records (persisted investigation / triage results)
  analysisList: (params?: { kind?: string; limit?: number; before?: number }) => {
    const qs = new URLSearchParams()
    if (params?.kind) qs.set('kind', params.kind)
    if (params?.limit) qs.set('limit', String(params.limit))
    if (params?.before) qs.set('before', String(params.before))
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{ total: number; records: AnalysisSummary[] }>(`/api/analysis${suffix}`)
  },

  analysisDetail: (id: string) =>
    request<AnalysisRecord>(`/api/analysis/${encodeURIComponent(id)}`),

  // Per-owner server state (prefs / history / saved queries / triage disposition)
  stateList: <T = unknown>(kind: string) =>
    request<{
      items: Array<{ key: string; value: T; updated_at: string | null; updated_by: string | null }>
    }>(`/api/state/${encodeURIComponent(kind)}`),

  stateGet: <T = unknown>(kind: string, key: string) =>
    request<{ key: string; value: T | null }>(
      `/api/state/${encodeURIComponent(kind)}/${encodeURIComponent(key)}`,
    ),

  statePut: (kind: string, key: string, value: unknown) =>
    request<{ ok: boolean }>(
      `/api/state/${encodeURIComponent(kind)}/${encodeURIComponent(key)}`,
      { method: 'PUT', body: JSON.stringify(value) },
    ),

  stateDelete: (kind: string, key: string) =>
    request<{ ok: boolean }>(
      `/api/state/${encodeURIComponent(kind)}/${encodeURIComponent(key)}`,
      { method: 'DELETE' },
    ),

  // Gateway settings — flat keys + sensitive sentinel pattern (Round 5)
  getSettings: () => request<SettingsResponse>('/api/settings'),

  saveSettings: (req: Record<string, string | boolean>) =>
    request<SettingsResponse>('/api/settings', {
      method: 'POST',
      body: JSON.stringify(req),
      admin: true,
    }),

  // Zabbix host group listing
  indices: (params?: { pattern?: string; include_system?: boolean }) => {
    const qs = new URLSearchParams()
    if (params?.pattern) qs.set('pattern', params.pattern)
    if (params?.include_system) qs.set('include_system', 'true')
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{
      total: number
      indices: Array<{
        name: string
        kind: 'index' | 'alias' | 'data_stream'
        attributes: string[]
        health: string
        status: string
        doc_count: number
        store_size: string
        backing_indices: string[]
      }>
    }>(`/api/indices${suffix}`)
  },

  // Field dictionary
  fieldDict: (req: { index: string; q?: string }) =>
    request<{
      index: string
      doc_count: number
      total_fields_in_mapping: number
      truncated: boolean
      fields: Array<{
        name: string
        type: string
        cardinality_approx: number | null
        samples: Array<{ value: unknown; count: number }>
      }>
    }>('/api/field-dict', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  // RAG knowledge base (v1.0.2)
  kbUpload: (req: { title: string; content: string; metadata?: Record<string, unknown> }) =>
    request<{ doc_id: string; chunk_count: number; total_chars: number }>(
      '/api/kb/upload',
      { method: 'POST', body: JSON.stringify(req), admin: true },
    ),

  kbDocuments: () =>
    request<
      Array<{
        doc_id: string | null
        title: string | null
        chunk_count: number
        first_indexed_at: string | null
        metadata: Record<string, unknown>
      }>
    >('/api/kb/documents'),

  kbSearch: (req: { query: string; top_k?: number; doc_ids?: string[] }) =>
    request<
      Array<{
        doc_id: string | null
        chunk_id: string | null
        title: string | null
        content: string | null
        score: number | null
      }>
    >('/api/kb/search', { method: 'POST', body: JSON.stringify(req) }),

  kbDelete: (docId: string) =>
    request<{ deleted: number }>(`/api/kb/${encodeURIComponent(docId)}`, {
      method: 'DELETE',
      admin: true,
    }),

  // v1.0.5 — batch triage
  triageBatch: (req: {
    alerts?: Record<string, unknown>[]
    index?: string
    all_groups?: boolean
    query?: Record<string, unknown>
    window_minutes?: number
    max_alerts?: number
    max_clusters_to_llm?: number
  }) =>
    request<{
      total_alerts: number
      total_clusters: number
      scored_clusters: number
      truncated: boolean
      clusters: Array<{
        cluster_id: string
        rule_id: string
        subject_field: string
        subject_value: string
        count: number
        alert_ids: string[]
        first_seen: string | null
        last_seen: string | null
        severity: string
        priority_rank: number
        recommendation: string
        is_likely_fp: boolean
        fp_reason: string
        attack_intent: string
      }>
      skipped_clusters?: Array<{ cluster_id: string; count: number; reason: string }>
    }>('/api/triage/batch', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  // Inspection (定期巡检) — config CRUD, ad-hoc run, report history, channel test.
  getInspectionConfig: () => request<InspectionConfig>('/api/inspection/config'),

  saveInspectionConfig: (cfg: InspectionConfig) =>
    request<InspectionConfig>('/api/inspection/config', {
      method: 'POST',
      body: JSON.stringify(cfg),
    }),

  runInspection: (taskId?: string) =>
    request<InspectionReport>('/api/inspection/run', {
      method: 'POST',
      body: JSON.stringify({ task_id: taskId ?? null }),
    }),

  listInspectionReports: (params?: { limit?: number; offset?: number }) => {
    const qs = new URLSearchParams()
    if (params?.limit) qs.set('limit', String(params.limit))
    if (params?.offset) qs.set('offset', String(params.offset))
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<InspectionReportRow[]>(`/api/inspection/reports${suffix}`)
  },

  getInspectionReport: (id: string) =>
    request<InspectionReport>(`/api/inspection/reports/${encodeURIComponent(id)}`),

  inspectionItemKeys: (hostGroup: string) =>
    request<string[]>(`/api/inspection/item-keys?host_group=${encodeURIComponent(hostGroup)}`),

  testInspectionNotify: (channel: InspectionChannel) =>
    request<{ ok: boolean; error?: string }>('/api/inspection/test-notify', {
      method: 'POST',
      body: JSON.stringify(channel),
    }),
}
