// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { expect, test, type Page, type Route } from '@playwright/test'

/*
 * 告警确认和加载失败，不依赖 Zabbix。浏览器里的 /api 全部由这里替身：
 * 02-flows.spec.ts 里的同名流程仍打真实 Zabbix，证明写入；这一份证明界面把
 * 「已确认」和「加载失败」跟「没有告警」分开。
 */

const RULE = 'srv-web-01: High CPU utilization'

function alert(acknowledged: boolean) {
  const ts = '2026-11-30T02:00:00Z'
  return {
    alert_id: 'zbx-42', eventid: '42', triggerid: '7', rule_id: '7', rule_name: RULE,
    severity: 'high', zabbix_severity: 4, clock: 1, '@timestamp': ts,
    host: 'srv-web-01', hostid: '1', subject_field: 'host', subject_value: 'srv-web-01',
    origin: 'poll', status: 'problem', acknowledged, resolved_at: null, summary: '', ingested_at: ts,
  }
}

const ME = {
  authenticated: true, login_enabled: true, sso_enabled: false, is_admin: true, role: 'admin',
  permissions: ['view', 'problem.ack', 'ai.use', 'config.manage', 'user.manage', 'license.manage', 'audit.view'],
  multi_user: false, user: { username: 'admin', roles: ['admin'], source: 'local' },
  app_version: '2.1.1',
  feishu: { login: false, configured: false, bound: null },
}

const STATS = {
  total: 1,
  by_severity: [{ key: 'high', count: 1 }],
  by_rule: [{ key: RULE, count: 1 }],
  over_time: [{ ts: '2026-11-30T02:00:00Z', count: 1 }],
}

const INGEST = {
  source: 'zabbix', enabled: true, interval: 30, groups: [], scope_error: null,
  webhook_enabled: false, cursor_eventid: '42', last_tick_at: null, last_error: null,
  summary_skipped_recent: 0, summary_budget_s: 8, summary_concurrency: 2,
}

function json(route: Route, body: unknown, status = 200) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
}

const POSTURE = {
  problems: { total: 6, unacknowledged: 4, by_severity: [{ key: 'high', count: 6 }] },
  hosts: { monitored: 12, unreachable: 2 },
  unreachable_hosts: { total: 2, by_type: {}, hosts: [] },
  top_noisy_triggers: [],
  top_flapping_interfaces: [],
  timeline: [{ ts: '2026-11-30T02:00:00Z', count: 3, max_severity: 'high' }],
  recent_problems: [],
  window: { since: '2026-11-29T02:00:00Z', until: '2026-11-30T02:00:00Z', bucket_seconds: 3600 },
  group: null,
  events_truncated: false,
}

async function installApi(page: Page, opts: { failList?: boolean; failSeverity?: string } = {}) {
  let acknowledged = false
  let acks = 0
  // 只拦 API。glob 里的 `?` 会吃掉模块地址里的 `.`，把 alerts.tsx 也换成 JSON。
  await page.route((url) => url.pathname.startsWith('/api/') || url.pathname === '/readyz', (route) => {
    const path = new URL(route.request().url()).pathname
    if (path === '/readyz') return json(route, { status: 'ok' })
    if (path === '/api/me') return json(route, ME)
    if (path === '/api/license/status') return json(route, { status: 'valid', edition: 'enterprise', entitled: {} })
    if (path.startsWith('/api/indices')) return json(route, { indices: [] })
    if (path.startsWith('/api/posture/summary')) return json(route, POSTURE)
    if (path.startsWith('/api/alerts/stats')) return json(route, STATS)
    if (path === '/api/alerts/ingest/status') return json(route, INGEST)
    if (path.startsWith('/api/alerts/stream')) {
      return route.fulfill({ status: 200, contentType: 'text/event-stream', body: ': ok\n\n' })
    }
    if (path === '/api/alerts') {
      const severity = new URL(route.request().url()).searchParams.get('severity')
      const failed = opts.failList || (opts.failSeverity != null && severity === opts.failSeverity)
      if (failed) return json(route, { detail: 'zabbix down' }, 502)
      return json(route, { alerts: [alert(acknowledged)] })
    }
    if (path === '/api/problem/ack') {
      acks += 1
      acknowledged = true
      return json(route, { eventids: ['42'], acknowledged: 1, closed: false })
    }
    return json(route, {})
  })
  return { ackCount: () => acks }
}

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('rst.uiPrefs', JSON.stringify({ lang: 'zh', updatedAt: Date.now() }))
  })
})

test('acknowledging a problem shows on the row and survives reload', async ({ page }) => {
  await installApi(page)
  await page.goto('/v2/alerts')
  const row = page.locator('[data-testid="alert-row"]').filter({ has: page.getByText(RULE, { exact: true }) })
  await expect(row).toBeVisible()
  await expect(row.getByText('已确认', { exact: true })).toHaveCount(0)
  await row.getByRole('checkbox', { name: '选择这条告警' }).click()
  await page.getByRole('button', { name: '在 Zabbix 中确认' }).click()
  await expect(page.getByText('已在 Zabbix 中确认 1 个故障事件')).toBeVisible()
  await expect(row.getByText('已确认', { exact: true })).toBeVisible()
  await page.reload()
  const again = page.locator('[data-testid="alert-row"]').filter({ has: page.getByText(RULE, { exact: true }) })
  await expect(again.getByText('已确认', { exact: true })).toBeVisible()
})

test('a failed reload drops the selection instead of claiming it was already acknowledged', async ({ page }) => {
  const api = await installApi(page, { failSeverity: 'high' })
  await page.goto('/v2/alerts')
  const row = page.locator('[data-testid="alert-row"]').filter({ has: page.getByText(RULE, { exact: true }) })
  await row.getByRole('checkbox', { name: '选择这条告警' }).click()
  await expect(page.getByRole('button', { name: '在 Zabbix 中确认' })).toBeVisible()
  await page.getByRole('combobox', { name: '严重度' }).click()
  await page.getByRole('option', { name: '高', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('zabbix down')
  await expect(page.getByText('所选故障都已经确认过了')).toHaveCount(0)
  await expect(page.getByRole('button', { name: '在 Zabbix 中确认' })).toHaveCount(0)
  expect(api.ackCount()).toBe(0)
})

test('a failed alert load is an error, not an empty list', async ({ page }) => {
  await installApi(page, { failList: true })
  await page.goto('/v2/alerts')
  await expect(page.getByRole('alert')).toContainText('zabbix down')
  await expect(page.getByRole('button', { name: '重试' })).toBeVisible()
  await expect(page.getByText('还没有告警')).toHaveCount(0)
})

test('a failed recent-alert refresh is not shown as a quiet network', async ({ page }) => {
  await installApi(page, { failList: true })
  await page.goto('/v2/posture')
  const recent = page.getByRole('region', { name: '最新告警', exact: true })
  await expect(recent.getByText('最新告警加载失败')).toBeVisible()
  await expect(recent.getByRole('button', { name: '重试' })).toBeVisible()
  await expect(recent.getByText('这段时间内没有故障事件')).toHaveCount(0)
  await expect(page.getByText('6', { exact: true }).first()).toBeVisible()
})
