// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { request, type FullConfig } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import { dirname } from 'node:path'

import { ADMIN, STORAGE_STATE } from './_shared'

/* 用种子管理员登录一次，把 session cookie 存成 storageState 给所有用例复用。 */
export default async function globalSetup(config: FullConfig): Promise<void> {
  const baseURL = config.projects[0].use.baseURL as string
  const ctx = await request.newContext({ baseURL })
  const r = await ctx.post('/api/auth/login', { data: ADMIN })
  if (!r.ok()) throw new Error(`login failed: ${r.status()} ${await r.text()}`)
  mkdirSync(dirname(STORAGE_STATE), { recursive: true })
  await ctx.storageState({ path: STORAGE_STATE })
  await ctx.dispose()
}
