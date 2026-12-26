// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { Link, useLocation } from '@tanstack/react-router'

import {
  SidebarGroup, SidebarGroupLabel, SidebarMenu, SidebarMenuButton, SidebarMenuItem,
} from '@/components/ui/sidebar'
import { useMe } from '@/lib/auth'
import { useT } from '@/lib/i18n'
import { shellCopy } from '@/locales/shell'

import { NAV_GROUPS, navAllowed, secondaryFor, type NavGroup } from './data'
import { isNavActive } from './nav-active'

/* 侧栏的全部分组：业务分组在前，「管理」在最后。没有权限看的条目不显示，
   一条都不剩的分组连标题一起去掉。 */
export function NavMenu() {
  const t = useT(shellCopy)
  const { pathname } = useLocation()
  const perms = useMe()?.permissions ?? []

  const groups: NavGroup[] = [
    ...NAV_GROUPS.map((g) => ({ ...g, items: g.items.filter((item) => navAllowed(item, perms)) })),
    { id: 'admin', label: 'groupAdmin', items: secondaryFor(perms) },
  ]

  return groups.filter((g) => g.items.length > 0).map((g) => (
    <SidebarGroup key={g.id}>
      {g.label && (
        <SidebarGroupLabel className="group-data-[collapsible=icon]:hidden">{t(g.label)}</SidebarGroupLabel>
      )}
      <SidebarMenu>
        {g.items.map((item) => (
          <SidebarMenuItem key={item.id}>
            <SidebarMenuButton
              isActive={isNavActive(pathname, item)}
              tooltip={t(item.label)}
              render={<Link to={item.href as never} />}
            >
              {item.icon}
              <span>{t(item.label)}</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
        ))}
      </SidebarMenu>
    </SidebarGroup>
  ))
}
