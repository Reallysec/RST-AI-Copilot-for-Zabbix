// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { request } from '@/lib/api'

/* 设备台账 —— backend/enrichment_routes.py + enrich/ledger.py。整组只给管理员。 */

export type AssetSource = 'zabbix' | 'zabbix+csv' | 'csv'

export interface AssetEntry {
  id: string
  source: AssetSource
  hostid: string | null
  host: string
  name: string
  ip: string
  groups: string[]
  vendor: string
  model: string
  version: string
  serial: string
  location: string
  type: string
  criticality: string
  category: string
  owner: string
  department: string
  csv_name?: string
}

export interface AssetSummary {
  counts: { assets: number; zabbix: number; csv: number; csv_only: number }
  coverage: { hosts: number; with_csv: number; with_vendor_model: number; ratio: number | null }
}

export interface AssetStatus {
  sources: Record<string, boolean>
  zabbix_error: string | null
  zabbix_synced_age_s: number | null
}

export const assetsApi = {
  summary: () => request<AssetSummary>('/api/admin/enrichment/summary', { admin: true }),
  status: () => request<AssetStatus>('/api/admin/enrichment/status', { admin: true }),
  entries: (p: { q?: string; limit?: number; after?: number }) => {
    const q = new URLSearchParams({ kind: 'assets', limit: String(p.limit ?? 50) })
    if (p.q) q.set('q', p.q)
    if (p.after) q.set('after', String(p.after))
    return request<{ total: number; rows: AssetEntry[]; next: number | null }>(
      `/api/admin/enrichment/entries?${q}`,
      { admin: true },
    )
  },
  importCsv: (csv: string, replace = false) =>
    request<{ indexed: number; replaced: boolean }>('/api/admin/enrichment/assets', {
      method: 'POST',
      admin: true,
      body: JSON.stringify({ csv, replace }),
    }),
}
