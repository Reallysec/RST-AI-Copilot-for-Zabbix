// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { AuditEvent } from '@/lib/api/admin'

/** 审计导出的列。和后端事件字段一一对应，user 取用户名。 */
export const AUDIT_CSV_COLUMNS = [
  '@timestamp', 'action', 'outcome', 'user', 'host_group', 'duration_ms', 'error', 'source_ip',
] as const

function cell(v: unknown): string {
  let s = v == null ? '' : typeof v === 'object' ? JSON.stringify(v) : String(v)
  // 公式注入：= + - @ 开头（或前导 Tab / CR）的格子，Excel 会当公式执行。加单引号当文本。
  if (/^[=+\-@\t\r]/.test(s)) s = `'${s}`
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
}

export function auditCsv(rows: AuditEvent[]): string {
  const lines = rows.map((r) =>
    [
      r['@timestamp'], r.action, r.outcome, r.user?.username, r.index,
      r.duration_ms, r.error, r.source_ip,
    ].map(cell).join(','),
  )
  return [AUDIT_CSV_COLUMNS.join(','), ...lines].join('\n')
}
