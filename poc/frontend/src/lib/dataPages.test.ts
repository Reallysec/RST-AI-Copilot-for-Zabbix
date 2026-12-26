// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import type { InspectionChannel, InspectionCheck, InspectionConfig } from '@/lib/api'
import type { FieldDictField } from '@/lib/api/fieldDict'
import {
  bucketOf, cardinalityPct, computeOverview, filterFields, formatSampleValue,
} from '@/lib/fieldDict'
import {
  cronValid, isDirty, isTaskSaved, notifyOptions, reportFilename, toggleIn, validateCheck,
} from '@/lib/inspection'
import { formatRelativeOrIso, isEmbedNotConfigured, newestIndexedAt, scoreVariant } from '@/lib/kb'

const f = (name: string, type: string, extra: Partial<FieldDictField> = {}): FieldDictField => ({
  name, type, cardinality_approx: null, samples: [], ...extra,
})

describe('field dictionary', () => {
  it('buckets Zabbix value types', () => {
    expect(bucketOf('float')).toBe('numeric')
    expect(bucketOf('unsigned')).toBe('numeric')
    expect(bucketOf('character')).toBe('character')
    expect(bucketOf('text')).toBe('text')
    expect(bucketOf('log')).toBe('log')
    expect(bucketOf('binary')).toBe('other')
  })

  it('filters by key, item name and bucket', () => {
    const fields = [
      f('system.cpu.util', 'float', { item_name: 'CPU utilization' }),
      f('net.if.in[eth0]', 'unsigned', { item_name: 'Interface eth0: inbound' }),
      f('agent.version', 'character'),
    ]
    expect(filterFields(fields, 'cpu', 'all').map((x) => x.name)).toEqual(['system.cpu.util'])
    expect(filterFields(fields, 'inbound', 'all').map((x) => x.name)).toEqual(['net.if.in[eth0]'])
    expect(filterFields(fields, '', 'numeric')).toHaveLength(2)
    expect(filterFields(fields, '', 'character')).toHaveLength(1)
  })

  it('computes the overview over the whole scan', () => {
    const o = computeOverview([
      f('a', 'float', { cardinality_approx: 3, samples: [{ value: '1', count: 1 }] }),
      f('b', 'text', { cardinality_approx: 9, samples: [{ value: 'x', count: 1 }] }),
      f('c', 'log'),
    ])
    expect(o.byBucket).toEqual({ numeric: 1, character: 0, text: 1, log: 1, other: 0 })
    expect(o.empty).toBe(1)
    expect(o.top?.name).toBe('b')
    expect(o.maxCardinality).toBe(9)
  })

  it('formats samples and the cardinality bar', () => {
    expect(formatSampleValue(null)).toBe('null')
    expect(formatSampleValue({ a: 1 })).toBe('{"a":1}')
    expect(cardinalityPct(1, 1000)).toBe(2)
    expect(cardinalityPct(5, 10)).toBe(50)
    expect(cardinalityPct(5, 0)).toBe(0)
  })
})

describe('knowledge base', () => {
  it('recognises the missing embedding model error', () => {
    expect(isEmbedNotConfigured('RST_EMBED_MODEL is not set. …')).toBe(true)
    expect(isEmbedNotConfigured('timeout')).toBe(false)
    expect(isEmbedNotConfigured(null)).toBe(false)
  })

  it('grades similarity scores', () => {
    expect(scoreVariant(0.9)).toBe('success-light')
    expect(scoreVariant(0.8)).toBe('primary-light')
    expect(scoreVariant(0.5)).toBe('secondary')
    expect(scoreVariant(null)).toBe('secondary')
  })

  it('picks the newest timestamp and formats relative time', () => {
    expect(newestIndexedAt([
      { first_indexed_at: '2026-01-01T00:00:00Z' },
      { first_indexed_at: null },
      { first_indexed_at: '2026-03-01T00:00:00Z' },
    ])).toBe(Date.parse('2026-03-01T00:00:00Z'))
    expect(newestIndexedAt([{ first_indexed_at: 'garbage' }])).toBe(0)
    const now = Date.parse('2026-10-05T00:00:00Z')
    expect(formatRelativeOrIso('2024-01-01T00:00:00Z', now)).toBe('2024-01-01')
    expect(formatRelativeOrIso('not a date', now)).toBe('not a date')
  })
})

describe('inspection', () => {
  const check = (p: Partial<InspectionCheck>): InspectionCheck => ({
    id: 'c1', type: 'metric_threshold', item_key: 'icmpping', comparator: 'eq',
    threshold: 0, host_group: '', enabled: true, severity: 'high', ...p,
  })

  it('validates new checks like the backend', () => {
    expect(validateCheck(check({}), [])).toBeNull()
    expect(validateCheck(check({ id: ' ' }), [])).toBe('idRequired')
    expect(validateCheck(check({}), ['c1'])).toBe('idExists')
    expect(validateCheck(check({ item_key: '' }), [])).toBe('itemKeyRequired')
    // Only metric thresholds need an item key.
    expect(validateCheck(check({ type: 'problem_summary', item_key: '' }), [])).toBeNull()
    expect(validateCheck(check({ threshold: NaN }), [])).toBe('thresholdNaN')
  })

  it('checks cron field count', () => {
    expect(cronValid('')).toBe(true)
    expect(cronValid('0 8 * * *')).toBe(true)
    expect(cronValid('0 8 * *')).toBe(false)
  })

  it('merges notify targets, inline webhooks and dangling references', () => {
    const inline: InspectionChannel[] = [{ id: 'feishu-1', type: 'feishu', webhook_url: 'https://x', secret: '' }]
    const opts = notifyOptions(
      [{ id: 't1', name: 'NOC 钉钉群', channel: 'dingtalk', enabled: true }],
      inline,
      ['t1', 'gone'],
    )
    expect(opts.map((o) => [o.id, o.source, o.enabled])).toEqual([
      ['t1', 'target', true],
      ['feishu-1', 'inline', true],
      ['gone', 'target', false],
    ])
  })

  it('tracks dirty / saved state and toggles', () => {
    const cfg: InspectionConfig = { checks: [], tasks: [], templates: [], channels: [], timezone: 'UTC' }
    expect(isDirty(cfg, { ...cfg })).toBe(false)
    expect(isDirty({ ...cfg, timezone: 'Asia/Shanghai' }, cfg)).toBe(true)
    expect(isTaskSaved(cfg, 'x')).toBe(false)
    expect(toggleIn(['a'], 'b')).toEqual(['a', 'b'])
    expect(toggleIn(['a', 'b'], 'a')).toEqual(['b'])
    expect(reportFilename('daily', '2026-10-05T08:00:00.123Z')).toBe('inspection-daily-2026-10-05T08-00-00.md')
  })
})
