// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import type { BaselineRunSummary } from '@/lib/api/baseline'
import { defaultParams, parseParams } from './ruleDraft'
import { trendPoints, verdictSlices } from './verdictStyle'

const run = (started_at: string, score: number | null, extra: Partial<BaselineRunSummary> = {}): BaselineRunSummary => ({
  run_id: started_at, trigger: 'manual', rule_count: 1, host_count: 1,
  pass: 0, fail: 0, error: 0, manual_review: 0, score, started_at, finished_at: started_at, ...extra,
})

describe('trendPoints', () => {
  it('sorts oldest first and drops unscored runs instead of plotting 0', () => {
    const pts = trendPoints([
      run('2026-10-05T08:00:00+00:00', 90),
      run('2026-10-03T08:00:00+00:00', null),
      run('2026-10-04T08:00:00+00:00', 70.5),
    ])
    expect(pts).toEqual([
      { period: '10-04 08:00', value: 70.5 },
      { period: '10-05 08:00', value: 90 },
    ])
  })
})

describe('verdictSlices', () => {
  it('keeps only non-zero verdicts', () => {
    const s = verdictSlices(run('x', 50, { pass: 3, fail: 3, manual_review: 0, error: 1 }))
    expect(s.map((x) => [x.key, x.count])).toEqual([['pass', 3], ['fail', 3], ['error', 1]])
  })
})

describe('rule params', () => {
  it('prefills params per check and returns a fresh copy', () => {
    const a = defaultParams('no_data')
    expect(a).toEqual({ hours: 6 })
    a.hours = 1
    expect(defaultParams('no_data')).toEqual({ hours: 6 })
    expect(defaultParams('made_up')).toEqual({})
  })

  it('accepts only JSON objects', () => {
    expect(parseParams('{"days": 3}')).toEqual({ days: 3 })
    expect(parseParams('')).toEqual({})
    expect(parseParams('[1]')).toBeNull()
    expect(parseParams('3')).toBeNull()
    expect(parseParams('{bad')).toBeNull()
  })
})
