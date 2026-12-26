// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import { formatTs } from '@/lib/alertsFeed'
import { getLang, interpolate, setLang, uiLocale } from '@/lib/i18n'
import { postureCopy } from '@/locales/posture'

// Found live: posture said "fired 1 times".
describe('interpolate plural forms', () => {
  it('picks the singular for 1 and the plural otherwise', () => {
    const tpl = postureCopy.en.noisyMeta ?? ''
    expect(interpolate(tpl, { host: 'sw1', n: 1 })).toBe('sw1 · fired 1 time')
    expect(interpolate(tpl, { host: 'sw1', n: 3 })).toBe('sw1 · fired 3 times')
    expect(interpolate(tpl, { host: 'sw1', n: 0 })).toBe('sw1 · fired 0 times')
  })
  it('reads counts already formatted with toLocaleString', () => {
    expect(interpolate('{n} {n|host|hosts}', { n: '1,234' })).toBe('1,234 hosts')
    expect(interpolate('{n} {n|host|hosts}', { n: '1' })).toBe('1 host')
  })
  it('leaves the plural placeholder when the variable is missing', () => {
    expect(interpolate('{n|host|hosts}', {})).toBe('{n|host|hosts}')
  })
})

// 日期、数字跟界面语言走，不跟浏览器语言：中文界面配英文浏览器时原来会出英文日期。
describe('uiLocale', () => {
  it('follows the UI language, and dates format with it', () => {
    const before = getLang()
    const ts = '2026-12-04T09:05:00Z'
    try {
      setLang('en')
      expect(uiLocale()).toBe('en-US')
      expect(formatTs(ts)).toMatch(/ (AM|PM)$/)
      setLang('zh')
      expect(uiLocale()).toBe('zh-CN')
      expect(formatTs(ts)).toMatch(/^2026\/12\/4/)
    } finally {
      setLang(before)
    }
  })
})
