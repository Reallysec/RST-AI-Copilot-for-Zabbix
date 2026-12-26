// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import {
  countHits, csvFilename, generateWindow, newTurn, relTime, replayTurns, threadsFrom, toTrendData, windowNote, windowSpan,
} from './chatTurns'

describe('time picker → request', () => {
  it('auto (all) sends nothing so the model window stands', () => {
    expect(generateWindow({ kind: 'all' })).toEqual({})
  })
  it('only prompt-known presets become a time_range token', () => {
    expect(generateWindow({ kind: 'preset', preset: '24h' })).toEqual({ time_range: '24h' })
    expect(generateWindow({ kind: 'preset', preset: '15m' })).toEqual({})
    expect(generateWindow({ kind: 'custom', since: '2026-01-01T00:00:00Z' })).toEqual({})
  })
})

describe('windowNote', () => {
  it('reads the gateway envelope', () => {
    expect(windowNote({})).toBeNull()
    expect(windowNote({ _time_range_ignored: true })).toEqual({ kind: 'ignored' })
    expect(windowNote({ _time_window: { mode: 'replaced', time_from: 1, time_till: 2 } }))
      .toEqual({ kind: 'selector', mode: 'replaced', from: 1, till: 2 })
    expect(windowNote({ _time_window: { mode: 'question', time_from: 5 } }))
      .toEqual({ kind: 'question', mode: 'question', from: 5, till: null })
  })
})

describe('windowSpan', () => {
  const now = 1_000_000
  it('says "last N" for windows ending now', () => {
    expect(windowSpan(now - 7 * 86400, null, now)).toEqual({ kind: 'recent', unit: 'days', n: 7 })
    expect(windowSpan(now - 3600, now, now)).toEqual({ kind: 'recent', unit: 'hours', n: 1 })
    expect(windowSpan(now - 900, null, now)).toEqual({ kind: 'recent', unit: 'minutes', n: 15 })
  })
  it('gives a range for a past window', () => {
    expect(windowSpan(100, 200, now)).toEqual({ kind: 'range', from: 100, till: 200 })
  })
})

describe('countHits', () => {
  it('handles both total shapes and falls back to rows', () => {
    expect(countHits({ hits: { total: 7 } })).toBe(7)
    expect(countHits({ hits: { total: { value: 3 } } })).toBe(3)
    expect(countHits({ hits: { hits: [{}, {}] } })).toBe(2)
  })
})

describe('threadsFrom', () => {
  const now = 1_000_000_000_000
  it('drops empty shells, buckets by recency, labels turn counts', () => {
    const out = threadsFrom(
      [
        { id: 'a', created_at: 0, last_at: now / 1000 - 60, turn_count: 3, first_question: 'CPU 最高的主机' },
        { id: 'b', created_at: 0, last_at: now / 1000 - 3 * 86400, turn_count: 1, first_question: null },
        { id: 'c', created_at: 0, last_at: now / 1000, turn_count: 0, first_question: null },
      ],
      now,
      () => 'x',
      '(empty)',
      (n) => `${n} turns`,
    )
    expect(out.map((t) => t.id)).toEqual(['a', 'b'])
    expect(out[0]).toMatchObject({ recency: 'today', turnsLabel: '3 turns' })
    expect(out[1]).toMatchObject({ recency: 'earlier', title: '(empty)', turnsLabel: undefined })
  })
})

describe('replayTurns', () => {
  it('replays stored calls without results and keeps the turn host group', () => {
    const out = replayTurns(
      'c1',
      [
        { question: 'q1', index: 'Routers', dsl: { method: 'problem.get', params: {} } },
        { question: 'q2', dsl: null },
      ],
      'Switches',
      'no query',
    )
    expect(out[0]).toMatchObject({ id: 'c1_0', index: 'Routers', phase: 'done', cached: true, result: null })
    expect(out[0].gen?.dsl).toEqual({ method: 'problem.get', params: {} })
    expect(out[1]).toMatchObject({ index: 'Switches', phase: 'error', error: 'no query' })
  })
})

describe('toTrendData', () => {
  it('pivots history rows by clock and labels items', () => {
    const d = toTrendData({
      _zabbix: { method: 'history.get', items: { '9': { key: 'icmppingsec', host: 'r1' } } },
      hits: {
        hits: [
          { _source: { itemid: '9', clock: '20', value: '2' } },
          { _source: { itemid: '9', clock: '10', value: '1' } },
          { _source: { itemid: '8', clock: '10', value: '5' } },
        ],
      },
    })
    expect(d?.rows).toEqual([{ clock: 10, i9: 1, i8: 5 }, { clock: 20, i9: 2 }])
    expect(d?.series).toEqual([{ key: 'i9', label: 'r1 · icmppingsec' }, { key: 'i8', label: '8' }])
  })
  it('reads value_avg for trends and skips non time-series / single points', () => {
    expect(toTrendData({ _zabbix: { method: 'problem.get' }, hits: { hits: [] } })).toBeNull()
    expect(
      toTrendData({ _zabbix: { method: 'trend.get' }, hits: { hits: [{ _source: { clock: 1, value_avg: 1 } }] } }),
    ).toBeNull()
  })
})

describe('misc', () => {
  it('newTurn starts streaming only when generating', () => {
    expect(newTurn('1', 'q', 'g', 'generating').streamText).toBe('')
    expect(newTurn('1', 'q', 'g', 'executing').streamText).toBeNull()
  })
  it('relTime and csvFilename', () => {
    const t = (k: string, v?: Record<string, number>) => `${k}${v?.n ?? ''}`
    expect(relTime(1000, 1000 + 5 * 60_000, t)).toBe('minAgo5')
    expect(csvFilename('a/b', new Date('2026-10-05T01:02:03.000Z'))).toBe('a_b-2026-10-05T01-02-03.csv')
  })
})
