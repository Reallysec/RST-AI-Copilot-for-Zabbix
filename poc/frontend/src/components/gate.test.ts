// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import { gateFor } from '@/hooks/useGate'
import { canDo, type Permission } from '@/lib/auth'

/*
 * 权限闸的真值表。界面只读 `/api/me` 下发的 permissions，不在前端再写一份
 * 角色逻辑（docs/rbac.md §5）。这里的四个列表就是后端 permissions.py 对四个
 * 角色的输出。
 */

const viewerPerms: Permission[] = ['view', 'conversation.own', 'ai.use']
const analystPerms: Permission[] = [
  ...viewerPerms, 'problem.ack', 'notify.push', 'trigger.create', 'maintenance.apply',
  'script.execute', 'job.run', 'library.write',
]
const admin = { permissions: [...analystPerms, 'kb.manage', 'config.manage', 'user.manage', 'license.manage', 'audit.view'] as Permission[] }
const analyst = { permissions: analystPerms }
const viewer = { permissions: viewerPerms }
const auditor = { permissions: ['audit.view'] as Permission[] }

describe('canDo / useCan', () => {
  it('reads only the permission list', () => {
    expect(canDo(analyst, 'problem.ack')).toBe(true)
    expect(canDo(viewer, 'problem.ack')).toBe(false)
    expect(canDo(admin, 'config.manage')).toBe(true)
    expect(canDo(analyst, 'config.manage')).toBe(false)
  })

  it('auditor sees audit and nothing else', () => {
    expect(canDo(auditor, 'audit.view')).toBe(true)
    expect(canDo(auditor, 'view')).toBe(false)
    expect(canDo(auditor, 'ai.use')).toBe(false)
  })

  it('an override removing problem.ack from analyst shows up as a missing key', () => {
    const tightened = { permissions: analystPerms.filter((p) => p !== 'problem.ack') }
    expect(canDo(tightened, 'problem.ack')).toBe(false)
    expect(canDo(tightened, 'trigger.create')).toBe(true)
  })

  it('is null (do nothing) until /api/me resolves', () => {
    expect(canDo(null, 'view')).toBeNull()
  })

  it('tolerates a /api/me without the list (older gateway): nothing allowed', () => {
    expect(canDo({} as { permissions: Permission[] }, 'view')).toBe(false)
  })
})

describe('gateFor', () => {
  it('admin-only permissions say "needs an administrator"', () => {
    const g = gateFor(analyst, 'config.manage')
    expect(g.allowed).toBe(false)
    expect(g.reasonKey).toBe('adminOnlyAction')
  })

  it('other refusals say the role lacks the permission', () => {
    const g = gateFor(viewer, 'problem.ack')
    expect(g.allowed).toBe(false)
    expect(g.reasonKey).toBe('noPermission')
  })

  it('/api/me 还没回来时先放行，避免按钮先灰一下再亮', () => {
    expect(gateFor(null, 'config.manage').allowed).toBe(true)
  })

  it('放行时不带原因文案', () => {
    expect(gateFor(admin, 'config.manage').reasonKey).toBeNull()
  })
})
