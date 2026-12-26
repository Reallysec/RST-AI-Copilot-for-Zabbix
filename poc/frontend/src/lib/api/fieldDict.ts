// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { request } from '@/lib/api'

/** 一个监控项 key 在主机组里的汇总（backend/field_dict.py）。 */
export interface FieldDictField {
  name: string
  /** Zabbix value_type 的标签：float / unsigned / character / log / text。 */
  type: string
  /** 监控项名称（取组内第一台主机的），老网关没有这个字段。 */
  item_name?: string
  units?: string
  cardinality_approx: number | null
  samples: Array<{ value: unknown; count: number }>
}

export interface FieldDictResult {
  /** 主机组名（沿用 ES 版的 `index` 键）。 */
  index: string
  /** 组内有监控项的主机数。 */
  doc_count: number
  total_fields_in_mapping: number
  truncated: boolean
  fields: FieldDictField[]
}

export function fetchFieldDict(req: { index: string; q?: string }): Promise<FieldDictResult> {
  return request<FieldDictResult>('/api/field-dict', {
    method: 'POST',
    body: JSON.stringify(req),
  })
}
