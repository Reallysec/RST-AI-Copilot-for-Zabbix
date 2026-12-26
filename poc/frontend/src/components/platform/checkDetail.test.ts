// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import type { PlatformCheck } from '@/lib/api/platform'
import { groupChecks, splitDetail } from './checkDetail'

const check = (id: string, verdict: PlatformCheck['verdict']): PlatformCheck => ({
  id, title: id, verdict, summary: '', detail: {}, advice: '',
})

describe('groupChecks', () => {
  it('puts fail before warn in to-do and keeps backend order otherwise', () => {
    const g = groupChecks([check('a', 'warn'), check('b', 'ok'), check('c', 'fail'), check('d', 'unknown'), check('e', 'warn')])
    expect(g.todo.map((c) => c.id)).toEqual(['c', 'a', 'e'])
    expect(g.ok.map((c) => c.id)).toEqual(['b'])
    expect(g.unknown.map((c) => c.id)).toEqual(['d'])
  })
})

describe('splitDetail', () => {
  it('separates scalars, row tables and nested leftovers', () => {
    const { scalars, tables, rest } = splitDetail({
      host: 'Zabbix server',
      newest_age_s: null,
      proxies: [{ name: 'p1', lastaccess_s: 12 }, { name: 'p2', lastaccess_s: 4000 }],
      unsupported: ['zabbix[vmware,buffer,pused]'],
      empty: [],
      nested: { a: { b: 1 } },
    })
    expect(scalars.map(([k]) => k)).toEqual(['host', 'newest_age_s'])
    expect(tables.map(([k]) => k)).toEqual(['proxies'])
    expect(Object.keys(rest)).toEqual(['unsupported', 'nested'])
  })
})
