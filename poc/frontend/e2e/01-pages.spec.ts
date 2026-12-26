// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { expect, test } from '@playwright/test'

import { ROUTES, STORAGE_STATE, setTheme, settle, trackErrors } from './_shared'

/*
 * 每个页面 × 亮/暗：能加载、无未捕获异常、无 console.error、无非预期的 /api 失败、
 * 关键组件可见。desktop / mobile 两个 project 各跑一遍（mobile = Pixel 5 宽度）。
 * 截图：e2e/shots/<project>-<page>-<theme>.png
 */
test.use({ storageState: STORAGE_STATE })

for (const theme of ['light', 'dark'] as const) {
  for (const r of ROUTES) {
    test(`${r.name} [${theme}]`, async ({ page }, info) => {
      const sink = trackErrors(page)
      await setTheme(page, theme)
      await page.goto(r.path)
      await settle(page)

      await expect(page).not.toHaveURL(/\/login/)
      await expect(page.locator('main').first()).toBeVisible()
      await expect(page.locator('main').first()).toContainText(r.widget)
      expect(await page.evaluate(() => document.documentElement.classList.contains('dark'))).toBe(theme === 'dark')

      // 移动宽度：页面本身不应横向溢出。
      if (info.project.name === 'mobile') {
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
        expect(overflow, 'horizontal page overflow (px)').toBeLessThanOrEqual(1)
        if (r.name === 'topology') {
          // 拓扑图按框宽缩放，框内也不该横向滚动。
          const frame = page.locator('svg[role="group"]').locator('xpath=..')
          const inner = await frame.evaluate((el) => el.scrollWidth - el.clientWidth)
          expect(inner, 'topology frame horizontal scroll (px)').toBeLessThanOrEqual(1)
        }
      }

      await page.waitForTimeout(1500) // 图表入场动画
      await page.screenshot({ path: `e2e/shots/${info.project.name}-${r.name}-${theme}.png`, fullPage: true })
      expect(sink.pageErrors, 'uncaught exceptions').toEqual([])
      expect(sink.consoleErrors, 'console.error').toEqual([])
      expect(sink.apiFailures, 'failed /api calls').toEqual([])
    })
  }
}
