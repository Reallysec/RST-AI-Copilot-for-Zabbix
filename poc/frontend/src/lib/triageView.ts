// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { escapeCell } from '@/lib/csv'
import type { Severity } from '@/lib/severity'
import type { TriageCluster, TriageIncident } from '@/lib/api/triage'
import type { TriageStatus } from '@/lib/triageStatus'
import { uiLocale } from '@/lib/i18n'

/* 告警收敛页的纯函数：时间、严重度、CSV。单测在 triageView.test.ts。 */

export const SEVERITIES: readonly Severity[] = ['critical', 'high', 'medium', 'low', 'info']

export function normalizeSev(s: string | null | undefined): Severity {
  const v = (s || '').toLowerCase()
  return (SEVERITIES as readonly string[]).includes(v) ? (v as Severity) : 'info'
}

/**
 * Zabbix 的时间有三种写法：event.clock 是 epoch 秒（数字或数字串），手工/交接来的
 * 告警可能是 ISO。都认；认不出返回 null。
 */
export function toDate(v: unknown): Date | null {
  if (v == null || v === '') return null
  if (typeof v === 'number' || (typeof v === 'string' && /^\d+(\.\d+)?$/.test(v.trim()))) {
    const n = Number(v)
    if (!Number.isFinite(n) || n <= 0) return null
    return new Date(n < 1e12 ? n * 1000 : n)
  }
  const d = new Date(String(v))
  return Number.isNaN(d.getTime()) ? null : d
}

export function fmtTime(v: unknown): string {
  const d = toDate(v)
  if (!d) return v == null || v === '' ? '—' : String(v)
  return d.toLocaleString(uiLocale(), { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false })
}

export function clampInt(raw: string, min: number, max: number, fallback: number): number {
  const n = Number.parseInt(raw, 10)
  if (Number.isNaN(n)) return fallback
  return Math.min(max, Math.max(min, n))
}

export function sevCounts(clusters: Pick<TriageCluster, 'severity'>[]): Record<Severity, number> {
  const out: Record<Severity, number> = { critical: 0, high: 0, medium: 0, low: 0, info: 0 }
  for (const c of clusters) out[normalizeSev(c.severity)] += 1
  return out
}

/** 设备名、故障名、模型建议都可能以 = + - @ 开头；在 Excel/WPS 里那是公式。 */
function safeCell(v: unknown): string {
  if (typeof v === 'string' && /^[=+\-@\t\r]/.test(v)) return escapeCell(`'${v}`)
  return escapeCell(v)
}

export function clustersToCsv(clusters: TriageCluster[], statuses: Record<string, TriageStatus>): string {
  const cols = [
    'priority_rank', 'severity', 'problem', 'device', 'count', 'first_seen', 'last_seen',
    'status', 'root_cause', 'downstream_devices', 'is_likely_fp', 'recommendation',
  ]
  const lines = [cols.join(',')]
  for (const c of clusters) {
    lines.push([
      c.priority_rank, c.severity, c.attack_intent || c.rule_id, c.subject_value, c.count,
      toDate(c.first_seen)?.toISOString() ?? '', toDate(c.last_seen)?.toISOString() ?? '',
      statuses[c.cluster_id] ?? 'open', !!c.is_root_cause, c.symptom_hosts ?? '',
      c.is_likely_fp, c.recommendation,
    ].map(safeCell).join(','))
  }
  return '﻿' + lines.join('\n') + '\n'
}

/**
 * 调查一个分组要带哪个主机组。后端 _check_index('') 在白名单 / 无组上下文下会 403，
 * 所以不能送空串：先用这次收敛跑在哪个组（单组模式 / 交接时带过来的组），
 * 跨全部组时退到该分组所属风暴的 blast_radius.host_groups（后端已按白名单过滤）。
 * 一个都定不下来就返回 null，调用方禁用「调查」。
 */
export function investigateGroupFor(
  cluster: Pick<TriageCluster, 'cluster_id'>,
  runIndex: string | null | undefined,
  incidents: ReadonlyArray<Pick<TriageIncident, 'root_cluster_ids' | 'collapsed_cluster_ids' | 'blast_radius'>> = [],
): string | null {
  const own = (runIndex ?? '').trim()
  if (own) return own
  for (const inc of incidents) {
    const ids = [...(inc.root_cluster_ids ?? []), ...(inc.collapsed_cluster_ids ?? [])]
    if (!ids.includes(cluster.cluster_id)) continue
    const g = (inc.blast_radius?.host_groups ?? []).find((x) => x.trim())
    if (g) return g
  }
  return null
}
