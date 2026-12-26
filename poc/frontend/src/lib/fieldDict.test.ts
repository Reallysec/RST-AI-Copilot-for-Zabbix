// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import { suggestGroups } from '@/lib/fieldDict'

// Found live: the empty state offered Zabbix's stock groups ("Linux servers"…)
// that did not exist on the customer's instance.
describe('suggestGroups', () => {
  it('offers only groups the instance has, with hosts, biggest first', () => {
    const groups = [
      { name: 'Templates', doc_count: 0 },
      { name: 'Edge', doc_count: 3 },
      { name: 'Core', doc_count: 12 },
      { name: 'Access', doc_count: 3 },
    ]
    expect(suggestGroups(groups)).toEqual(['Core', 'Access', 'Edge'])
    expect(suggestGroups(groups, 1)).toEqual(['Core'])
  })
  it('offers nothing when the instance has no populated group', () => {
    expect(suggestGroups([])).toEqual([])
  })
})
