// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { RealtimeAlert } from '@/lib/api/alerts'
import { uiLocale } from '@/lib/i18n'

/* 实时告警页背后的纯逻辑（分组、实时推送过滤）。放在页面外面是为了不用 DOM 就能测：
 * 页面管数据流（SSE、翻页、refs），这里管判定。 */

export interface Filters {
  severity: string
  rule: string // 已防抖
  /** 只看未恢复（status=problem）。 */
  openOnly: boolean
  /** 序列化的时间范围：'' | '5m' | … | 'custom:<since>..<until>'（见 time-range-picker） */
  timeRange: string
  /** 主机组（服务端过滤，含实时流）；'' = 全部。老的已存视图里没有这一项。 */
  group?: string
}

/* 虚拟列表遍历的扁平条目。'group' 是连续同触发器、同设备的一串（head = 最新一条）；
 * 展开后成员作为 child 'row' 紧跟其后 —— 展开只是多几条扁平条目。 */
export type DisplayItem =
  | { id: string; kind: 'group'; groupKey: string; head: RealtimeAlert; count: number; expanded: boolean }
  | { id: string; kind: 'row'; alert: RealtimeAlert; child: boolean }

export function groupKeyOf(a: RealtimeAlert): string {
  return `${a.rule_id || a.rule_name}|${a.hostid || a.host}`
}

export function buildDisplayItems(
  alerts: RealtimeAlert[],
  grouped: boolean,
  expanded: Set<string>,
): DisplayItem[] {
  if (!grouped) return alerts.map((a) => ({ id: a.alert_id, kind: 'row', alert: a, child: false }))
  const out: DisplayItem[] = []
  let i = 0
  while (i < alerts.length) {
    const key = groupKeyOf(alerts[i])
    let j = i + 1
    while (j < alerts.length && groupKeyOf(alerts[j]) === key) j++
    const run = alerts.slice(i, j)
    if (run.length === 1) {
      out.push({ id: run[0].alert_id, kind: 'row', alert: run[0], child: false })
    } else {
      const expKey = key + ':' + run[0].alert_id
      const isExp = expanded.has(expKey)
      out.push({ id: 'g:' + run[0].alert_id, kind: 'group', groupKey: expKey, head: run[0], count: run.length, expanded: isExp })
      if (isExp) for (const m of run) out.push({ id: 'm:' + m.alert_id, kind: 'row', alert: m, child: true })
    }
    i = j
  }
  return out
}

/** SSE 推来的告警是否落在当前筛选里 —— 和服务端筛选同一套口径。 */
export function matchesFilters(a: RealtimeAlert, f: Filters, sinceIso?: string, untilIso?: string): boolean {
  if (f.severity && a.severity !== f.severity) return false
  if (f.openOnly && a.status !== 'problem') return false
  if (f.rule) {
    const q = f.rule.toLowerCase()
    if (!`${a.rule_name} ${a.rule_id}`.toLowerCase().includes(q)) return false
  }
  // 用时间戳比较而不是字符串：后端的 @timestamp 带 Z，since 可能来自 toISOString。
  const ts = Date.parse(a['@timestamp'])
  if (sinceIso && ts < Date.parse(sinceIso)) return false
  // 自定义区间有上界：在看一段历史时，新来的实时告警不该插进这一屏。
  if (untilIso && ts > Date.parse(untilIso)) return false
  return true
}

/**
 * 把一条 SSE 消息合进列表。同一 alert_id 再来一次是「状态变了」（恢复消息把它
 * 标成 resolved）—— 原地替换，不重复插入；变了之后不再符合筛选（例如「只看未恢复」）
 * 就从列表里拿掉。`keep` = 这条现在是否符合筛选。
 */
export function applyLive(list: RealtimeAlert[], a: RealtimeAlert, keep: boolean): RealtimeAlert[] {
  const idx = list.findIndex((x) => x.alert_id === a.alert_id)
  if (idx === -1) return keep ? [a, ...list] : list
  if (!keep) return list.filter((_, i) => i !== idx)
  const next = list.slice()
  next[idx] = { ...list[idx], ...a }
  return next
}

/**
 * 筛选一变就整页重取。失败时必须丢掉上一屏：那一屏是另一个筛选的结果，
 * 留着会让人确认错故障。`ok: false` 和「成功但一条都没有」不是同一件事。
 */
export function reduceAlertLoad(
  result: { ok: true; alerts: RealtimeAlert[] } | { ok: false; message: string },
): { alerts: RealtimeAlert[]; error: string | null } {
  if (!result.ok) return { alerts: [], error: result.message }
  return { alerts: result.alerts, error: null }
}

/**
 * 确认条上勾中的故障，对照此刻还在列表里的行。
 * 列表被失败的重取清空后，勾选还在，但一行都对不上 —— 这不是「都已经确认过了」，
 * 不能清掉选择并假装已经写进 Zabbix。
 */
export function selectionAck(
  alerts: RealtimeAlert[],
  picked: ReadonlySet<string>,
): { action: 'idle' } | { action: 'already' } | { action: 'send'; alerts: RealtimeAlert[] } {
  const chosen = alerts.filter((a) => picked.has(a.alert_id))
  if (chosen.length === 0) return { action: 'idle' }
  const pending = chosen.filter((a) => !a.acknowledged)
  if (pending.length === 0) return { action: 'already' }
  return { action: 'send', alerts: pending }
}

/**
 * 态势页的「最新告警」。刷新失败时保留上一屏，并单独标失败。
 * 清空会和「这段时间没有故障」长得一样，值班的人会当成已经太平。
 */
export function reduceRecentLoad(
  prev: RealtimeAlert[],
  result: { ok: true; alerts: RealtimeAlert[] } | { ok: false },
): { alerts: RealtimeAlert[]; failed: boolean } {
  if (!result.ok) return { alerts: prev, failed: true }
  return { alerts: result.alerts, failed: false }
}

export function formatTs(s?: string | null): string {
  if (!s) return '—'
  const d = new Date(s)
  return Number.isNaN(d.getTime()) ? s : d.toLocaleString(uiLocale())
}

/**
 * 「深入调查」用哪个主机组：告警主机所在的组里，挑 /api/indices 允许的那个（白名单
 * 外的组后端会 403）。当前筛选的组优先；一个都不允许时返回 null，由调用方提示。
 */
export function pickInvestigateGroup(hostGroups: string[], allowed: string[], preferred?: string): string | null {
  const ok = new Set(allowed)
  if (preferred && hostGroups.includes(preferred) && ok.has(preferred)) return preferred
  return hostGroups.find((g) => ok.has(g)) ?? null
}

/**
 * 同上，但主机组可能还不知道：`hostGroups === null` 表示主机上下文没取到（富化失败）。
 * 这时退到页面当前选中的组（它本来就在允许列表里），而不是说「没有主机组」。
 */
export function pickInvestigateGroupOrFallback(
  hostGroups: string[] | null,
  allowed: string[],
  preferred?: string,
): string | null {
  if (hostGroups) return pickInvestigateGroup(hostGroups, allowed, preferred)
  return preferred && allowed.includes(preferred) ? preferred : null
}
