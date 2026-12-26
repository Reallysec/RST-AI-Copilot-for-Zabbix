// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { expect, test, type Page, type Route } from '@playwright/test'

/*
 * 不含企业版模块（ee/）的构建：没有东西可激活，许可页不给激活表单、不去要主机指纹，
 * 首页的初始配置也没有激活这一步。/api 全部由这里替身。
 */

const ME = {
  authenticated: true, login_enabled: true, sso_enabled: false, is_admin: true, role: 'admin',
  permissions: ['view', 'ai.use', 'config.manage', 'license.manage'],
  multi_user: false, user: { username: 'admin', roles: ['admin'], source: 'local' },
  app_version: '2.2.1',
  feishu: { login: false, configured: false, bound: null },
}

function json(route: Route, body: unknown, status = 200) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

/** 返回页面请求过的路径。 */
async function stub(page: Page, canActivate: boolean): Promise<string[]> {
  const asked: string[] = []
  await page.route((url) => url.pathname.startsWith('/api/') || url.pathname === '/readyz', (route) => {
    const path = new URL(route.request().url()).pathname
    asked.push(path)
    if (path === '/readyz') return json(route, { detail: { code: 'zabbix_not_configured' } }, 503)
    if (path === '/api/me') return json(route, ME)
    if (path === '/api/license/status') {
      return json(route, { status: 'unactivated', edition: 'community', entitled: {}, features: [], can_activate: canActivate })
    }
    if (path === '/api/license/host-fingerprint') return json(route, { host_fingerprint: 'f'.repeat(64) })
    if (path === '/api/llm/providers') return json(route, { providers: [] })
    return json(route, { detail: 'not stubbed' }, 404)
  })
  return asked
}

test.use({ locale: 'zh-CN' })

for (const canActivate of [true, false]) {
  test(`license page and setup steps, can_activate=${canActivate}`, async ({ page }) => {
    const asked = await stub(page, canActivate)

    await page.goto('/v2/license')
    await expect(page.locator('#editions')).toBeVisible()
    await expect(page.getByTestId('license-current')).toHaveCount(canActivate ? 0 : 1)
    await expect(page.locator('main textarea')).toHaveCount(canActivate ? 1 : 0)
    await expect(page.getByTestId('license-trial-link')).toHaveCount(canActivate ? 1 : 0)
    await page.waitForLoadState('networkidle')
    expect(asked.includes('/api/license/host-fingerprint')).toBe(canActivate)

    if (canActivate) {
      // 不勾选商业许可就激活不了；协议能就地打开看。
      const activate = page.getByRole('button', { name: '激活', exact: true })
      await page.locator('main textarea').fill('key')
      await expect(activate).toBeDisabled()
      await page.getByRole('button', { name: /企业版商业许可协议/ }).click()
      await expect(page.locator('[data-terms-body]')).toContainText('Commercial License Agreement')
      await page.getByRole('dialog').getByRole('button', { name: '关闭' }).last().click()
      await page.getByTestId('license-terms').click()
      await expect(activate).toBeEnabled()
    }

    await page.goto('/v2/')
    const steps = page.locator('main ol li')
    await expect(steps.filter({ hasText: '大模型' })).toHaveCount(1)
    await expect(steps.filter({ hasText: '产品激活' })).toHaveCount(canActivate ? 1 : 0)
  })
}
