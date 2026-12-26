// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { expect, test, type Route } from '@playwright/test'

/*
 * 占比环的默认配色，不依赖 Zabbix：/api 全部由这里替身。
 * 颜色变量没有定义时环和色块会悄悄消失，数字照常显示，也不报错，只能直接看算出来的颜色。
 */

const ME = {
  authenticated: true, login_enabled: true, sso_enabled: false, is_admin: true, role: 'admin',
  permissions: ['view', 'audit.view'],
  multi_user: false, user: { username: 'admin', roles: ['admin'], source: 'local' },
  app_version: '2.1.1',
  feishu: { login: false, configured: false, bound: null },
}

const COUNTS = [60, 50, 40, 30, 20]

const AUDIT = {
  total: 200,
  events: [],
  summary: {
    over_time: [],
    by_outcome: [{ key: 'success', count: 200 }],
    by_action: COUNTS.map((count, i) => ({ key: `action-${i + 1}`, count })),
    duration_p50_ms: null,
    duration_p95_ms: null,
  },
}

function json(route: Route, body: unknown) {
  return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
}

test('donut slices without their own colour get five distinct chart colours', async ({ page }) => {
  await page.route((url) => url.pathname.startsWith('/api/') || url.pathname === '/readyz', (route) => {
    const path = new URL(route.request().url()).pathname
    if (path === '/readyz') return json(route, { status: 'ok' })
    if (path === '/api/me') return json(route, ME)
    if (path === '/api/license/status') return json(route, { status: 'valid', edition: 'enterprise', entitled: {} })
    if (path === '/api/audit/events') return json(route, AUDIT)
    return route.fulfill({ status: 404, contentType: 'application/json', body: '{"detail":"not stubbed"}' })
  })

  await page.goto('/v2/audit')
  const rings = page.locator('main svg[role="img"] circle')
  await expect(rings).toHaveCount(COUNTS.length)
  const strokes = await rings.evaluateAll((els) => els.map((el) => getComputedStyle(el).stroke))
  expect(strokes).not.toContain('none')
  expect(new Set(strokes).size).toBe(COUNTS.length)
})
