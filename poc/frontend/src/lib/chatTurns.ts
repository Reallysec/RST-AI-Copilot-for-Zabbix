// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * 智能查询页的纯逻辑：一轮问答的状态、会话列表/回放的映射、时间选择器到请求体、
 * 时序结果到图表数据。全部无副作用，单测见 chatTurns.test.ts。
 */

import type { ExecuteResponse } from '@/lib/api'
import type { ConversationSummary, ConversationTurn } from '@/lib/api/chat'
import type { StreamDoneEvent } from '@/lib/streamingClient'
import type { TimeRange } from '@/lib/timeRangePicker'

export type Phase = 'generating' | 'executing' | 'done' | 'error'

export interface Turn {
  id: string
  question: string
  /** 主机组。 */
  index: string
  phase: Phase
  /** 生成中模型吐出来的原文。 */
  streamText: string | null
  startedAt: number
  writingAt: number | null
  runningAt: number | null
  thinking: string
  gen: StreamDoneEvent | null
  promptVersion: string | null
  result: ExecuteResponse | null
  error: string | null
  /** 只有真的执行失败才值得把报错喂回模型重修。 */
  errorSource: 'generate' | 'execute' | null
  /** 从历史 / 会话回放，没花 LLM 调用。 */
  cached: boolean
  dslEdited: boolean
  feedbackSent: 'up' | 'down' | null
  showNegFeedback: boolean
  feedbackError: string | null
  linkLoading: boolean
  linkError: string | null
}

export function newTurn(id: string, question: string, index: string, phase: Phase, now = Date.now()): Turn {
  return {
    id,
    question,
    index,
    phase,
    streamText: phase === 'generating' ? '' : null,
    startedAt: now,
    writingAt: null,
    runningAt: null,
    thinking: '',
    gen: null,
    promptVersion: null,
    result: null,
    error: null,
    errorSource: null,
    cached: false,
    dslEdited: false,
    feedbackSent: null,
    showNegFeedback: false,
    feedbackError: null,
    linkLoading: false,
    linkError: null,
  }
}

export function cachedGen(dsl: Record<string, unknown>, explanation = '', confidence: StreamDoneEvent['confidence'] = 'medium'): StreamDoneEvent {
  return { type: 'done', dsl, explanation, confidence }
}

/** hits.total 两种形状都认；没有就数 hits。 */
export function countHits(r: ExecuteResponse): number {
  const t = r.hits?.total
  if (typeof t === 'number') return t
  if (t && typeof t === 'object' && typeof t.value === 'number') return t.value
  return r.hits?.hits?.length ?? 0
}

/*
 * 时间选择器 → 请求体。「自动」（kind 'all'，用户没碰过它）什么都不传：模型自己
 * 在调用里写的 time_from / time_till 原样生效（backend/time_window.py 只在收到
 * 窗口时改写）。明确选了才覆盖。
 *
 * generate 只认 prompts._RANGE_LABELS 那几个 token，用来在提示词里告诉模型「时间窗
 * 由网关注入」；自定义区间不给 token，执行时照样按 since/until 覆盖。
 */
const PROMPT_TOKENS = new Set(['1h', '6h', '12h', '24h', '1d', '7d', '30d'])

export function generateWindow(range: TimeRange): { time_range?: string } {
  if (range.kind === 'preset' && PROMPT_TOKENS.has(range.preset)) return { time_range: range.preset }
  return {}
}

export type WindowNote =
  | { kind: 'ignored' }
  | { kind: 'question' | 'selector'; mode: string; from: number | null; till: number | null }

/** 结果上那枚 chip 该说什么：实际用的是哪段时间、来自问题还是选择器。null = 没有时间条件。 */
export function windowNote(r: ExecuteResponse): WindowNote | null {
  if (r._time_range_ignored) return { kind: 'ignored' }
  const w = r._time_window
  if (!w?.mode) return null
  const from = w.time_from ?? null
  const till = w.time_till ?? null
  if (w.mode === 'question') return { kind: 'question', mode: w.mode, from, till }
  if (w.mode === 'added' || w.mode === 'replaced') return { kind: 'selector', mode: w.mode, from, till }
  return null
}

export type WindowSpan =
  | { kind: 'recent'; unit: 'minutes' | 'hours' | 'days'; n: number }
  | { kind: 'range'; from: number | null; till: number | null }

/**
 * 时间窗 → 「最近 7 天」或一段起止。截止时间没给、或离现在不到 5 分钟，就按「最近 N」说；
 * 整天数（误差 1 小时内）说天，满 1 小时说小时，否则说分钟。
 */
export function windowSpan(from: number | null, till: number | null, nowSec: number): WindowSpan {
  const endsNow = till == null || Math.abs(nowSec - till) < 300
  if (from != null && endsNow) {
    const secs = Math.max(60, (till ?? nowSec) - from)
    const days = Math.round(secs / 86400)
    if (days >= 1 && Math.abs(secs - days * 86400) <= 3600) return { kind: 'recent', unit: 'days', n: days }
    if (secs >= 3600) return { kind: 'recent', unit: 'hours', n: Math.round(secs / 3600) }
    return { kind: 'recent', unit: 'minutes', n: Math.round(secs / 60) }
  }
  return { kind: 'range', from, till }
}

/** 会话列表 → 线程切换器。0 轮的空壳（生成失败时后端先建了会话）不列。 */
export function threadsFrom(
  list: ConversationSummary[],
  now: number,
  label: (lastAtMs: number) => string,
  untitled: string,
  turnsLabel: (n: number) => string,
) {
  const dayAgo = now - 24 * 3600 * 1000
  return list
    .filter((c) => c.turn_count > 0)
    .map((c) => ({
      id: c.id,
      title: c.first_question?.slice(0, 60) || untitled,
      updatedLabel: label(c.last_at * 1000),
      recency: c.last_at * 1000 >= dayAgo ? ('today' as const) : ('earlier' as const),
      turnsLabel: c.turn_count > 1 ? turnsLabel(c.turn_count) : undefined,
    }))
}

/** 打开一个旧会话：轮次按服务端存下的调用回放，不重新执行（点「运行」才跑）。 */
export function replayTurns(convId: string, turns: ConversationTurn[], fallbackIndex: string, noQuery: string): Turn[] {
  return turns.map((t, i) => {
    const base = newTurn(`${convId}_${i}`, t.question, t.index || fallbackIndex, t.dsl ? 'done' : 'error')
    return t.dsl
      ? { ...base, cached: true, gen: cachedGen(t.dsl, t.explanation ?? '') }
      : { ...base, cached: true, error: noQuery, errorSource: 'generate' as const }
  })
}

export function relTime(ts: number, now: number, t: (k: 'justNow' | 'minAgo' | 'hourAgo' | 'dayAgo', v?: Record<string, number>) => string): string {
  const d = now - ts
  if (d < 60_000) return t('justNow')
  if (d < 3_600_000) return t('minAgo', { n: Math.floor(d / 60_000) })
  if (d < 86_400_000) return t('hourAgo', { n: Math.floor(d / 3_600_000) })
  if (d < 7 * 86_400_000) return t('dayAgo', { n: Math.floor(d / 86_400_000) })
  return new Date(ts).toISOString().slice(0, 10)
}

export function csvFilename(index: string, now: Date): string {
  const ts = now.toISOString().replace(/[:.]/g, '-').slice(0, 19)
  return `${(index || 'query').replace(/[\\/<>:"|?*]+/g, '_')}-${ts}.csv`
}

/*
 * history.get / trend.get → 图表数据。一行一个时间点，一列一个监控项
 * （recharts 的宽表形状）。history 行带 value，trend 行带 value_avg。
 * 少于两个点不画 —— 一个点连不成线，表格已经说清楚了。
 */
export interface TrendData {
  rows: Array<Record<string, number>>
  series: { key: string; label: string }[]
}

export function toTrendData(r: ExecuteResponse): TrendData | null {
  const method = r._zabbix?.method
  if (method !== 'history.get' && method !== 'trend.get') return null
  const isTrend = method === 'trend.get'
  const meta = r._zabbix?.items ?? {}
  const byClock = new Map<number, Record<string, number>>()
  const keys: string[] = []
  for (const h of r.hits?.hits ?? []) {
    const s = h._source ?? {}
    const clock = Number(s.clock)
    const value = Number(isTrend ? s.value_avg : s.value)
    if (!Number.isFinite(clock) || !Number.isFinite(value)) continue
    const key = `i${String(s.itemid ?? 'value')}`
    if (!keys.includes(key)) keys.push(key)
    const row = byClock.get(clock) ?? { clock }
    row[key] = value
    byClock.set(clock, row)
  }
  if (byClock.size < 2) return null
  return {
    rows: [...byClock.values()].sort((a, b) => a.clock - b.clock),
    series: keys.slice(0, 5).map((key) => {
      const m = meta[key.slice(1)]
      const base = m?.key || m?.name || key.slice(1)
      return { key, label: m?.host ? `${m.host} · ${base}` : base }
    }),
  }
}
