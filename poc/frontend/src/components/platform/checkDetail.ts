// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { PlatformCheck, PlatformVerdict } from '@/lib/api/platform'

/*
 * 体检页的纯逻辑：检查项分组、明细拆分。单独一个文件，方便测，也免得组件文件
 * 同时导出常量破坏 Fast Refresh。
 */

export type GroupId = 'todo' | 'ok' | 'unknown'

export function groupChecks(checks: PlatformCheck[]): Record<GroupId, PlatformCheck[]> {
  const groups: Record<GroupId, PlatformCheck[]> = { todo: [], ok: [], unknown: [] }
  for (const c of checks) {
    const g: GroupId =
      c.verdict === 'fail' || c.verdict === 'warn' ? 'todo' : c.verdict === 'ok' ? 'ok' : 'unknown'
    groups[g].push(c)
  }
  // 异常排在注意前面：同一组里先看最要紧的。sort 是稳定的，同级保持后端顺序。
  groups.todo.sort((a, b) => rank(b.verdict) - rank(a.verdict))
  return groups
}

const rank = (v: PlatformVerdict) => (v === 'fail' ? 1 : 0)

/** 一个能当表画的数组：非空，且每项都是扁平对象（每个 proxy 一行、每个进程一行）。 */
export function isRowArray(v: unknown): v is Record<string, unknown>[] {
  return (
    Array.isArray(v) &&
    v.length > 0 &&
    v.every(
      (it) =>
        it != null &&
        typeof it === 'object' &&
        !Array.isArray(it) &&
        Object.values(it).every((cell) => cell == null || typeof cell !== 'object'),
    )
  )
}

/** 明细拆三份：标量并成一行键值，行数组画成表，其余（嵌套对象、标量数组）落回 JSON。 */
export function splitDetail(detail: Record<string, unknown>) {
  const scalars: [string, unknown][] = []
  const tables: [string, Record<string, unknown>[]][] = []
  const rest: Record<string, unknown> = {}
  for (const [k, v] of Object.entries(detail)) {
    if (v == null || typeof v !== 'object') scalars.push([k, v])
    else if (isRowArray(v)) tables.push([k, v])
    else if (!(Array.isArray(v) && v.length === 0)) rest[k] = v
  }
  return { scalars, tables, rest }
}
