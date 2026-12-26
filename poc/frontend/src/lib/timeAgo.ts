// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { translate } from '@/lib/i18n'
import { commonCopy } from '@/locales/common'

/*
 * 后端的时间戳有两种形状：ISO 串（审计、许可）和 epoch 秒（llm_router 的
 * `time.time()`）。都归成毫秒；解析不了返回 null，调用方画「—」而不是抛
 * RangeError（`Date.parse(1789233720.9)` 是 NaN）。
 */
export function toMs(v: string | number | null | undefined): number | null {
  if (v == null || v === '' || v === 0) return null
  const n = typeof v === 'number' ? (v < 1e12 ? v * 1000 : v) : Date.parse(v)
  return Number.isFinite(n) ? n : null
}

/** 「3 分钟前」—— 跟着界面语言走。 */
export function timeAgo(ts: number, now = Date.now()): string {
  if (!Number.isFinite(ts)) return '—'
  const diff = now - ts
  if (diff < 60_000) return translate(commonCopy, 'justNow')
  if (diff < 3_600_000) return translate(commonCopy, 'minutesAgo', { n: Math.floor(diff / 60_000) })
  if (diff < 86_400_000) return translate(commonCopy, 'hoursAgo', { n: Math.floor(diff / 3_600_000) })
  if (diff < 7 * 86_400_000) return translate(commonCopy, 'daysAgo', { n: Math.floor(diff / 86_400_000) })
  return new Date(ts).toISOString().slice(0, 10)
}
