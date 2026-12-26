// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { expect, test } from '@playwright/test'

import { STORAGE_STATE, settle, trackErrors } from './_shared'

/*
 * 两档版本的界面：没有许可时免费页面照常可用、没有锁和示例截图；只有企业版的那一块
 * 带一条说明，点开是升级弹窗。需要网关处于未激活状态，不依赖 Zabbix 数据。
 */

test.use({ storageState: STORAGE_STATE, locale: 'zh-CN' })

test.beforeEach(async ({ page }) => {
  const s = await (await page.request.get('/api/license/status')).json()
  test.skip(s.edition !== 'community', 'needs an unlicensed gateway')
})

for (const [path, testId] of [
  ['/v2/inspection', 'enterprise-notice-scheduled_reports'],
  ['/v2/reports', 'enterprise-notice-scheduled_reports'],
  ['/v2/notify', 'enterprise-notice-scheduled_reports'],
] as const) {
  test(`${path} explains scheduled jobs`, async ({ page }, info) => {
    await page.goto(path)
    await settle(page)
    if (path === '/v2/inspection') await page.getByRole('tab', { name: /任务/ }).click()
    if (path === '/v2/reports') await page.getByText(/归档/).first().click()
    const notice = page.getByTestId(testId)
    await expect(notice).toBeVisible()
    await page.screenshot({ path: `e2e/shots/edition-${path.slice(4)}-${info.project.name}.png` })
    await notice.getByRole('button', { name: '了解企业版' }).click()
    await expect(page.getByRole('dialog')).toContainText('定时报告与定时巡检')
  })
}

test('free pages carry no upgrade notice', async ({ page }) => {
  const sink = trackErrors(page)
  for (const p of ['triage', 'detection-rules', 'maintenance', 'platform']) {
    await page.goto(`/v2/${p}`)
    await settle(page)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    await expect(page.locator('[data-testid^="enterprise-notice"]')).toHaveCount(0)
  }
  expect(sink.pageErrors).toEqual([])
  expect(sink.apiFailures.filter((f) => f.startsWith('403'))).toEqual([])
})

test('the license page compares two editions', async ({ page }, info) => {
  await page.goto('/v2/license')
  await settle(page)
  const main = page.locator('main')
  await expect(main).toContainText('自主调查')
  await expect(main).not.toContainText(/专业版|席位/)
  await page.getByText('自主调查').first().scrollIntoViewIfNeeded()
  await page.screenshot({ path: `e2e/shots/edition-compare-${info.project.name}.png` })
})
