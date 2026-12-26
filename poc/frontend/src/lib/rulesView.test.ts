// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import { confidenceTone, parseRulesSearch, safeFileName } from './rulesView'

describe('parseRulesSearch', () => {
  it('keeps known keys and trims them', () => {
    expect(parseRulesSearch({ tab: 'item-key', q: '  接口入流量 ', index: 'Network', host: 'sw1', x: 1 }))
      .toEqual({ tab: 'item-key', q: '接口入流量', index: 'Network', host: 'sw1' })
  })
  it('drops unknown tabs and non-strings', () => {
    expect(parseRulesSearch({ tab: 'nope', q: 42, index: '' })).toEqual({})
  })
})

describe('confidenceTone / safeFileName', () => {
  it('maps confidence', () => {
    expect(confidenceTone('high')).toBe('sev-info')
    expect(confidenceTone('medium')).toBe('gray')
    expect(confidenceTone(undefined)).toBe('sev-medium')
  })
  it('sanitises file names', () => {
    expect(safeFileName('CPU > 90% on a/b', 'trigger')).toBe('CPU _ 90% on a_b')
    expect(safeFileName('', 'trigger')).toBe('trigger')
  })
})
