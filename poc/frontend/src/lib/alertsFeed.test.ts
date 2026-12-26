// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import { applyLive, buildDisplayItems, matchesFilters, pickInvestigateGroup, pickInvestigateGroupOrFallback, reduceAlertLoad, reduceRecentLoad, selectionAck, type Filters } from '@/lib/alertsFeed'
import type { RealtimeAlert } from '@/lib/api/alerts'

function alert(id: string, over: Partial<RealtimeAlert> = {}): RealtimeAlert {
  return {
    alert_id: id, eventid: id, triggerid: '11', rule_id: '11', rule_name: 'Interface Gi0/1: Link down',
    severity: 'high', zabbix_severity: 4, clock: 0, '@timestamp': '2026-10-05T10:00:00Z',
    host: 'sw-01', hostid: '1', subject_field: 'host', subject_value: 'sw-01', origin: 'poll',
    status: 'problem', resolved_at: null, summary: '', ingested_at: '2026-10-05T10:00:01Z', ...over,
  }
}

const NO_FILTER: Filters = { severity: '', rule: '', openOnly: false, timeRange: '' }

describe('buildDisplayItems', () => {
  const list = [alert('a'), alert('b'), alert('c', { hostid: '2', host: 'sw-02' }), alert('d')]

  it('collapses consecutive runs of the same trigger on the same host', () => {
    const items = buildDisplayItems(list, true, new Set())
    expect(items.map((i) => i.kind)).toEqual(['group', 'row', 'row'])
    expect(items[0]).toMatchObject({ kind: 'group', count: 2 })
  })

  it('expands a group into child rows and leaves ungrouped lists flat', () => {
    const head = buildDisplayItems(list, true, new Set())[0]
    const key = head.kind === 'group' ? head.groupKey : ''
    const items = buildDisplayItems(list, true, new Set([key]))
    expect(items.filter((i) => i.kind === 'row' && i.child)).toHaveLength(2)
    expect(buildDisplayItems(list, false, new Set())).toHaveLength(4)
  })
})

describe('matchesFilters', () => {
  it('applies severity, rule text, open-only and the time window', () => {
    const a = alert('a')
    expect(matchesFilters(a, NO_FILTER)).toBe(true)
    expect(matchesFilters(a, { ...NO_FILTER, severity: 'critical' })).toBe(false)
    expect(matchesFilters(a, { ...NO_FILTER, rule: 'link down' })).toBe(true)
    expect(matchesFilters(a, { ...NO_FILTER, rule: 'cpu' })).toBe(false)
    expect(matchesFilters(alert('r', { status: 'resolved' }), { ...NO_FILTER, openOnly: true })).toBe(false)
    expect(matchesFilters(a, NO_FILTER, '2026-10-05T10:00:00.500Z')).toBe(false)
    expect(matchesFilters(a, NO_FILTER, '2026-10-05T09:00:00.000Z', '2026-10-05T09:30:00.000Z')).toBe(false)
  })
})

describe('reduceAlertLoad', () => {
  it('clears the previous page when the reload fails, and keeps a real empty result', () => {
    const failed = reduceAlertLoad({ ok: false, message: 'down' })
    expect(failed).toEqual({ alerts: [], error: 'down' })
    const empty = reduceAlertLoad({ ok: true, alerts: [] })
    expect(empty).toEqual({ alerts: [], error: null })
    expect(reduceAlertLoad({ ok: true, alerts: [alert('a')] }).alerts.map((x) => x.alert_id)).toEqual(['a'])
  })
})

describe('selectionAck', () => {
  it('does not treat a selection whose rows have left the list as already acknowledged', () => {
    const rows = [alert('a'), alert('b', { acknowledged: true })]
    expect(selectionAck(rows, new Set(['a'])).action).toBe('send')
    expect(selectionAck(rows, new Set(['b']))).toEqual({ action: 'already' })
    expect(selectionAck([], new Set(['a']))).toEqual({ action: 'idle' })
    expect(selectionAck(rows, new Set(['gone']))).toEqual({ action: 'idle' })
  })
})

describe('reduceRecentLoad', () => {
  it('keeps the last screen when a refresh fails, and still accepts a real empty window', () => {
    const prev = [alert('a')]
    const failed = reduceRecentLoad(prev, { ok: false })
    expect(failed.failed).toBe(true)
    expect(failed.alerts).toBe(prev)
    expect(reduceRecentLoad(prev, { ok: true, alerts: [] })).toEqual({ alerts: [], failed: false })
  })
})

describe('applyLive', () => {
  it('prepends new alerts, replaces updates in place, drops ones that stop matching', () => {
    const list = [alert('a'), alert('b')]
    expect(applyLive(list, alert('c'), true).map((x) => x.alert_id)).toEqual(['c', 'a', 'b'])
    expect(applyLive(list, alert('c'), false)).toBe(list)
    const resolved = applyLive(list, alert('b', { status: 'resolved' }), true)
    expect(resolved.map((x) => x.alert_id)).toEqual(['a', 'b'])
    expect(resolved[1].status).toBe('resolved')
    expect(applyLive(list, alert('b', { status: 'resolved' }), false).map((x) => x.alert_id)).toEqual(['a'])
  })

  it('keeps an acknowledgement that arrives on an update', () => {
    const next = applyLive([alert('a')], alert('a', { acknowledged: true }), true)
    expect(next[0].acknowledged).toBe(true)
    expect(next).toHaveLength(1)
  })
})

// Found live: investigate used the host's first group, which can sit outside the
// whitelist (403) while another of its groups is allowed.
describe('pickInvestigateGroup', () => {
  it('skips groups that /api/indices does not allow', () => {
    expect(pickInvestigateGroup(['Templates', 'Network/Core'], ['Network/Core', 'Servers'])).toBe('Network/Core')
  })
  it('prefers the selected filter group when allowed', () => {
    expect(pickInvestigateGroup(['Network/Core', 'Servers'], ['Network/Core', 'Servers'], 'Servers')).toBe('Servers')
  })
  it('returns null when nothing is allowed or the host has no group', () => {
    expect(pickInvestigateGroup(['Templates'], ['Servers'])).toBeNull()
    expect(pickInvestigateGroup([], ['Servers'])).toBeNull()
  })
})

describe('pickInvestigateGroupOrFallback', () => {
  it('uses the host groups when known', () => {
    expect(pickInvestigateGroupOrFallback(['Templates', 'Servers'], ['Servers', 'Core'], 'Core')).toBe('Servers')
    expect(pickInvestigateGroupOrFallback([], ['Servers'], 'Servers')).toBeNull()
  })
  it('falls back to the selected page group when host groups are unknown', () => {
    expect(pickInvestigateGroupOrFallback(null, ['Servers', 'Core'], 'Core')).toBe('Core')
    expect(pickInvestigateGroupOrFallback(null, ['Servers'], 'Templates')).toBeNull()
    expect(pickInvestigateGroupOrFallback(null, ['Servers'])).toBeNull()
  })
})
