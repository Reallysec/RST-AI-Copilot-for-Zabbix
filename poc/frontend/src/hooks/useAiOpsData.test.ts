// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import { LLM_CALL_ACTIONS, providerHealth } from '@/hooks/useAiOpsData'

describe('providerHealth', () => {
  it('a provider that was never called is untested, not healthy', () => {
    expect(providerHealth({ enabled: true, total_calls: 0, consec_failures: 0, last_ok_at: null })).toBe('untested')
    expect(providerHealth({ enabled: true })).toBe('untested')
  })

  it('disabled wins, then failing, then ok once it has answered', () => {
    expect(providerHealth({ enabled: false, consec_failures: 3 })).toBe('off')
    expect(providerHealth({ enabled: true, total_calls: 0, consec_failures: 1 })).toBe('failing')
    expect(providerHealth({ enabled: true, total_calls: 5, consec_failures: 0 })).toBe('ok')
    // counters reset on restart, but a last success still proves it works
    expect(providerHealth({ enabled: true, total_calls: 0, last_ok_at: 1_700_000_000 })).toBe('ok')
  })
})

describe('LLM_CALL_ACTIONS', () => {
  it('counts model calls only, not logins or config saves', () => {
    expect(LLM_CALL_ACTIONS).toContain('generate')
    expect(LLM_CALL_ACTIONS).toContain('investigate_alert')
    for (const a of ['login', 'logout', 'settings_save', 'embedding_save', 'execute', 'user_update']) {
      expect(LLM_CALL_ACTIONS as readonly string[]).not.toContain(a)
    }
  })
})
