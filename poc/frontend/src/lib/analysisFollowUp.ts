// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { translate } from '@/lib/i18n'
import { analysisCopy } from '@/locales/analysis'

/**
 * 从一条归档记录接出一个能直接问的问题。
 *
 * `subject` 是 `{type, value}`：调查记录里是受影响设备（host / ip …），收敛记录里是
 * 「N clusters」—— 后者接不出问题，返回 null，按钮就不显示。
 */
export function followUpQuestion(rec: { kind: string; subject?: { type?: string; value?: string } | null }): string | null {
  const type = rec.subject?.type ?? ''
  const value = (rec.subject?.value ?? '').trim()
  if (!value || type === 'triage' || rec.kind === 'triage') return null
  return translate(analysisCopy, 'followUpQuestion', { value })
}

/**
 * 归档记录的标题。后端取不到 `alert_type` 时写的是字符串 "unknown"（已入库的追不回来），
 * 在渲染这一层兜：能用设备就用设备，再不行按类型说一句。
 */
export function recordTitle(rec: {
  kind?: string
  title?: string
  subject?: { type?: string; value?: string } | null
}): string {
  const t = (rec.title ?? '').trim()
  if (t && t.toLowerCase() !== 'unknown') return t
  const value = (rec.subject?.value ?? '').trim()
  if (value && (rec.subject?.type ?? '') !== 'triage') return value
  return kindLabel(rec.kind)
}

/**
 * 记录类型的显示名。列表默认只给 investigation / triage，但老数据或以后的新类型
 * （例如 result_explain）可能出现 —— 给一个说得通的名字，不显示裸 kind、也不冒充「故障调查」。
 */
export function kindLabel(kind: string | undefined): string {
  if (kind === 'triage') return translate(analysisCopy, 'detailTriage')
  if (kind === 'investigation') return translate(analysisCopy, 'detailInvestigation')
  if (kind === 'result_explain') return translate(analysisCopy, 'kindResultExplain')
  return translate(analysisCopy, 'kindOther')
}
