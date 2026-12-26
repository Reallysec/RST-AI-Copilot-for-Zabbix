// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { expect, test, type Page } from '@playwright/test'

import {
  E2E_PASSWORD, STORAGE_STATE, deleteUser, ensureUser, loginAs, settle, trackErrors,
} from './_shared'

/*
 * 角色 → 界面 + 后端，真实多用户（docs/rbac.md）。
 *
 * 许可是试用版（企业版功能、10 个账号），所以这里建真账号：viewer / analyst 用
 * 管理员 API 建，auditor 从「用户」页的新建对话框建。每个账号用自己的浏览器
 * 上下文从登录页登录。结束时删掉这些账号，
 * 并把 role_overrides / 职责分离恢复原样。
 */
test.use({ storageState: STORAGE_STATE })
test.describe.configure({ mode: 'serial' })
test.beforeEach(({}, info) => test.skip(info.project.name !== 'desktop', 'role flows run on desktop only'))

const VIEWER = 'e2e-viewer'
const ANALYST = 'e2e-analyst'
const AUDITOR = 'e2e-auditor'
const ACK_PROBLEM = 'srv-web-01: High CPU utilization (over 90%)'

const sidebarLinks = (page: Page) =>
  page.locator('[data-sidebar="sidebar"] a[href]').evaluateAll((as) =>
    as.map((a) => new URL((a as HTMLAnchorElement).href).pathname).filter((p) => p.startsWith('/v2')))

/** 直接调 Zabbix（不经网关）：核对确认状态、维护是否真的建了 / 删了。 */
async function zbx(page: Page, method: string, params: unknown): Promise<any> {
  const api = process.env.RST_E2E_ZABBIX_API || 'http://localhost:8080/api_jsonrpc.php'
  const rpc = async (m: string, p: unknown, auth?: string) =>
    (await (await page.request.post(api, {
      headers: { 'Content-Type': 'application/json-rpc', ...(auth ? { Authorization: `Bearer ${auth}` } : {}) },
      data: { jsonrpc: '2.0', method: m, params: p, id: 1 },
    })).json()).result
  const tok = await rpc('user.login', { username: 'Admin', password: process.env.RST_E2E_ZABBIX_PASSWORD || 'zabbix' })
  return rpc(method, params, tok)
}

async function saveSettings(admin: Page, body: Record<string, string>) {
  const r = await admin.request.post('/api/settings', { data: body })
  expect(r.status(), await r.text()).toBe(200)
}

test.afterAll(async ({ browser }) => {
  const ctx = await browser.newContext({ storageState: STORAGE_STATE })
  const admin = await ctx.newPage()
  await admin.goto('/v2/')
  await saveSettings(admin, { 'rbac.role_overrides': '', 'rbac.separation_of_duties': '' })
  for (const u of [VIEWER, ANALYST, AUDITOR]) await deleteUser(admin, u)
  await ctx.close()
})

test('admin creates the accounts (API + users page)', async ({ page }) => {
  await page.goto('/v2/users')
  await ensureUser(page, VIEWER, 'viewer')
  await ensureUser(page, ANALYST, 'analyst')
  await deleteUser(page, AUDITOR)
  await page.reload()
  await settle(page)
  await page.getByRole('button', { name: /New user|新建用户/ }).click()
  await page.locator('#new-username').fill(AUDITOR)
  await page.locator('#new-password').fill(E2E_PASSWORD)
  await page.locator('#new-role').click()
  await page.getByRole('option', { name: /Auditor|审计员/ }).click()
  await page.getByRole('button', { name: /^(Create|创建)$/ }).click()
  await expect(page.locator('main')).toContainText(AUDITOR)
  const users = (await (await page.request.get('/api/users')).json()).users as Array<{ username: string; role: string }>
  expect(Object.fromEntries(users.map((u) => [u.username, u.role]))).toMatchObject({
    [VIEWER]: 'viewer', [ANALYST]: 'analyst', [AUDITOR]: 'auditor',
  })
})

test('viewer: sees data, no admin pages, every write refused', async ({ browser }) => {
  const { context, page } = await loginAs(browser, VIEWER)
  const sink = trackErrors(page)
  try {
    await page.goto('/v2/posture')
    await settle(page)
    await expect(page.locator('main')).toContainText('core-sw-01')
    const links = await sidebarLinks(page)
    for (const adminOnly of ['/v2/settings', '/v2/users', '/v2/license', '/v2/audit']) {
      expect(links, `viewer must not see ${adminOnly}`).not.toContain(adminOnly)
    }
    // 维护：起草按钮可读、点不动，并说明原因
    await page.goto('/v2/maintenance')
    await settle(page)
    await expect(page.getByRole('button', { name: /^(Preview|生成预览)$/ })).toBeDisabled()
    // 后端那一半：写接口一律 403 permission_denied
    for (const [path, data] of [
      ['/api/problem/ack', { eventids: ['1'] }],
      ['/api/maintenance/apply', { confirm_token: 'x' }],
      ['/api/settings', { 'rbac.role_overrides': '' }],
      ['/api/users', { username: 'x', password: 'xxxxxxxx', role: 'viewer' }],
    ] as const) {
      const r = await page.request.post(path, { data })
      expect(r.status(), path).toBe(403)
      expect((await r.json()).code, path).toBe('permission_denied')
    }
    expect((await page.request.get('/api/audit/events')).status()).toBe(403)
    expect(sink.pageErrors).toEqual([])
  } finally {
    await context.close()
  }
})

test('analyst: acknowledges a problem (checked in Zabbix) and creates a maintenance and cancels it in the UI', async ({ browser, page: admin }) => {
  const { alerts } = await (await admin.request.get(`/api/alerts?status=problem&rule=${encodeURIComponent(ACK_PROBLEM)}`)).json()
  const eventid = String(alerts[0].eventid)
  await zbx(admin, 'event.acknowledge', { eventids: [eventid], action: 16 }) // 先撤销确认，可重复跑

  const { context, page } = await loginAs(browser, ANALYST)
  const sink = trackErrors(page)
  let createdMid: string | null = null
  try {
    await page.goto('/v2/alerts')
    await settle(page)
    expect(await sidebarLinks(page)).not.toContain('/v2/settings')
    // An alert row is [data-testid=alert-row]; its rule-name button carries the rule name.
    const row = page.locator('[data-testid="alert-row"]')
      .filter({ has: page.getByText(ACK_PROBLEM, { exact: true }) })
    await row.getByRole('checkbox', { name: /Select this alert|选择这条告警/ }).first().click()
    const ack = page.getByRole('button', { name: /Acknowledge in Zabbix|在 Zabbix 中确认/ })
    await expect(ack).not.toHaveAttribute('aria-disabled', 'true')
    const ackSent = page.waitForRequest((rq) => rq.url().includes('/api/problem/ack'))
    await ack.click()
    await expect(page.getByText(/Acknowledged \d+ problem|已在 Zabbix 中确认/).first()).toBeVisible()
    expect((await ackSent).postDataJSON().eventids).toEqual([eventid])
    await expect.poll(async () =>
      String((await zbx(admin, 'event.get', { eventids: [eventid], output: ['acknowledged'] }))[0].acknowledged)).toBe('1')

    // 维护窗口：draft（模型起草）→ apply，用分析员自己的会话；在 Zabbix 里核对后删掉。
    const draft = await page.request.post('/api/maintenance/draft', {
      data: { index: '服务器', question: 'srv-db-01 明天 02:00 到 03:00 维护一小时，照常采集数据（e2e）' },
      timeout: 120_000,
    })
    expect(draft.status(), await draft.text()).toBe(200)
    const d = await draft.json()
    expect(d.confirm_token, JSON.stringify(d.preview)).toBeTruthy()
    const applied = await page.request.post('/api/maintenance/apply', { data: { confirm_token: d.confirm_token } })
    expect(applied.status(), await applied.text()).toBe(200)
    const [mid] = (await applied.json()).maintenanceids as string[]
    const made = await zbx(admin, 'maintenance.get', { maintenanceids: [mid], output: ['name'] })
    expect(made).toHaveLength(1)
    createdMid = mid

    // 取消走界面：本产品建的那条有「取消维护」，确认框里点确认后 Zabbix 里就没了；
    // 种子数据里手工建的维护没有这个按钮。
    await page.goto('/v2/maintenance')
    const mine = page.getByRole('row').filter({ hasText: made[0].name })
    await mine.getByRole('button', { name: /Cancel maintenance|取消维护/ }).click()
    const dialog = page.getByRole('alertdialog')
    await expect(dialog).toContainText(made[0].name)
    const sent = page.waitForResponse((r) => r.url().endsWith(`/api/maintenance/${mid}`) && r.request().method() === 'DELETE')
    await dialog.getByRole('button', { name: /Cancel maintenance|取消维护/ }).click()
    expect((await sent).status()).toBe(200)
    await expect(page.getByText(/Maintenance cancelled|维护已取消/).first()).toBeVisible()
    await expect(mine).toHaveCount(0)
    expect(await zbx(admin, 'maintenance.get', { maintenanceids: [mid], output: ['name'] })).toEqual([])
    createdMid = null
    const seeded = page.getByRole('row').filter({ hasText: 'srv-db-01' }).first()
    await expect(seeded.getByRole('button', { name: /Cancel maintenance|取消维护/ })).toHaveCount(0)
    expect(sink.pageErrors).toEqual([])
  } finally {
    if (createdMid) await zbx(admin, 'maintenance.delete', [createdMid])
    await context.close()
  }
})

test('auditor: lands on audit and sees nothing else', async ({ browser }) => {
  const { context, page } = await loginAs(browser, AUDITOR)
  const sink = trackErrors(page)
  try {
    await page.goto('/v2/')
    await expect(page).toHaveURL(/\/v2\/audit$/)
    await settle(page)
    expect(await sidebarLinks(page)).toEqual(['/v2/audit'])
    await page.goto('/v2/posture')
    await expect(page).toHaveURL(/\/v2\/audit$/)
    expect((await page.request.get('/api/audit/events')).status()).toBe(200)
    expect((await page.request.get('/api/alerts?status=problem')).status()).toBe(403)
    expect(sink.pageErrors).toEqual([])
  } finally {
    await context.close()
  }
})

test('admin removes problem.ack from analysts: the analyst ack is refused', async ({ browser, page: admin }) => {
  await admin.goto('/v2/settings')
  await settle(admin)
  const sw = admin.getByRole('switch', { name: /Analyst · Acknowledge|分析员 · 确认/ })
  await expect(sw).toBeChecked()
  await sw.click()
  await admin.getByRole('button', { name: /Save and apply|保存并应用/ }).click()
  await expect.poll(async () =>
    (await (await admin.request.get('/api/settings')).json()).settings['rbac.role_overrides']).toContain('analyst:problem.ack')

  const { context, page } = await loginAs(browser, ANALYST)
  try {
    const me = await (await page.request.get('/api/me')).json()
    expect(me.permissions).not.toContain('problem.ack')
    const r = await page.request.post('/api/problem/ack', { data: { eventids: ['1'] } })
    expect(r.status()).toBe(403)
    expect((await r.json()).params.permission).toBe('problem.ack')
    await page.goto('/v2/alerts')
    await settle(page)
    const pick = page.getByRole('checkbox', { name: /Select this alert|选择这条告警/ }).first()
    if (await pick.isVisible().catch(() => false)) {
      await pick.click()
      await expect(page.getByRole('button', { name: /Acknowledge in Zabbix|在 Zabbix 中确认/ }))
        .toHaveAttribute('aria-disabled', 'true')
    }
  } finally {
    await context.close()
    await saveSettings(admin, { 'rbac.role_overrides': '' })
  }
})

test('separation of duties on: admin cannot read the audit log, the auditor can', async ({ browser, page: admin }) => {
  await admin.goto('/v2/settings')
  await settle(admin)
  const sod = admin.getByRole('switch', { name: /Separation of duties|三员分立/ })
  await expect(sod).not.toBeChecked()
  await sod.click()
  await admin.getByRole('button', { name: /Save and apply|保存并应用/ }).click()
  await expect.poll(async () => (await admin.request.get('/api/audit/events')).status()).toBe(403)

  const { context, page } = await loginAs(browser, AUDITOR)
  try {
    expect((await page.request.get('/api/audit/events')).status()).toBe(200)
  } finally {
    await context.close()
    await saveSettings(admin, { 'rbac.separation_of_duties': '' })
  }
  expect((await admin.request.get('/api/audit/events')).status()).toBe(200)
})
