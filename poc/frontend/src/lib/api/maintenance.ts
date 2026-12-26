// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { request } from '@/lib/api'

/* 维护窗口助手（/api/maintenance）。形状照 backend/maintenance_assist.build_params() / summarize()。 */

export interface MaintenancePreview {
  name: string
  hosts: string[]
  groups: string[]
  start: string
  end: string
  duration_minutes: number
  recurrence: 'once' | 'daily' | 'weekly'
  every: number | null
  active_till: string
  data_collection: boolean
  tags: string[]
}

export interface MaintenanceDraft {
  preview: MaintenancePreview
  params: Record<string, unknown>
  warnings: string[]
  explanation: string
  /** null = 解析不出任何主机/主机组，不能创建。 */
  confirm_token: string | null
  expires_at?: string
}

export interface MaintenanceTag {
  tag: string
  operator?: number | string
  value?: string
}

export interface MaintenanceItem {
  maintenanceid: string
  name: string
  description: string
  data_collection: boolean
  active_since: string
  active_till: string
  status: 'active' | 'upcoming'
  hosts: string[]
  groups: string[]
  timeperiods: Array<Record<string, unknown>>
  tags: MaintenanceTag[]
  /** 本产品创建的（描述里带标记），只有这些能在这里取消。 */
  managed: boolean
}

export const draftMaintenance = (req: { index: string; question: string }) =>
  request<MaintenanceDraft>('/api/maintenance/draft', { method: 'POST', body: JSON.stringify(req) })

export const applyMaintenance = (confirm_token: string) =>
  request<{ maintenanceids: string[]; preview: MaintenancePreview }>('/api/maintenance/apply', {
    method: 'POST',
    body: JSON.stringify({ confirm_token }),
  })

export const listMaintenances = (index?: string) =>
  request<{ total: number; maintenances: MaintenanceItem[] }>(
    `/api/maintenance${index ? `?index=${encodeURIComponent(index)}` : ''}`,
  )

export const cancelMaintenance = (maintenanceid: string) =>
  request<{ maintenanceids: string[] }>(`/api/maintenance/${encodeURIComponent(maintenanceid)}`, { method: 'DELETE' })
