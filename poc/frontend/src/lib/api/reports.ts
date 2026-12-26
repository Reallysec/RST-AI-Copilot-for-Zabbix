// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * 运维报告 API —— backend/reports.py（generate）、main.py（history）、
 * reports_routes.py（SLA），巡检报告归档在 inspection_endpoints.py。
 */

import { request, type InspectionReport, type InspectionReportRow } from '@/lib/api'

export type ReportPeriod = 'daily' | 'weekly' | 'monthly'

export interface LinkRow {
  hostid: string
  host: string
  interface: string
  name: string
  speed_bps: number | null
  in_p95_bps: number | null
  out_p95_bps: number | null
  p95_bps: number
  util_pct: number | null
  days_left: number | null
}

export interface LinksSection {
  total: number
  busy_threshold_pct: number
  top: LinkRow[]
  busy: LinkRow[]
  forecast: LinkRow[]
  degraded: string | null
}

export interface ProblemsSection {
  total: number
  resolved: number
  acknowledged: number
  open: number
  mtta_s: number | null
  mttr_s: number | null
  /** 下标 = Zabbix 严重度 0-5，名字是后端的中文档位名。 */
  severity: Array<{ severity: string; count: number }>
  top_triggers: Array<{ triggerid: string; name: string; severity: string; count: number }>
  top_hosts: Array<{ hostid: string; host: string; count: number }>
  degraded: string | null
}

export interface AvailabilitySection {
  hosts: number
  avg_pct: number | null
  worst: Array<{ host: string; availability_pct: number }>
  degraded: string | null
}

export interface SlaService {
  serviceid: string
  name: string
  sli: number | null
  uptime_s: number
  downtime_s: number
  excluded_downtimes: unknown[]
  slo_met: boolean | null
}

export interface SlaRow {
  slaid: string
  name: string
  slo: number | null
  periods: unknown[]
  services: SlaService[]
}

export interface SlaSection {
  slas: SlaRow[]
  degraded: string | null
}

export interface AuditSummary {
  total: number
  success: number
  fail: number
  success_rate: number
  unique_users: number
  unique_indexes: number
  avg_duration_ms: number | null
  by_action: Array<{ action: string; count: number; success?: number; fail?: number }>
  top_indexes: Array<{ index: string; count: number }>
  top_users: Array<{ user: string; count: number }>
  degraded: string | null
}

export interface ReportData {
  period: ReportPeriod
  label: string
  generated_at: string
  start_at: string
  end_at: string
  markdown: string
  summary: AuditSummary
  /** 旧网关只有 audit 摘要，没有这一段。 */
  network?: {
    links: LinksSection
    problems: ProblemsSection
    availability: AvailabilitySection
    sla: SlaSection | null
  }
  degraded?: Array<{ source: string; label: string; reason: string }>
  license_status?: string | null
}

export interface ArchivedReportRow {
  id: string
  period: string
  generated_at: string
  start_at: string
  end_at: string
  license_status?: string | null
  summary?: { total?: number; success_rate?: number } | null
}

export interface SlaReport {
  period: ReportPeriod
  start_at: string
  end_at: string
  slas: SlaRow[]
  markdown: string
}

export const reportsApi = {
  generate: (period: ReportPeriod) =>
    request<ReportData>('/api/reports/generate', { method: 'POST', body: JSON.stringify({ period }) }),
  history: (limit = 50) => request<ArchivedReportRow[]>(`/api/reports/history?limit=${limit}`),
  historyItem: (id: string) =>
    request<ArchivedReportRow & { markdown: string }>(`/api/reports/history/${encodeURIComponent(id)}`),
  sla: (period: ReportPeriod, slaId?: string) =>
    request<SlaReport>(`/api/reports/sla?period=${period}${slaId ? `&sla_id=${encodeURIComponent(slaId)}` : ''}`),
  inspectionList: (limit = 100) => request<InspectionReportRow[]>(`/api/inspection/reports?limit=${limit}`),
  inspectionItem: (id: string) => request<InspectionReport>(`/api/inspection/reports/${encodeURIComponent(id)}`),
}
