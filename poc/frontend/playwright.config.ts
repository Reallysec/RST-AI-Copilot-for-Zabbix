// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { defineConfig, devices } from '@playwright/test'

/*
 * E2E 测试 — RST AI Copilot for Zabbix /v2 前端。
 *
 * 跑在已运行的网关上（默认 http://127.0.0.1:18765），不自行拉起服务。
 * 端口取 18765 而非 8765：8765 落在 Windows TCP 动态端口段（1024–15000）内，
 * Docker Desktop 运行时 winnat 会在该段动态保留子块、使 8765 偶发绑不上；
 * 18765 在动态段之上，不受影响。
 * 网关地址可用环境变量覆盖（指向本地 uvicorn 或任意端口的容器）：
 *   $env:RST_E2E_BASE_URL='http://127.0.0.1:9000'; npx playwright test
 * 两个 project：desktop (1440×900) 与 mobile (Pixel 5)。
 * 浏览器：默认 Playwright 自带 chromium；RST_E2E_CHANNEL=chrome 改用本机 Chrome。
 * 登录：global-setup 用种子管理员（admin / RST_E2E_ADMIN_PASSWORD，默认出厂密码）。
 * 前置数据：poc/tools/seed_zabbix.py --storm（见其 docstring）。
 * 运行：  npx playwright test
 * 报告：  e2e/report/index.html   截图：e2e/shots/   结果：e2e/results.json
 */
export default defineConfig({
  testDir: './e2e',
  globalSetup: './e2e/global-setup.ts',
  timeout: 60_000,
  expect: { timeout: 12_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [
    ['list'],
    ['json', { outputFile: 'e2e/results.json' }],
    ['html', { outputFolder: 'e2e/report', open: 'never' }],
  ],
  use: {
    baseURL: process.env.RST_E2E_BASE_URL || 'http://127.0.0.1:18765',
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
    channel: process.env.RST_E2E_CHANNEL || undefined,
    actionTimeout: 12_000,
    navigationTimeout: 25_000,
  },
  projects: [
    {
      name: 'desktop',
      use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } },
    },
    {
      name: 'mobile',
      use: { ...devices['Pixel 5'] },
    },
  ],
})
