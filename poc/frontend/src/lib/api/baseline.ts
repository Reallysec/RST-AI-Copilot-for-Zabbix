// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { request } from '@/lib/api'
import type { Lang } from '@/lib/i18n'

/* 监控健康度基线 —— backend/baseline_routes.py、baseline/{engine,rules,store}.py。 */

export type BaselineVerdict = 'pass' | 'fail' | 'error' | 'manual_review'

export interface BaselineEolHost {
  hostid: string
  host: string
  verdict: BaselineVerdict
  actual: string
  /** 老轮次（加字段之前跑的）没有这两个。 */
  device?: { vendor: string | null; model: string | null; version: string | null }
  unverified?: boolean
}

export interface BaselineRunSummary {
  run_id: string
  trigger: string
  rule_count: number
  host_count: number
  pass: number
  fail: number
  error: number
  manual_review: number
  /** null = 这一轮什么都没评到，不是 100。 */
  score: number | null
  eol?: { counts: Partial<Record<BaselineVerdict, number>>; hosts: BaselineEolHost[] }
  started_at: string
  finished_at: string
}

export interface BaselineResult {
  run_id: string
  rule_id: string
  hostid: string
  host: string
  device_class: string
  title: string
  /** English title of an unrenamed bundled rule (backend `rules.with_title_en`). */
  title_en?: string
  category: string
  severity: string
  verdict: BaselineVerdict
  actual: string
  remediation: string
  checked_at: string
}

export interface BaselineHostScore {
  hostid: string
  host: string
  device_class: string
  pass: number
  fail: number
  error: number
  manual_review: number
  score: number | null
}

export type BaselineApplies = 'all' | 'network' | 'server'

export interface BaselineRule {
  rule_id: string
  title: string
  /** English title of an unrenamed bundled rule; custom / renamed rules have none. */
  title_en?: string
  check: string
  params: Record<string, unknown>
  severity: string
  applies_to: BaselineApplies
  category: string
  remediation: string
  enabled: boolean
  builtin?: boolean
}

/** Rule title in the UI language: bundled rules ship both, the rest only `title`. */
export function ruleTitle(r: { title: string; title_en?: string }, lang: Lang): string {
  return (lang === 'en' && r.title_en) || r.title
}

export const baselineApi = {
  summary: () => request<{ run: BaselineRunSummary | null }>('/api/baseline/summary'),
  run: () => request<BaselineRunSummary>('/api/baseline/run', { method: 'POST', body: '{}' }),
  results: (p: { run_id?: string; verdict?: string; size?: number } = {}) => {
    const q = new URLSearchParams()
    if (p.run_id) q.set('run_id', p.run_id)
    if (p.verdict) q.set('verdict', p.verdict)
    q.set('size', String(p.size ?? 2000))
    return request<{ run_id: string | null; count: number; results: BaselineResult[] }>(
      `/api/baseline/results?${q}`,
    )
  },
  hosts: (runId?: string) =>
    request<{ run_id: string | null; count: number; hosts: BaselineHostScore[] }>(
      `/api/baseline/hosts${runId ? `?run_id=${encodeURIComponent(runId)}` : ''}`,
    ),
  runs: (size = 30) =>
    request<{ count: number; runs: BaselineRunSummary[] }>(`/api/baseline/runs?size=${size}`),
  rules: () => request<{ count: number; rules: BaselineRule[]; checks: string[] }>('/api/baseline/rules'),
  upsertRule: (rule: Omit<BaselineRule, 'builtin'>) =>
    request<{ ok: boolean; rule_id: string }>('/api/baseline/rules', {
      admin: true,
      method: 'POST',
      body: JSON.stringify(rule),
    }),
  deleteRule: (ruleId: string) =>
    request<{ ok: boolean }>(`/api/baseline/rules/${encodeURIComponent(ruleId)}`, { method: 'DELETE', admin: true }),
}
