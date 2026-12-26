// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import {
  foldZabbixSeverity,
  formatBps,
  formatDuration,
  presetHours,
  urgentCount,
  zabbixSeverityKey,
} from '@/lib/netFormat'

describe('netFormat', () => {
  it('formats bandwidth in decimal units', () => {
    expect(formatBps(0)).toBe('0 bps')
    expect(formatBps(950)).toBe('950 bps')
    expect(formatBps(1_250_000)).toBe('1.25 Mbps')
    expect(formatBps(10_000_000_000)).toBe('10.0 Gbps')
    expect(formatBps(null)).toBe('—')
  })

  it('formats durations coarse-to-fine', () => {
    expect(formatDuration(45)).toBe('45s')
    expect(formatDuration(200)).toBe('3m 20s')
    expect(formatDuration(7500)).toBe('2h 05m')
    expect(formatDuration(100_000)).toBe('1d 3h')
    expect(formatDuration(null)).toBe('—')
    expect(formatDuration(-1)).toBe('—')
  })

  it('maps presets to the posture hours window, clamped to 1..720', () => {
    expect(presetHours('1h')).toBe(1)
    expect(presetHours('7d')).toBe(168)
    expect(presetHours('15m')).toBe(1)
    expect(presetHours('90d')).toBe(720)
    expect(presetHours('bogus')).toBe(24)
  })

  it('maps Zabbix severity names and folds the 0..5 report array', () => {
    expect(zabbixSeverityKey('灾难')).toBe('critical')
    expect(zabbixSeverityKey('警告')).toBe('low')
    expect(zabbixSeverityKey(3)).toBe('medium')
    const rows = ['未分类', '信息', '警告', '一般严重', '严重', '灾难'].map((severity, i) => ({ severity, count: i === 2 ? 0 : 1 }))
    expect(foldZabbixSeverity(rows)).toEqual([
      { key: 'info', count: 2 },
      { key: 'medium', count: 1 },
      { key: 'high', count: 1 },
      { key: 'critical', count: 1 },
    ])
    expect(urgentCount(foldZabbixSeverity(rows))).toBe(2)
  })
})
