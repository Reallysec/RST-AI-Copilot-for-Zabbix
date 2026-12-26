// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { translate } from '@/lib/i18n'
import { commonCopy } from '@/locales/common'
import { kbCopy } from '@/locales/kb'

/* 后端这条错误是英文的技术描述（"RST_EMBED_MODEL is not set"），对着操作的人
   要换成「谁能修、去哪修」。 */
export function isEmbedNotConfigured(msg: string | null | undefined): boolean {
  if (!msg) return false
  const m = msg.toLowerCase()
  return (
    m.includes('embed model not configured') ||
    m.includes('embed_model not configured') ||
    m.includes('rst_embed_model')
  )
}

/* 相似度只有三档读法：稳、还行、勉强。数字本身也在药丸里，颜色只是让人不用去
 * 比较 0.78 和 0.83。 */
export function scoreVariant(score: number | null): 'success-light' | 'primary-light' | 'secondary' {
  if (score === null) return 'secondary'
  if (score >= 0.85) return 'success-light'
  if (score >= 0.75) return 'primary-light'
  return 'secondary'
}

/* 「刚刚 / N 分钟前」那四档走 common.ts。这里比它多一档「N 个月前」，超过一年直接写日期。 */
export function formatRelativeOrIso(iso: string | null, now: number = Date.now()): string {
  if (!iso) return translate(kbCopy, 'timeUnknown')
  const ts = Date.parse(iso)
  if (Number.isNaN(ts)) return iso
  const sec = Math.floor((now - ts) / 1000)
  if (sec < 60) return translate(commonCopy, 'justNow')
  const min = Math.floor(sec / 60)
  if (min < 60) return translate(commonCopy, 'minutesAgo', { n: min })
  const hr = Math.floor(min / 60)
  if (hr < 24) return translate(commonCopy, 'hoursAgo', { n: hr })
  const day = Math.floor(hr / 24)
  if (day < 30) return translate(commonCopy, 'daysAgo', { n: day })
  const mo = Math.floor(day / 30)
  if (mo < 12) return translate(kbCopy, 'monthsAgo', { n: mo })
  return iso.slice(0, 10)
}

/** 最近一篇的入库时间（ms），没有可解析的时间戳时为 0。 */
export function newestIndexedAt(docs: { first_indexed_at: string | null }[]): number {
  return docs
    .map((d) => (d.first_indexed_at ? Date.parse(d.first_indexed_at) : NaN))
    .filter((t) => !Number.isNaN(t))
    .reduce((max, t) => (t > max ? t : max), 0)
}
