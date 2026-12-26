// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { request, type AnalysisSummary } from '@/lib/api'

/* 分析记录（/api/analysis）+ 推送调查结论（/api/investigate-alert/notify）。 */

export type AnalysisKind = 'investigation' | 'triage'

export function listAnalysis(params: { kind?: AnalysisKind; q?: string; limit?: number; before?: number }) {
  const qs = new URLSearchParams()
  if (params.kind) qs.set('kind', params.kind)
  if (params.q) qs.set('q', params.q)
  if (params.limit) qs.set('limit', String(params.limit))
  if (params.before) qs.set('before', String(params.before))
  const suffix = qs.toString() ? `?${qs}` : ''
  return request<{ total: number; records: AnalysisSummary[] }>(`/api/analysis${suffix}`)
}

/** 把一条调查结论推给通知渠道。dispatched = 0：没有配置或没有满足严重度门槛的渠道。 */
export function notifyInvestigation(investigation: Record<string, unknown>) {
  return request<{ dispatched: number }>('/api/investigate-alert/notify', {
    method: 'POST',
    body: JSON.stringify({ investigation }),
  })
}
