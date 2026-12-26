// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import { auditCsv } from './auditCsv'
import { toMs } from './timeAgo'

describe('auditCsv', () => {
  it('writes a header and flattens the user to its name', () => {
    const csv = auditCsv([
      { '@timestamp': '2026-10-05T10:00:00Z', action: 'login', outcome: 'success', user: { username: 'alice' } },
    ])
    expect(csv.split('\n')).toEqual([
      '@timestamp,action,outcome,user,host_group,duration_ms,error,source_ip',
      '2026-10-05T10:00:00Z,login,success,alice,,,,',
    ])
  })

  it('quotes separators and neutralises spreadsheet formulas', () => {
    const csv = auditCsv([{ action: 'execute', outcome: 'fail', error: '=HYPERLINK("x"), boom', index: 'Core, WAN' }])
    const row = csv.split('\n')[1]
    expect(row).toContain(`"'=HYPERLINK(""x""), boom"`)
    expect(row).toContain('"Core, WAN"')
  })
})

describe('toMs', () => {
  it('normalises epoch seconds, epoch ms and ISO strings', () => {
    expect(toMs(1_789_233_720.9)).toBe(1_789_233_720_900)
    expect(toMs(1_789_233_720_900)).toBe(1_789_233_720_900)
    expect(toMs('2026-10-05T00:00:00Z')).toBe(Date.parse('2026-10-05T00:00:00Z'))
    expect(toMs(null)).toBeNull()
    expect(toMs(0)).toBeNull()
    expect(toMs('nope')).toBeNull()
  })
})
