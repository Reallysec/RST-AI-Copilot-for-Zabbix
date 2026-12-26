// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import { fmtDuration, secondsLeft, tagText } from './maintenanceView'

describe('fmtDuration', () => {
  it('formats minutes into the two largest units', () => {
    expect(fmtDuration(90)).toBe('1h 30m')
    expect(fmtDuration(60)).toBe('1h')
    expect(fmtDuration(1500)).toBe('1d 1h')
    expect(fmtDuration(1441)).toBe('1d 1m')
    expect(fmtDuration(0)).toBe('0m')
  })
})

describe('tagText', () => {
  it('uses = for equals and ~ for contains', () => {
    expect(tagText({ tag: 'service', operator: 0, value: 'core' })).toBe('service=core')
    expect(tagText({ tag: 'service', operator: '2', value: 'core' })).toBe('service~core')
    expect(tagText({ tag: 'scope' })).toBe('scope')
  })
})

describe('secondsLeft', () => {
  it('counts down to the token expiry and floors at 0', () => {
    const now = Date.parse('2026-10-05T10:00:00+08:00')
    expect(secondsLeft('2026-10-05T10:10:00+08:00', now)).toBe(600)
    expect(secondsLeft('2026-10-05T09:00:00+08:00', now)).toBe(0)
    expect(secondsLeft(null, now)).toBe(0)
    expect(secondsLeft('junk', now)).toBe(0)
  })
})
