// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'

import { RbacCard } from './SettingsPage'

/*
 * 职责分离由部署环境变量固定时（RST_SEPARATION_OF_DUTIES），界面不能把它关掉：
 * 开关锁住，并说明是哪个变量、去哪改。环境变量没设时开关照常可用。
 */
const draft = {
  index_whitelist: '',
  masking_mode: '',
  'rbac.role_overrides': '',
  'rbac.separation_of_duties': 'true',
}

function sodSwitch(html: string): string {
  const m = html.match(/<[^>]*id="rbac-sod"[^>]*>/)
  expect(m).not.toBeNull()
  return m![0]
}

describe('RbacCard separation-of-duties switch', () => {
  it('is locked with an explanation when pinned by the environment', () => {
    const html = renderToStaticMarkup(
      <RbacCard draft={draft} patch={() => {}} loading={false} sodEnv="RST_SEPARATION_OF_DUTIES" sodEntitled />,
    )
    expect(sodSwitch(html)).toMatch(/disabled/)
    expect(html).toContain('data-testid="sod-env-locked"')
    expect(html).toContain('RST_SEPARATION_OF_DUTIES')
  })

  it('is usable when the environment does not pin it', () => {
    const html = renderToStaticMarkup(
      <RbacCard draft={draft} patch={() => {}} loading={false} sodEntitled />,
    )
    expect(sodSwitch(html)).not.toMatch(/disabled=""/)
    expect(html).not.toContain('sod-env-locked')
  })

  it('is locked behind Enterprise without sso_oidc', () => {
    const html = renderToStaticMarkup(
      <RbacCard draft={draft} patch={() => {}} loading={false} sodEntitled={false} />,
    )
    expect(sodSwitch(html)).toMatch(/disabled/)
    expect(html).toContain('data-testid="sod-locked"')
  })
})
