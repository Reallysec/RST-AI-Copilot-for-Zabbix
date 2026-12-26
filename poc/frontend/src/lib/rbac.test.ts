// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import { parseOverrides, serializeOverrides, toggleOverride } from '@/lib/rbac'

describe('role overrides', () => {
  it('only keeps removable entries (tighten, never widen)', () => {
    const s = parseOverrides('analyst:problem.ack, viewer:config.manage, admin:problem.ack, viewer:ai.use, junk')
    expect([...s].sort()).toEqual(['analyst:problem.ack', 'viewer:ai.use'])
  })

  it('serializes in a stable order', () => {
    expect(serializeOverrides(new Set(['viewer:ai.use', 'analyst:script.execute', 'analyst:problem.ack'])))
      .toBe('analyst:problem.ack,analyst:script.execute,viewer:ai.use')
  })

  it('toggling off removes the permission, toggling on restores it', () => {
    const off = toggleOverride('', 'analyst', 'maintenance.apply', false)
    expect(off).toBe('analyst:maintenance.apply')
    expect(toggleOverride(off, 'analyst', 'maintenance.apply', true)).toBe('')
  })
})
