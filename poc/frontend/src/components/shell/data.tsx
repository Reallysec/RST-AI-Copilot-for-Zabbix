// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { HugeiconsIcon } from '@hugeicons/react'
import { Activity02Icon, AiBrain01Icon, Analytics01Icon, BellRingIcon, BookOpen02Icon, CalendarSetting01Icon, CheckListIcon, DashboardSquare01Icon, HierarchySquare01Icon, LicenseIcon, ScrollTextIcon, Search02Icon, Sent02Icon, Settings01Icon, ShieldAlertIcon, ServerStack01Icon, Table01Icon, TaskDaily01Icon, TaskDone02Icon, UserGroupIcon, WorkHistoryIcon } from '@hugeicons/core-free-icons'
import type { ReactNode } from 'react'

import type { Permission } from '@/lib/auth'
import type { ShellKey } from '@/locales/shell'

/*
 * Icons are picked by measured extent, not by name. hugeicons draws each glyph
 * to its own bounds inside the 24 box, and the `size-4` the rail applies scales
 * the box, not the art — so a glyph drawn 10 units tall (`TrendingUpIcon`) sits
 * beside one drawn 21 units tall (`CheckListIcon`) and the rail reads as
 * two icon sizes. Everything here measures 19–21 on both axes. Before swapping
 * one in, measure it the same way rather than trusting that two names from the
 * same set are drawn alike.
 *
 * Extent is not the whole story: stroke density counts too. Baseline used to
 * carry `ClipboardCheckIcon`, which measures in range but stacks a frame, a
 * clip and a tick inside 18px — at rail size it reads a weight heavier than
 * every icon beside it, even though all 18 are drawn at `strokeWidth={2}`.
 * `CheckListIcon` is the same height with one layer fewer.
 *
 * Navigation data:
 * flat items carrying their own icon element, grouped, plus a secondary set
 * pinned to the bottom of the rail.
 *
 * Any number of groups renders through the same component. The secondary set
 * holds the administrative destination: something an operator visits
 * occasionally, not the one they work in.
 *
 * 侧栏原来有 16 条，一屏装不下也读不完。现在**两层**：侧栏只放「一天要开几次」
 * 的入口，同一件事的其它面搬进页面顶部的横向标签（见 NAV_TABS 与 page-tabs.tsx，
 * 版式照「投递与通知」页里那三个页签）。路由一条没动，每个标签仍是自己的 URL ——
 * 深链、命令面板、e2e 都不用跟着改。
 */

export type NavItem = {
  id: string
  /** 文案键，不是文案本身。渲染的地方 t(item.label) —— 导航是全站唯一一处
      「同一个名字在四个组件里出现」的地方，存成中文就得翻四遍。 */
  label: ShellKey
  href: string
  icon: ReactNode
  /** Exact match only. Used for "/" so every route does not light it up. */
  exact?: boolean
  /** 看得到这一条要的权限（docs/rbac.md）。缺省 `view`。没有就不出现在侧栏、
      标签和命令面板里 —— 审计员因此只看到审计。 */
  perm?: Permission
}

export function navAllowed(item: NavItem, perms: readonly string[]): boolean {
  return perms.includes(item.perm ?? 'view')
}

/** 侧栏次级入口：族长看不到时，换成同族第一条看得到的（审计员 → 审计）。 */
export function secondaryFor(perms: readonly string[]): NavItem[] {
  return NAV_SECONDARY.map((item) => {
    if (navAllowed(item, perms)) return item
    const family = NAV_TABS.find((g) => g.items[0]?.href === item.href)
    return family?.items.find((i) => navAllowed(i, perms))
  }).filter((i): i is NavItem => !!i)
}

export type NavGroup = { id: string; label?: ShellKey; items: NavItem[] }

/* 既进侧栏又是标签族的族长，两处引用同一个对象 —— 名字和图标只写一次。 */
const POSTURE: NavItem = { id: 'posture', label: 'navPosture', href: '/posture', icon: <HugeiconsIcon icon={DashboardSquare01Icon} strokeWidth={2} aria-hidden="true" /> }
const ANALYSIS: NavItem = { id: 'analysis', label: 'navAnalysis', href: '/analysis', icon: <HugeiconsIcon icon={WorkHistoryIcon} strokeWidth={2} aria-hidden="true" /> }
const SETTINGS: NavItem = { id: 'settings', label: 'navSettings', href: '/settings', icon: <HugeiconsIcon icon={Settings01Icon} strokeWidth={2} aria-hidden="true" />, perm: 'config.manage' }
const PLATFORM: NavItem = { id: 'platform', label: 'navPlatform', href: '/platform', icon: <HugeiconsIcon icon={Activity02Icon} strokeWidth={2} aria-hidden="true" /> }

/*
 * Zabbix 版面向网络运维。值班动线：先看网络此刻
 * 哪里在烧（网络态势）→ 对话追问 → 回看分析过什么 → 告警风暴收敛 → 把结论固化成
 * 触发器 / 监控配置 → 定期巡检 → 计划内变更走维护窗口。
 */
export const NAV_GROUPS: NavGroup[] = [
  {
    id: 'ops',
    label: 'groupOps',
    items: [
      POSTURE,
      { id: 'chat', label: 'navChat', href: '/', icon: <HugeiconsIcon icon={Search02Icon} strokeWidth={2} aria-hidden="true" />, exact: true },
      ANALYSIS,
      { id: 'triage', label: 'navTriage', href: '/triage', icon: <HugeiconsIcon icon={TaskDone02Icon} strokeWidth={2} aria-hidden="true" /> },
      { id: 'rules', label: 'navRules', href: '/detection-rules', icon: <HugeiconsIcon icon={ShieldAlertIcon} strokeWidth={2} aria-hidden="true" /> },
      { id: 'inspection', label: 'navInspection', href: '/inspection', icon: <HugeiconsIcon icon={TaskDaily01Icon} strokeWidth={2} aria-hidden="true" /> },
      { id: 'maintenance', label: 'navMaintenance', href: '/maintenance', icon: <HugeiconsIcon icon={CalendarSetting01Icon} strokeWidth={2} aria-hidden="true" /> },
    ],
  },
  {
    // 不是今天要处置的事，是处置时要查的依据。
    id: 'reference',
    label: 'groupReference',
    items: [
      { id: 'fields', label: 'navFields', href: '/field-dictionary', icon: <HugeiconsIcon icon={Table01Icon} strokeWidth={2} aria-hidden="true" /> },
      { id: 'kb', label: 'navKb', href: '/knowledge-base', icon: <HugeiconsIcon icon={BookOpen02Icon} strokeWidth={2} aria-hidden="true" /> },
      { id: 'assets', label: 'navAssets', href: '/asset-identity', icon: <HugeiconsIcon icon={ServerStack01Icon} strokeWidth={2} aria-hidden="true" />, perm: 'config.manage' },
      { id: 'baseline', label: 'navBaseline', href: '/baseline', icon: <HugeiconsIcon icon={CheckListIcon} strokeWidth={2} aria-hidden="true" /> },
      { id: 'topology', label: 'navTopology', href: '/topology', icon: <HugeiconsIcon icon={HierarchySquare01Icon} strokeWidth={2} aria-hidden="true" /> },
    ],
  },
]

/* 平台体检在上、设置在下：前者是每周会开的（体检、审计、通道），后者是装完
   基本不动的。 */
export const NAV_SECONDARY: NavItem[] = [PLATFORM, SETTINGS]

/*
 * 页面顶部的横向标签族。族里第一条是族长（侧栏上露出来的那条），点进去之后整族
 * 都在顶上排开。分族的依据是「同一件事的不同面」：
 *   网络态势   此刻在烧什么 / 逐条故障 / 一段时间的结论。
 *   设置       接哪个 Zabbix、谁能进来、模型怎么调、授权到哪天。
 *   平台体检   Zabbix 与网关跑得怎么样，以及东西怎么发出去。
 */
export const NAV_TABS: NavGroup[] = [
  {
    id: 'posture',
    items: [
      POSTURE,
      { id: 'alerts', label: 'navAlerts', href: '/alerts', icon: <HugeiconsIcon icon={BellRingIcon} strokeWidth={2} aria-hidden="true" /> },
      { id: 'reports', label: 'navReports', href: '/reports', icon: <HugeiconsIcon icon={Analytics01Icon} strokeWidth={2} aria-hidden="true" /> },
    ],
  },
  {
    id: 'settings',
    items: [
      SETTINGS,
      { id: 'users', label: 'navUsers', href: '/users', icon: <HugeiconsIcon icon={UserGroupIcon} strokeWidth={2} aria-hidden="true" />, perm: 'user.manage' },
      { id: 'ai', label: 'navAi', href: '/ai-settings', icon: <HugeiconsIcon icon={AiBrain01Icon} strokeWidth={2} aria-hidden="true" />, perm: 'config.manage' },
      { id: 'license', label: 'navLicense', href: '/license', icon: <HugeiconsIcon icon={LicenseIcon} strokeWidth={2} aria-hidden="true" />, perm: 'license.manage' },
    ],
  },
  {
    id: 'platform',
    items: [
      PLATFORM,
      { id: 'audit', label: 'navAudit', href: '/audit', icon: <HugeiconsIcon icon={ScrollTextIcon} strokeWidth={2} aria-hidden="true" />, perm: 'audit.view' },
      { id: 'notify', label: 'navNotify', href: '/notify', icon: <HugeiconsIcon icon={Sent02Icon} strokeWidth={2} aria-hidden="true" /> },
    ],
  },
]

/*
 * Every destination the shell knows about —— 命令面板和面包屑都读这份。
 * 标签族里的目的地也要在册：它们不在侧栏上，⌘K 就是找到它们最快的路。
 * 族长同时出现在两处，按 href 去重。
 */
export const ALL_NAV: NavItem[] = [
  ...NAV_GROUPS.flatMap((g) => g.items),
  ...NAV_SECONDARY,
  ...NAV_TABS.flatMap((g) => g.items),
].filter((item, i, all) => all.findIndex((o) => o.href === item.href) === i)
