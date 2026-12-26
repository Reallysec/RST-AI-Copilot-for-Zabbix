// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import type { TriageCluster } from '@/lib/api/triage'
import { clampInt, clustersToCsv, investigateGroupFor, normalizeSev, sevCounts, toDate } from './triageView'

const base: TriageCluster = {
  cluster_id: 'c1', rule_id: 'Interface down', subject_field: '_host', subject_value: 'core-sw-01',
  count: 3, alert_ids: ['1'], first_seen: '1714471200', last_seen: '1714471260',
  severity: 'high', priority_rank: 1, recommendation: 'check uplink', is_likely_fp: false,
  fp_reason: '', attack_intent: 'Link down',
}

describe('toDate', () => {
  it('reads Zabbix epoch seconds as number or numeric string', () => {
    expect(toDate(1714471200)?.toISOString()).toBe('2024-04-30T10:00:00.000Z')
    expect(toDate('1714471200')?.toISOString()).toBe('2024-04-30T10:00:00.000Z')
  })
  it('reads ISO and epoch ms', () => {
    expect(toDate('2024-04-30T10:00:00Z')?.getTime()).toBe(1714471200000)
    expect(toDate(1714471200000)?.getTime()).toBe(1714471200000)
  })
  it('returns null for empty / zero / junk', () => {
    expect(toDate(null)).toBeNull()
    expect(toDate('')).toBeNull()
    expect(toDate(0)).toBeNull()
    expect(toDate('not a date')).toBeNull()
  })
})

describe('normalizeSev / sevCounts / clampInt', () => {
  it('maps unknown severities to info', () => {
    expect(normalizeSev('HIGH')).toBe('high')
    expect(normalizeSev('disaster')).toBe('info')
    expect(sevCounts([{ severity: 'high' }, { severity: 'x' }, { severity: 'high' }])).toEqual({
      critical: 0, high: 2, medium: 0, low: 0, info: 1,
    })
  })
  it('clamps and falls back', () => {
    expect(clampInt('500', 1, 100, 50)).toBe(100)
    expect(clampInt('0', 1, 100, 50)).toBe(1)
    expect(clampInt('abc', 1, 100, 50)).toBe(50)
  })
})

describe('clustersToCsv', () => {
  it('writes root-cause columns and the disposition', () => {
    const csv = clustersToCsv(
      [{ ...base, is_root_cause: true, symptom_hosts: 4 }],
      { c1: 'escalated' },
    )
    const [head, row] = csv.replace('﻿', '').trim().split('\n')
    expect(head.split(',')).toContain('root_cause')
    expect(row).toContain('escalated')
    expect(row).toContain('true,4')
    expect(row).toContain('2024-04-30T10:00:00.000Z')
  })
  it('defuses spreadsheet formulas in device / model text', () => {
    const csv = clustersToCsv([{ ...base, subject_value: '=HYPERLINK("x")' }], {})
    expect(csv).toContain(`"'=HYPERLINK(""x"")"`)
  })
})

describe('investigateGroupFor', () => {
  const inc = (root: string[], collapsed: string[], groups: string[]) => ({
    root_cluster_ids: root, collapsed_cluster_ids: collapsed,
    blast_radius: { hosts: 1, host_groups: groups, at_risk_neighbours: [] },
  })
  it('prefers the group the run used', () => {
    expect(investigateGroupFor({ cluster_id: 'c1' }, ' Network/Core ', [inc(['c1'], [], ['Other'])])).toBe('Network/Core')
  })
  it('falls back to the storm the cluster belongs to', () => {
    expect(investigateGroupFor({ cluster_id: 'c2' }, '', [inc(['c1'], ['c2'], ['', 'Servers'])])).toBe('Servers')
  })
  it('returns null instead of an empty group', () => {
    expect(investigateGroupFor({ cluster_id: 'c3' }, '', [inc(['c1'], [], ['Servers'])])).toBeNull()
    expect(investigateGroupFor({ cluster_id: 'c3' }, null)).toBeNull()
  })
})
