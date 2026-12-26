// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Permission } from '@/lib/auth'

/*
 * `rbac.role_overrides` 的读写（docs/rbac.md ¹ ²）。存成
 * "analyst:problem.ack,viewer:ai.use" —— 每一项是「从这个角色身上拿掉这项权限」。
 * 只能拿掉 REMOVABLE 里的，后端保存时同样校验，界面上也只给这几个开关。
 */

export type OverrideRole = 'analyst' | 'viewer'

export const REMOVABLE: Record<OverrideRole, Permission[]> = {
  analyst: ['problem.ack', 'trigger.create', 'maintenance.apply', 'script.execute'],
  viewer: ['ai.use'],
}

export function parseOverrides(raw: string): Set<string> {
  const out = new Set<string>()
  for (const item of raw.split(',')) {
    const [role = '', perm = ''] = item.trim().split(':').map((s) => s.trim())
    if ((REMOVABLE[role as OverrideRole] ?? []).includes(perm as Permission)) out.add(`${role}:${perm}`)
  }
  return out
}

/** 稳定顺序（按 REMOVABLE），同一组开关永远序列化成同一个字符串，脏值判断才准。 */
export function serializeOverrides(removed: Set<string>): string {
  return (Object.keys(REMOVABLE) as OverrideRole[])
    .flatMap((role) => REMOVABLE[role].map((p) => `${role}:${p}`))
    .filter((k) => removed.has(k))
    .join(',')
}

export function toggleOverride(raw: string, role: OverrideRole, perm: Permission, allowed: boolean): string {
  const set = parseOverrides(raw)
  const key = `${role}:${perm}`
  if (allowed) set.delete(key)
  else set.add(key)
  return serializeOverrides(set)
}
