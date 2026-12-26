// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { canDo, useMe, type MeResponse, type Permission } from '@/lib/auth'
import { useT } from '@/lib/i18n'
import { commonCopy } from '@/locales/common'

export interface GateState {
  allowed: boolean
  /** 不允许时给人看的那句话；允许时是空串。 */
  reason: string
}

/** 只有管理员档才有的权限 —— 拒绝时说「需要管理员」，其余说「角色没有这项权限」。 */
const ADMIN_PERMS: ReadonlySet<Permission> = new Set([
  'kb.manage', 'config.manage', 'user.manage', 'license.manage',
])

/**
 * 这个账号能不能做 `perm`，只读 `/api/me` 下发的 permissions（docs/rbac.md）。
 *
 * `/api/me` 还没回来（`me == null`）时先放行 —— 否则每次进页面按钮都要先灰一下
 * 再亮；后端照样会拒。
 */
export function gateFor(
  me: Pick<MeResponse, 'permissions'> | null,
  perm: Permission,
): { allowed: boolean; reasonKey: 'adminOnlyAction' | 'noPermission' | null } {
  if (canDo(me, perm) !== false) return { allowed: true, reasonKey: null }
  return { allowed: false, reasonKey: ADMIN_PERMS.has(perm) ? 'adminOnlyAction' : 'noPermission' }
}

export function useGate(perm: Permission): GateState {
  const me = useMe()
  const c = useT(commonCopy)
  const { allowed, reasonKey } = gateFor(me, perm)
  return { allowed, reason: reasonKey ? c(reasonKey) : '' }
}

/**
 * 整页 / 整块挂不挂：true / false，`/api/me` 还没回来时是 null。
 *
 * 和 `gateFor` 的「先放行」相反，这里故意悲观：拿它决定要不要发只有这项权限
 * 才能调的请求。调用方在 null 时什么都别渲染、什么都别请求。
 */
export function useCanPage(perm: Permission): boolean | null {
  return canDo(useMe(), perm)
}
