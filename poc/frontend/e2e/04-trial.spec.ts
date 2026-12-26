// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { expect, test, type Page } from '@playwright/test'

import { STORAGE_STATE } from './_shared'

/*
 * 申请试用的入口。兄弟产品都放在同一处：升级弹窗里「到官网申请试用」那一行是外链，
 * 未激活的许可页在激活卡上方有一张试用卡片（仅在线方式），都在新标签页打开官网的试用页。
 * 许可状态用替身应答（未激活），不依赖测试网关实际导入了什么许可。
 */

test.use({ storageState: STORAGE_STATE })

const TRIAL = 'https://reallysec.com/products/zabbix-ai-copilot/trial'
const TRIAL_EN = 'https://reallysec.com/en/products/zabbix-ai-copilot/trial'

async function stubUnactivated(page: Page): Promise<void> {
  await page.route('**/api/license/status', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ status: 'unactivated', edition: 'community', entitled: {}, features: [] }),
    }),
  )
}

async function openUpgrade(page: Page): Promise<void> {
  await page.evaluate(() => {
    window.dispatchEvent(new CustomEvent('rst:upgrade-needed', { detail: { feature: 'agentic_investigation' } }))
  })
}

test.describe('zh', () => {
  test.use({ locale: 'zh-CN' })

  test('the upgrade dialog links to the trial page and focuses the primary action', async ({ page }, testInfo) => {
    await stubUnactivated(page)
    await page.goto('/v2/license')
    await expect(page.getByTestId('license-trial-link')).toBeVisible()

    await openUpgrade(page)
    const dialog = page.getByRole('dialog')
    await expect(dialog).toBeVisible()
    const trial = dialog.getByRole('link', { name: /到官网申请试用/ })
    await expect(trial).toHaveAttribute('href', TRIAL)
    await expect(trial).toHaveAttribute('target', '_blank')
    await expect(trial).toHaveAttribute('rel', 'noopener noreferrer')
    await expect(dialog.getByRole('button', { name: '导入许可' })).toBeFocused()
    await page.screenshot({ path: `e2e/shots/upgrade-dialog-trial-${testInfo.project.name}.png` })
  })

  test('an unactivated license page shows the trial card above the activation card', async ({ page }, testInfo) => {
    await stubUnactivated(page)
    await page.goto('/v2/license')
    const card = page.getByRole('region', { name: '试用' })
    await expect(card).toContainText('申请 14 天试用')
    await expect(card).toContainText('免费')
    const link = card.getByRole('link', { name: /到官网申请试用/ })
    await expect(link).toHaveAttribute('href', TRIAL)
    await expect(link).toHaveAttribute('target', '_blank')
    // 在激活卡（粘贴 license key）上方
    const trialBox = await card.boundingBox()
    const pasteBox = await page.getByRole('textbox', { name: '粘贴 license key' }).boundingBox()
    expect(trialBox!.y).toBeLessThan(pasteBox!.y)
    await page.screenshot({ path: `e2e/shots/license-trial-${testInfo.project.name}.png` })
    // 离线证要拿指纹去签，离线方式下没有试用入口
    await page.getByRole('button', { name: /离线激活/ }).click()
    await expect(card).toBeHidden()
  })
})

test.describe('en', () => {
  test.use({ locale: 'en-US' })

  test('the English links go to the English trial page', async ({ page }) => {
    await stubUnactivated(page)
    await page.goto('/v2/license')
    await expect(page.locator('html')).toHaveAttribute('lang', 'en')
    await expect(page.getByTestId('license-trial-link')).toHaveAttribute('href', TRIAL_EN)
    await openUpgrade(page)
    await expect(page.getByRole('dialog').getByRole('link', { name: /Apply for a trial on reallysec\.com/ }))
      .toHaveAttribute('href', TRIAL_EN)
  })
})
