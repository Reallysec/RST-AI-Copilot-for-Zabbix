// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { expect, type Browser, type BrowserContext, type Page, type TestInfo } from '@playwright/test'

/* 与 src/routes/_app/*.tsx 一致（/v2/ 下）。`widget` = 页面加载完后必须可见的关键文本。 */
export interface RouteDef {
  path: string
  name: string
  widget: RegExp
}

export const ROUTES: RouteDef[] = [
  { path: '/v2/', name: 'chat', widget: /.+/ },
  { path: '/v2/posture', name: 'posture', widget: /core-sw-01/ },
  { path: '/v2/alerts', name: 'alerts', widget: /core-sw-01/ },
  { path: '/v2/reports', name: 'reports', widget: /.+/ },
  { path: '/v2/triage', name: 'triage', widget: /.+/ },
  { path: '/v2/analysis', name: 'analysis', widget: /.+/ },
  { path: '/v2/detection-rules', name: 'detection-rules', widget: /.+/ },
  { path: '/v2/maintenance', name: 'maintenance', widget: /srv-db-01/ },
  { path: '/v2/platform', name: 'platform', widget: /Zabbix server/ },
  { path: '/v2/baseline', name: 'baseline', widget: /core-sw-01|access-sw-0/ },
  { path: '/v2/asset-identity', name: 'asset-identity', widget: /core-sw-01/ },
  { path: '/v2/topology', name: 'topology', widget: /access-sw-01/ },
  { path: '/v2/field-dictionary', name: 'field-dictionary', widget: /Item dictionary|监控项字典/ },
  { path: '/v2/knowledge-base', name: 'knowledge-base', widget: /.+/ },
  { path: '/v2/inspection', name: 'inspection', widget: /.+/ },
  { path: '/v2/settings', name: 'settings', widget: /Zabbix/ },
  { path: '/v2/users', name: 'users', widget: /admin/ },
  { path: '/v2/ai-settings', name: 'ai-settings', widget: /.+/ },
  { path: '/v2/license', name: 'license', widget: /Community|社区|License/i },
  { path: '/v2/audit', name: 'audit', widget: /admin/ },
  { path: '/v2/notify', name: 'notify', widget: /.+/ },
  { path: '/v2/profile', name: 'profile', widget: /admin/ },
  { path: '/v2/preferences', name: 'preferences', widget: /.+/ },
  { path: '/v2/conversations', name: 'conversations', widget: /.+/ },
]

export const ADMIN = { username: 'admin', password: process.env.RST_E2E_ADMIN_PASSWORD || 'Admin@123' }
export const STORAGE_STATE = 'e2e/.auth/admin.json'

/*
 * 预期内的 /api 失败：LLM 不可用（无有效 key）时 LLM 端点返回 502/503；
 * KB 未配嵌入端点时 503。其余 4xx/5xx 一律算失败。
 */
export const EXPECTED_API_FAILURE = (url: string, status: number): boolean =>
  (status === 502 || status === 503) &&
  /\/api\/(kb|rag|llm|chat|ask|suggest|explain|summar|insight|ai)/.test(url)

export interface ErrorSink {
  pageErrors: string[]
  consoleErrors: string[]
  apiFailures: string[]
}

/** 未捕获异常 + console.error + 失败的 /api 响应。必须在 goto 之前调用。 */
export function trackErrors(page: Page): ErrorSink {
  const sink: ErrorSink = { pageErrors: [], consoleErrors: [], apiFailures: [] }
  page.on('pageerror', (e) => sink.pageErrors.push(e.message))
  page.on('console', (m) => {
    if (m.type() !== 'error') return
    const t = m.text()
    // 浏览器为每个非 2xx 响应打的网络日志 —— 由 apiFailures 判定，不重复计。
    if (/Failed to load resource/.test(t)) return
    sink.consoleErrors.push(t)
  })
  page.on('response', (r) => {
    const url = r.url()
    if (!url.includes('/api/') || r.status() < 400) return
    if (EXPECTED_API_FAILURE(url, r.status())) return
    sink.apiFailures.push(`${r.status()} ${r.request().method()} ${url.replace(/^https?:\/\/[^/]+/, '')}`)
  })
  return sink
}

export function isMobile(info: TestInfo): boolean {
  return info.project.name === 'mobile'
}

export async function setTheme(page: Page, theme: 'light' | 'dark'): Promise<void> {
  await page.addInitScript((t) => {
    try {
      localStorage.setItem('rst-theme', t)
    } catch {
      /* ignore */
    }
  }, theme)
}

/** 等页面的数据请求落定（SSE 长连不会让 networkidle 永远不到——用短超时兜底）。 */
export async function settle(page: Page): Promise<void> {
  await page.waitForLoadState('networkidle', { timeout: 8000 }).catch(() => {})
}


/*
 * 真实多用户：用管理员会话建 / 删账号，再用新浏览器上下文以该账号登录。
 */
export const E2E_PASSWORD = 'E2e-pass-123'

export async function ensureUser(page: Page, username: string, role: string): Promise<void> {
  await page.request.delete(`/api/users/${encodeURIComponent(username)}`)
  const r = await page.request.post('/api/users', { data: { username, password: E2E_PASSWORD, role } })
  expect(r.status(), await r.text()).toBe(200)
}

export async function deleteUser(page: Page, username: string): Promise<void> {
  await page.request.delete(`/api/users/${encodeURIComponent(username)}`)
}

/** Log in through the login page. */
export async function loginAs(
  browser: Browser, username: string,
): Promise<{ context: BrowserContext; page: Page }> {
  const context = await browser.newContext()
  const page = await context.newPage()
  await page.goto('/v2/login')
  await page.locator('#username').fill(username)
  await page.locator('#password').fill(E2E_PASSWORD)
  await page.getByRole('button', { name: /^(Sign in|登录)$/ }).click()
  await page.waitForURL((u) => !u.pathname.endsWith('/login'))
  return { context, page }
}
