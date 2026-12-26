// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * 实时告警 / 网络态势的 API —— 对应 backend/alerts_routes.py 与 posture_routes.py。
 * 告警是 Zabbix 故障事件（problem），由轮询（event.get）或 Webhook 媒介推送入库。
 */

import { request } from '@/lib/api'

export type AlertSeverity = 'info' | 'low' | 'medium' | 'high' | 'critical'

/** backend/alerts/store.py `_row` */
export interface RealtimeAlert {
  alert_id: string
  eventid: string
  triggerid: string
  rule_id: string
  rule_name: string
  severity: AlertSeverity | string
  zabbix_severity: number
  clock: number
  '@timestamp': string
  host: string
  hostid: string
  subject_field: string | null
  subject_value: string | null
  origin: 'poll' | 'webhook' | string
  status: 'problem' | 'resolved' | string
  /** 在 Zabbix 中确认过。旧网关的响应里没有这一字段。 */
  acknowledged?: boolean
  resolved_at: string | null
  summary: string
  ingested_at: string
  summary_skipped?: boolean
}

export interface AlertDetail extends RealtimeAlert {
  raw?: Record<string, unknown>
}

export interface CountBucket {
  key: string
  count: number
}

export interface AlertStats {
  total: number
  by_severity: CountBucket[]
  by_rule: CountBucket[]
  over_time: Array<{ ts: string; count: number }>
}

export interface AlertIngestStatus {
  source: string
  enabled: boolean
  interval: number
  groups: string[]
  scope_error: string | null
  webhook_enabled: boolean
  cursor_eventid: string | null
  last_tick_at: string | null
  last_error: string | null
  summary_skipped_recent: number
  /** Webhook alerts refused at ingest (host outside RST_INDEX_WHITELIST), since gateway start. */
  whitelist_dropped?: number
  summary_budget_s: number
  summary_concurrency: number
}

export interface AlertEnrichment {
  host: { hostid: string; host: string; name: string; enabled: boolean; in_maintenance: boolean }
  groups: string[]
  interfaces: Array<{ type: string; ip?: string; dns?: string; port?: string; available?: string; error?: string; main?: string }>
  inventory: Record<string, string>
  recent_problems: Array<{
    eventid: string
    name: string
    severity: string
    severity_name: string
    clock: string
    acknowledged: string
  }>
}

export interface AlertZabbixLink {
  event_url: string | null
  problems_url: string
  eventid: string | null
  hostid: string | null
}

export interface AlertListParams {
  limit?: number
  severity?: string
  before?: string
  rule?: string
  since?: string
  until?: string
  status?: string
  host?: string
  /** 主机组；不传 = 白名单内全部。 */
  group?: string
}

function qs(params: object): string {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== '') q.set(k, String(v))
  }
  const s = q.toString()
  return s ? `?${s}` : ''
}

const enc = encodeURIComponent

export const alertsApi = {
  list: (p: AlertListParams = {}) => request<{ alerts: RealtimeAlert[] }>(`/api/alerts${qs(p)}`),
  stats: (p: { rule?: string; since?: string; until?: string; group?: string } = {}) =>
    request<AlertStats>(`/api/alerts/stats${qs(p)}`),
  detail: (id: string) => request<AlertDetail>(`/api/alerts/${enc(id)}`),
  enrichment: (id: string) =>
    request<{ enrichment: AlertEnrichment | null }>(`/api/alerts/${enc(id)}/enrichment`),
  zabbixLink: (id: string) => request<AlertZabbixLink>(`/api/alerts/${enc(id)}/zabbix-link`),
  ingestStatus: () => request<AlertIngestStatus>('/api/alerts/ingest/status'),
}

/** SSE 地址和 Webhook 媒介下载地址：给 EventSource / <a download> 用的裸路径。 */
export const ALERT_STREAM_URL = '/api/alerts/stream'
/** 按主机组过滤的实时流（后端同样套白名单）。 */
export const alertStreamUrl = (group?: string) =>
  group ? `${ALERT_STREAM_URL}?group=${encodeURIComponent(group)}` : ALERT_STREAM_URL
export const MEDIA_TYPE_URL = '/api/alerts/ingest/media-type'
export const INGEST_PATH = '/api/alerts/ingest'

/* ---------------- 网络态势 ---------------- */

export interface PostureSummary {
  problems: { total: number; unacknowledged: number; by_severity: CountBucket[] }
  hosts: { monitored: number; unreachable: number }
  unreachable_hosts: {
    total: number
    by_type: Record<string, number>
    hosts: Array<{ hostid: string; host: string; reasons: Array<{ type: string; ip: string | null; error: string }> }>
  }
  /** 旧网关没有这一段（busy-link 计数是 wave 2 加的）。 */
  links?: {
    total: number
    busy: number
    threshold_pct: number
    top: Array<{ hostid: string; host: string; interface: string; name: string; util_pct: number }>
  }
  top_noisy_triggers: Array<{ triggerid: string; name: string; host: string; severity: string; count: number }>
  top_flapping_interfaces: Array<{ hostid: string; host: string; triggerid: string; name: string; count: number; last_clock: number }>
  timeline: Array<{ ts: string; count: number; max_severity: string | null }>
  recent_problems: Array<{ eventid: string; name: string; host: string; severity: string; clock: number }>
  window: { since: string; until: string; bucket_seconds: number }
  group: string | null
  events_truncated: boolean
}

export const postureApi = {
  summary: (p: { group?: string; hours?: number } = {}) =>
    request<PostureSummary>(`/api/posture/summary${qs(p)}`),
}
