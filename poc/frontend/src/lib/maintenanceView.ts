// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { MaintenanceTag } from '@/lib/api/maintenance'
import { uiLocale } from '@/lib/i18n'

/* 维护窗口页的纯函数。单测在 maintenanceView.test.ts。 */

/** 90 → "1h 30m"；1500 → "1d 1h"。单位字母两种语言通用。 */
export function fmtDuration(minutes: number): string {
  const m = Math.max(0, Math.round(minutes || 0))
  const d = Math.floor(m / 1440)
  const h = Math.floor((m % 1440) / 60)
  const mm = m % 60
  const parts = [d && `${d}d`, h && `${h}h`, mm && `${mm}m`].filter(Boolean)
  return parts.length ? parts.slice(0, 2).join(' ') : '0m'
}

/** Zabbix 的维护标签：operator 0 = 等于，2 = 包含。 */
export function tagText(t: MaintenanceTag): string {
  const op = String(t.operator ?? '2') === '0' ? '=' : '~'
  return t.value ? `${t.tag}${op}${t.value}` : t.tag
}

/** ISO（带时区偏移）→ 本地 "MM-DD HH:mm"；认不出原样返回。 */
export function fmtWhen(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString(uiLocale(), { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false })
}

/** 确认令牌还剩多少秒；没有或已过期返回 0。 */
export function secondsLeft(expiresAt: string | null | undefined, now: number = Date.now()): number {
  if (!expiresAt) return 0
  const t = Date.parse(expiresAt)
  return Number.isNaN(t) ? 0 : Math.max(0, Math.floor((t - now) / 1000))
}
