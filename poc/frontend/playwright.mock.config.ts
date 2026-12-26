// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { defineConfig, devices } from '@playwright/test'

/* 不连网关、不连 Zabbix。只给下面 testMatch 里的用例用：Vite 提供页面，
 * 用例自己把 /api 换成替身。正式的 e2e（playwright.config.ts）仍打真实网关。 */
export default defineConfig({
  testDir: './e2e',
  testMatch: ['04-ack-state.spec.ts', '06-chat-angles.spec.ts', '07-donut-colors.spec.ts',
    '08-build-without-ee.spec.ts'],
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list']],
  use: {
    baseURL: 'http://127.0.0.1:5173',
    viewport: { width: 1440, height: 900 },
    actionTimeout: 15_000,
    navigationTimeout: 30_000,
  },
  projects: [{ name: 'desktop', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: 'npm run dev -- --host 127.0.0.1 --port 5173',
    url: 'http://127.0.0.1:5173/v2/',
    reuseExistingServer: true,
    timeout: 60_000,
  },
})
