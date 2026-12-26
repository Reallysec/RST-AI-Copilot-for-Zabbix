// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { request } from '@/lib/api'

/* Zabbix 自身体检 —— backend/platform_ops_routes.py + platform_ops/checks.py。 */

export type PlatformVerdict = 'ok' | 'warn' | 'fail' | 'unknown'

export interface PlatformCheck {
  id: string
  title: string
  verdict: PlatformVerdict
  summary: string
  detail: Record<string, unknown>
  advice: string
}

export interface PlatformReport {
  generated_at: string
  server_host: string
  verdict: PlatformVerdict
  counts: Partial<Record<PlatformVerdict, number>>
  checks: PlatformCheck[]
}

export interface PlatformInterpretation {
  conclusion: string
  actions: { title: string; why: string; how: string }[]
  degraded: boolean
  rag_used: boolean
}

export const platformApi = {
  checkup: () => request<PlatformReport>('/api/platform/checkup'),
  interpret: () =>
    request<{ report: PlatformReport; interpretation: PlatformInterpretation }>(
      '/api/platform/interpret',
      { method: 'POST' },
    ),
}
