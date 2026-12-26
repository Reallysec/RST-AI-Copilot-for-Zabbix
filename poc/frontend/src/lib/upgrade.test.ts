// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import { emitUpgradeNeeded } from '@/lib/api'

describe('emitUpgradeNeeded', () => {
  it('fires only for Enterprise-feature 403s', () => {
    expect(emitUpgradeNeeded(403, { code: 'feature_needs_enterprise', params: { feature: 'incident_report' } })).toBe(true)
    // 权限不够（不是许可不够）、非 403、没带 code 的老错误都不弹升级框。
    expect(emitUpgradeNeeded(403, { code: 'admin_required' })).toBe(false)
    expect(emitUpgradeNeeded(500, { code: 'feature_needs_enterprise' })).toBe(false)
    expect(emitUpgradeNeeded(403, 'Forbidden')).toBe(false)
  })
})
