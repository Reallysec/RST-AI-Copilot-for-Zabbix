// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { FieldDictField } from '@/lib/api/fieldDict'

/*
 * 监控项字典的纯逻辑：值类型分桶、概览统计、样本值格式化。页面只管画。
 *
 * Zabbix 的 value_type 只有五种（backend/zabbix_client.py VALUE_TYPE_LABELS）：
 * float / unsigned 是数值，能画趋势、能比阈值；character / text / log 是字符串。
 * 老网关或别的来源可能给出 ES 风格的名字（long、double…），一并归进数值。
 */
export type TypeBucket = 'all' | 'numeric' | 'character' | 'text' | 'log' | 'other'

export const TYPE_BUCKETS: Exclude<TypeBucket, 'all'>[] = ['numeric', 'character', 'text', 'log', 'other']

const NUMERIC_TYPES = new Set([
  'float', 'unsigned', 'numeric', 'uint64', 'int', 'integer', 'double', 'long',
])

export function bucketOf(type: string): Exclude<TypeBucket, 'all'> {
  const t = (type || '').toLowerCase()
  if (NUMERIC_TYPES.has(t)) return 'numeric'
  if (t === 'character' || t === 'char' || t === 'str' || t === 'string') return 'character'
  if (t === 'text') return 'text'
  if (t === 'log') return 'log'
  return 'other'
}

export function formatSampleValue(v: unknown): string {
  if (v === null || v === undefined) return 'null'
  if (typeof v === 'string') return v
  if (typeof v === 'number' || typeof v === 'boolean') return String(v)
  try { return JSON.stringify(v) } catch { return String(v) }
}

export function filterFields(
  fields: FieldDictField[], text: string, bucket: TypeBucket,
): FieldDictField[] {
  const q = text.trim().toLowerCase()
  return fields.filter((f) => {
    if (bucket !== 'all' && bucketOf(f.type) !== bucket) return false
    if (q && !f.name.toLowerCase().includes(q) && !(f.item_name ?? '').toLowerCase().includes(q)) {
      return false
    }
    return true
  })
}

export interface FieldOverview {
  byBucket: Record<Exclude<TypeBucket, 'all'>, number>
  /** 组里有这个 key，但没有一台主机报过值 —— 写了问题也查不出东西。 */
  empty: number
  /** 独立取值最多的 key（常见是接口描述、主机名一类）。 */
  top: FieldDictField | null
  maxCardinality: number
}

/** 按整份扫描结果算，不按当前筛选 / 当前页 —— 翻页和改筛选时这排数字不该变。 */
export function computeOverview(fields: FieldDictField[]): FieldOverview {
  const byBucket = { numeric: 0, character: 0, text: 0, log: 0, other: 0 }
  let empty = 0
  let top: FieldDictField | null = null
  let maxCardinality = 0
  for (const f of fields) {
    byBucket[bucketOf(f.type)] += 1
    if ((f.samples?.length ?? 0) === 0) empty += 1
    const c = f.cardinality_approx
    if (typeof c === 'number') {
      if (c > maxCardinality) maxCardinality = c
      if (c > (top?.cardinality_approx ?? -1)) top = f
    }
  }
  return { byBucket, empty, top, maxCardinality }
}

/** 基数条的宽度百分比：至少 2%，0 宽的条读起来像「没数据」。 */
export function cardinalityPct(value: number, max: number): number {
  return max > 0 ? Math.max(2, Math.round((value / max) * 100)) : 0
}

/**
 * 空态里的示例主机组：只给这台 Zabbix 上真有、白名单允许（/api/indices 已过滤）、
 * 而且有主机的组，主机多的在前。以前写死的 Zabbix 默认组在客户实例上多半不存在。
 */
export function suggestGroups(groups: Array<{ name: string; doc_count: number }>, max = 4): string[] {
  return groups
    .filter((g) => g.name && g.doc_count > 0)
    .sort((a, b) => b.doc_count - a.doc_count || a.name.localeCompare(b.name))
    .slice(0, max)
    .map((g) => g.name)
}
