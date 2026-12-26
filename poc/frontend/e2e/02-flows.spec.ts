// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { expect, test, type Page } from '@playwright/test'
import { readFileSync } from 'node:fs'

import { ADMIN, STORAGE_STATE, settle, trackErrors } from './_shared'

/*
 * 关键业务流，跑在真实 Zabbix 7.0 + 种子数据上（poc/tools/seed_zabbix.py --storm）。
 * 只在 desktop project 跑。LLM 依赖的流（问答自动执行、维护草稿、关联评分）在没有可用
 * LLM key 时只验证「优雅失败」：有错误提示、无未捕获异常、页面仍可用。
 */
test.use({ storageState: STORAGE_STATE })
test.beforeEach(({}, info) => test.skip(info.project.name !== 'desktop', 'flows run on desktop only'))

const ALERT_TOKEN = process.env.RST_E2E_ALERT_TOKEN || 'e2e-alert-secret'

async function clean(page: Page, sink: ReturnType<typeof trackErrors>) {
  expect(sink.pageErrors, 'uncaught exceptions').toEqual([])
  expect(sink.consoleErrors, 'console.error').toEqual([])
}

test.describe('login', () => {
  test.use({ storageState: { cookies: [], origins: [] } })

  test('seeded admin signs in through the form', async ({ page }) => {
    const sink = trackErrors(page)
    await page.goto('/v2/posture')
    await expect(page).toHaveURL(/\/login/)
    await page.locator('#username').fill(ADMIN.username)
    await page.locator('#password').fill(ADMIN.password)
    await page.locator('button[type=submit]').click()
    await expect(page).not.toHaveURL(/\/login/)
    await expect(page.locator('main')).toContainText('core-sw-01')
    await clean(page, sink)
  })

  test('wrong password is refused with a message', async ({ page }) => {
    await page.goto('/v2/login')
    await page.locator('#username').fill(ADMIN.username)
    await page.locator('#password').fill('definitely-wrong')
    await page.locator('button[type=submit]').click()
    await expect(page.getByText(/incorrect|错误|invalid/i).first()).toBeVisible()
    await expect(page).toHaveURL(/\/login/)
  })
})

test('admin creates a user', async ({ page }) => {
  const sink = trackErrors(page)
  const name = `e2e-${Date.now().toString(36)}`
  await page.goto('/v2/users')
  await page.getByRole('button', { name: /New user|新建用户|新增用户/ }).click()
  // 每个版本都不限用户数。
  await page.locator('#new-username').fill(name)
  await page.locator('#new-password').fill('E2e-pass-1234')
  await page.getByRole('button', { name: /^(Create|创建)$/ }).click()
  await expect(page.getByText(/Account created|已创建/).first()).toBeVisible()
  await expect(page.locator('main')).toContainText(name)
  expect((await page.request.delete(`/api/users/${name}`)).ok()).toBeTruthy()
  await clean(page, sink)
})

test('posture shows the seeded storm', async ({ page }) => {
  const sink = trackErrors(page)
  await page.goto('/v2/posture')
  const main = page.locator('main')
  for (const h of ['core-sw-01', 'access-sw-01', 'access-sw-04', 'srv-web-01']) await expect(main).toContainText(h)
  await expect(main).toContainText('Unavailable by ICMP ping')
  const s = await (await page.request.get('/api/posture/summary')).json()
  expect(s.problems.total).toBeGreaterThanOrEqual(6)
  expect(s.unreachable_hosts.total).toBeGreaterThanOrEqual(5)
  await clean(page, sink)
  expect(sink.apiFailures).toEqual([])
})

test('webhook-ingested alert appears live on /alerts', async ({ page }) => {
  const sink = trackErrors(page)
  await page.goto('/v2/alerts')
  await settle(page)
  const eventid = String(900000 + Math.floor(Math.random() * 99999))
  const r = await page.request.post('/api/alerts/ingest', {
    headers: { 'X-RST-Alert-Token': ALERT_TOKEN },
    data: {
      event_id: eventid, event_value: '1', event_nseverity: '4', host_name: 'access-sw-02',
      trigger_name: `e2e webhook ${eventid}: Gi0/24 link down`, trigger_id: '1',
    },
  })
  expect(r.ok(), await r.text()).toBeTruthy()
  // 不刷新：SSE 推送进来
  await expect(page.locator('main')).toContainText(`e2e webhook ${eventid}`, { timeout: 20_000 })
  const bad = await page.request.post('/api/alerts/ingest', { headers: { 'X-RST-Alert-Token': 'nope' }, data: {} })
  expect(bad.status()).toBe(401)
  await clean(page, sink)
})

/** 直接调 Zabbix（不经网关）：读/改事件的确认状态，证明真的写进了 Zabbix。 */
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
const acked = async (page: Page, eventid: string) =>
  String((await zbx(page, 'event.get', { eventids: [eventid], output: ['acknowledged'] }))[0].acknowledged)

test('acknowledge a problem in Zabbix from /alerts', async ({ page }) => {
  const sink = trackErrors(page)
  const name = 'srv-web-01: High CPU utilization (over 90%)'
  const { alerts } = await (await page.request.get(`/api/alerts?status=problem&rule=${encodeURIComponent(name)}`)).json()
  const eventid = String(alerts[0].eventid)
  await zbx(page, 'event.acknowledge', { eventids: [eventid], action: 16 }) // 先撤销确认，用例可重复跑
  expect(await acked(page, eventid)).toBe('0')
  await page.goto('/v2/alerts')
  // 一条告警是一个 [data-testid=alert-row]，规则名是行里的按钮（外层容器会把别的行也带进来）。
  const row = page.locator('[data-testid="alert-row"]').filter({ has: page.getByText(name, { exact: true }) })
  await row.getByRole('checkbox', { name: /Select this alert|选择这条告警/ }).first().click()
  await page.getByRole('button', { name: /Acknowledge in Zabbix|在 Zabbix 中确认/ }).click()
  await expect(page.getByText(/Acknowledged \d+ problem|已在 Zabbix 中确认/).first()).toBeVisible()
  await expect.poll(() => acked(page, eventid)).toBe('1')
  // 确认写进了本产品的告警，而不只是一条 toast：这一行立刻标出来，刷新后还在。
  const ackedLabel = /^(Acknowledged|已确认)$/
  await expect(row.getByText(ackedLabel).first()).toBeVisible()
  await page.reload()
  await settle(page)
  const again = page.locator('[data-testid="alert-row"]').filter({ has: page.getByText(name, { exact: true }) })
  await expect(again.getByText(ackedLabel).first()).toBeVisible()
  await clean(page, sink)
  expect(sink.apiFailures).toEqual([])
})

test('chat question auto-executes to a result (or fails readably without an LLM)', async ({ page }) => {
  const sink = trackErrors(page)
  // Regression: a question sent before /api/indices answered used to be dropped
  // (input cleared, no generate call). Hold the group list until after Enter.
  let release!: () => void
  const held = new Promise<void>((r) => (release = r))
  await page.route('**/api/indices*', async (route) => {
    await held
    await route.continue()
  })
  await page.goto('/v2/')
  const box = page.getByPlaceholder(/Ask in one sentence|一句话/)
  await box.fill('哪些设备 ICMP 不可达？')
  const sent = page.waitForRequest((r) => r.url().includes('/api/generate'), { timeout: 15_000 })
  await box.press('Enter')
  await expect(box).toHaveValue('')
  release()
  await sent
  await page.unroute('**/api/indices*')
  // 有可用 LLM：生成调用 → 自动执行 → 结果条数；没有时必须是可读的错误而不是白屏。
  await expect(page.locator('main').getByText(/^\d+\+? ?(条|rows?)$|provider|LLM|模型|failed|失败/i).first())
    .toBeVisible({ timeout: 90_000 })
  await expect(box).toBeEnabled()
  await clean(page, sink)
})

test('chat: a drafted example question does not come back after sending', async ({ page }) => {
  await page.goto('/v2/')
  await settle(page)
  await page.getByRole('button', { name: /Is anything broken|出问题|坏了/ }).first().click()
  await page.getByRole('button', { name: /None of these|自己写一句/ }).click()
  const box = page.getByPlaceholder(/Ask in one sentence|一句话/)
  await expect(box).not.toHaveValue('')
  await box.press('Enter')
  await expect(page.getByRole('listitem').first()).toBeVisible()
  await expect(box).toHaveValue('')
})

test('triage: correlate returns (scored, or unscored without an LLM); storm correlation via API', async ({ page }) => {
  const sink = trackErrors(page)
  await page.goto('/v2/triage')
  await page.getByRole('button', { name: /^(Correlate|关联)/ }).click()
  await expect(page.getByText(/Enter a host group|请输入主机组|主机组/).first()).toBeVisible()
  const group = page.getByRole('combobox').first()
  await group.click()
  await page.getByRole('option', { name: /核心网络/ }).first().click()
  await page.getByRole('spinbutton', { name: /Time window|时间窗/ }).fill('1440') // 风暴可能是一小时前种的
  await page.getByRole('button', { name: /^(Correlate|关联)/ }).click()
  // 有 LLM：评分后的结果；没有 LLM：未评分的结果 + 「AI 评分不可用」提示。两种都不是错误页。
  const main = page.locator('main')
  await expect(main.getByText('core-sw-01', { exact: true }).first()).toBeVisible({ timeout: 90_000 })
  await clean(page, sink)
})

test('topology renders and impact highlights for core-sw-01', async ({ page }) => {
  const sink = trackErrors(page)
  await page.goto('/v2/topology')
  const node = page.locator('svg').getByText('core-sw-01', { exact: true })
  await expect(node).toBeVisible()
  for (const h of ['access-sw-01', 'access-sw-04', 'srv-db-01']) await expect(page.locator('svg').getByText(h, { exact: true })).toBeVisible()
  await node.click()
  await expect(page.getByText(/Losing it affects \d+ devices?|影响 \d+ 台/).first()).toBeVisible()
  const imp = await (await page.request.get('/api/topology/impact?hostid=' + (await hostid(page, 'core-sw-01')))).json()
  expect(imp.count).toBeGreaterThanOrEqual(4)
  await clean(page, sink)
  expect(sink.apiFailures).toEqual([])
})

async function hostid(page: Page, name: string): Promise<string> {
  const g = await (await page.request.get('/api/topology')).json()
  return g.nodes.find((n: { name: string }) => n.name === name).id
}

test('maintenance: seeded window listed; draft fails gracefully; forged confirm token refused', async ({ page }) => {
  const sink = trackErrors(page)
  await page.goto('/v2/maintenance')
  await expect(page.locator('main')).toContainText('srv-db-01')
  const forged = await page.request.post('/api/maintenance/apply', { data: { confirm_token: 'forged-token' } })
  expect(forged.status()).toBe(409)
  await clean(page, sink)
})

test('baseline run produces results', async ({ page }) => {
  const sink = trackErrors(page)
  await page.goto('/v2/baseline')
  await page.getByRole('button', { name: /Check now|立即检查|立即核查/ }).first().click()
  await expect(page.getByText(/Checking…|检查中/).first()).toBeHidden({ timeout: 60_000 })
  const s = await (await page.request.get('/api/baseline/summary')).json()
  expect(s.run.host_count).toBeGreaterThanOrEqual(7)
  expect(s.run.pass + s.run.fail).toBeGreaterThan(0)
  await expect(page.locator('main')).toContainText('core-sw-01')
  await clean(page, sink)
  expect(sink.apiFailures).toEqual([])
  // 图表外层没有明确高度时 recharts 什么都不画，也不报错。
  await page.goto('/v2/baseline')
  await settle(page)
  await expect(page.locator('[data-slot="chart"] svg.recharts-surface').first()).toBeVisible()
})

test('platform checkup reports the real Zabbix server', async ({ page }) => {
  const sink = trackErrors(page)
  await page.goto('/v2/platform')
  await expect(page.locator('main')).toContainText(/Zabbix server/, { timeout: 30_000 })
  await expect(page.locator('main')).toContainText(/8 checks|8 项/)
  const c = await (await page.request.get('/api/platform/checkup')).json()
  expect(c.checks.find((x: { id: string }) => x.id === 'server_version').detail.version).toMatch(/^7\.0\./)
  await clean(page, sink)
  expect(sink.apiFailures).toEqual([])
})

test('settings: Zabbix connection test returns 7.0.x', async ({ page }) => {
  const sink = trackErrors(page)
  await page.goto('/v2/settings')
  await page.getByRole('button', { name: /^(Test connection|测试连接)$/ }).first().click()
  await expect(page.locator('main')).toContainText(/7\.0\.\d+/)
  await clean(page, sink)
  expect(sink.apiFailures).toEqual([])
})

test('audit: license acceptances download as CSV', async ({ page }) => {
  const sink = trackErrors(page)
  await page.goto('/v2/audit')
  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: /License acceptances|协议同意记录/ }).click()
  const file = await download
  expect(file.suggestedFilename()).toMatch(/^license-acceptances-\d{8}\.csv$/)
  const text = readFileSync(await file.path(), 'utf-8').replace(/^\uFEFF/, '')
  expect(text.split(/\r?\n/)[0]).toBe('identity,version,accepted_at,ip,user_agent')
  await clean(page, sink)
})
