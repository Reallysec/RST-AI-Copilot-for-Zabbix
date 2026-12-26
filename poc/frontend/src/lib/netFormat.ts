// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { presetMs } from '@/lib/timeRangePicker'

/* 网络运维数字的格式化：带宽、时长、严重度换算。态势、实时告警、报告三页共用。 */

const BPS_UNITS = ['bps', 'Kbps', 'Mbps', 'Gbps', 'Tbps']

/** 1_250_000 → "1.25 Mbps"。链路速率按 1000 进位（网络惯例，不是 1024）。 */
export function formatBps(v: number | null | undefined): string {
  if (v == null || !Number.isFinite(v)) return '—'
  let n = Math.abs(v)
  let i = 0
  while (n >= 1000 && i < BPS_UNITS.length - 1) {
    n /= 1000
    i++
  }
  const digits = n >= 100 || i === 0 ? 0 : n >= 10 ? 1 : 2
  return `${(Math.sign(v) * n).toFixed(digits)} ${BPS_UNITS[i]}`
}

/** 秒 → "2h 05m" / "3m 20s" / "45s" / "1d 4h"。MTTA / MTTR / 停机时长用。 */
export function formatDuration(sec: number | null | undefined): string {
  if (sec == null || !Number.isFinite(sec) || sec < 0) return '—'
  const s = Math.round(sec)
  const d = Math.floor(s / 86400)
  const h = Math.floor((s % 86400) / 3600)
  const m = Math.floor((s % 3600) / 60)
  const r = s % 60
  if (d > 0) return `${d}d ${h}h`
  if (h > 0) return `${h}h ${String(m).padStart(2, '0')}m`
  if (m > 0) return `${m}m ${String(r).padStart(2, '0')}s`
  return `${r}s`
}

/** 态势接口只认 `hours`（1..720，从现在往回）。预设键 → 小时数。 */
export function presetHours(preset: string): number {
  const ms = presetMs(preset) ?? 86_400_000
  return Math.min(720, Math.max(1, Math.round(ms / 3_600_000)))
}

/* 报告里的严重度是 Zabbix 0-5 档位的中文名（report_agg.SEVERITY_NAMES）；界面统一
   成产品的五档键（zabbix_client.SEVERITY_NAMES 同一张映射）。 */
const ZBX_SEVERITY_NAMES = ['未分类', '信息', '警告', '一般严重', '严重', '灾难']
const ZBX_TO_KEY = ['info', 'info', 'low', 'medium', 'high', 'critical']

export function zabbixSeverityKey(nameOrIndex: string | number): string {
  const i = typeof nameOrIndex === 'number' ? nameOrIndex : ZBX_SEVERITY_NAMES.indexOf(nameOrIndex)
  return ZBX_TO_KEY[i] ?? 'info'
}

/** 报告的 [0..5] 严重度数组折成五档并去掉零值（未分类和信息合成一档）。 */
export function foldZabbixSeverity(rows: Array<{ severity: string; count: number }>): Array<{ key: string; count: number }> {
  const acc = new Map<string, number>()
  rows.forEach((r, i) => {
    const key = zabbixSeverityKey(ZBX_SEVERITY_NAMES.includes(r.severity) ? r.severity : i)
    acc.set(key, (acc.get(key) ?? 0) + r.count)
  })
  return [...acc].filter(([, n]) => n > 0).map(([key, count]) => ({ key, count }))
}

/** 需要先看的：严重 + 灾难（产品档位 high + critical）。 */
export function urgentCount(rows: Array<{ key: string; count: number }> | undefined): number {
  return (rows ?? []).filter((b) => b.key === 'high' || b.key === 'critical').reduce((n, b) => n + b.count, 0)
}

/** 时间线横轴：窗口越长刻度越粗。 */
export function formatBucket(ts: string, bucketSeconds: number): string {
  const d = new Date(ts)
  if (Number.isNaN(d.getTime())) return ts
  const hh = String(d.getHours()).padStart(2, '0')
  const mm = String(d.getMinutes()).padStart(2, '0')
  if (bucketSeconds >= 86400) return `${d.getMonth() + 1}/${d.getDate()}`
  if (bucketSeconds >= 3600) return `${d.getMonth() + 1}/${d.getDate()} ${hh}:00`
  return `${hh}:${mm}`
}

/** 下载文本为文件（报告 .md）。 */
export function downloadText(text: string, filename: string, type = 'text/markdown;charset=utf-8'): void {
  const url = URL.createObjectURL(new Blob([text], { type }))
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}
