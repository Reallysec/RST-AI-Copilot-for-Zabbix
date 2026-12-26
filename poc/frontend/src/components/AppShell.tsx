// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { Link, Outlet, useLocation } from '@tanstack/react-router'
import { useEffect, useState } from 'react'
import type { CSSProperties } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { ArrowRight01Icon } from '@hugeicons/core-free-icons'

import { UpdateNoticeHost } from '@/components/settings/update-notes'
import { UpgradeHost } from '@/components/license/upgrade-dialog'
import { syncHistoryFromServer } from '@/lib/history'
import { useT } from '@/lib/i18n'
import { syncPrefsFromServer } from '@/lib/prefs'
import { CommandPalette } from '@/components/CommandPalette'
import { ErrorBoundary } from '@/components/ErrorBoundary'
import { HistoryDrawer } from '@/components/HistoryDrawer'
import { AppHeader } from '@/components/shell/app-header'
import { AppSidebar } from '@/components/shell/app-sidebar'
import { SidebarToggle } from '@/components/shell/sidebar-toggle'
import { TopProgressBar } from '@/components/shell/top-progress-bar'
import { Button } from '@/components/ui/button'
import { SidebarInset, SidebarProvider } from '@/components/ui/sidebar'
import { Toaster } from '@/components/ui/sonner'
import { shellCopy } from '@/locales/shell'

/*
 * 应用外壳：顶栏横贯全宽，侧栏和正文在它下面左右排。
 *
 * 侧栏底色就是正文底色，靠一条边线分开；选中行是主色混 5% 的薄底。Zabbix 连不上的提示
 * 放在正文顶上，命令面板和历史抽屉也挂在这里。
 */
const SHELL_SIZES = {
  '--header-height': '50px',
  '--sidebar-width': '260px',
  '--sidebar-width-icon': '62px',
} as CSSProperties

export function AppShell() {
  const { pathname } = useLocation()

  useEffect(() => {
    // Pull cross-device history + UI prefs from the server into the local cache.
    void syncHistoryFromServer()
    void syncPrefsFromServer()
  }, [])

  return (
    <SidebarProvider
      style={SHELL_SIZES}
      className="flex-col [--sidebar-accent-foreground:var(--color-primary)] [--sidebar-accent:color-mix(in_oklab,var(--color-primary)_5%,transparent)] [--sidebar:var(--color-background)]"
    >
      {/* Outside the sidebar and the inset: the bar is fixed to the viewport
          and reports on the app, not on one column. */}
      <TopProgressBar />

      <AppHeader />

      <div className="flex min-w-0 flex-1">
        <AppSidebar />
        <SidebarToggle />

        {/* `min-w-0` 传进来而不是改 CLI 拥有的 `ui/sidebar.tsx`：flex 子项默认
            `min-width:auto`，宽表格会把内容列撑到比栏还宽，整页横滚。给回宽度
            控制权之后，表格在自己的滚动区里滚。 */}
        <SidebarInset className="min-w-0">
          <div className="flex min-w-0 flex-1 flex-col gap-4 p-4">
            <UpgradeHost />
            <UpdateNoticeHost />
            <ZabbixUnreachableBanner />
            {/* The boundary sits HERE, around the outlet, not around the router.
                A fallback replaces its children, so a boundary up there blanks
                the whole shell for the length of a chunk fetch.

                包在外面的 `Suspense` 拆了：路由器自己管每条路由的 chunk 等待（见
                router.tsx 里的 `defaultPendingComponent`，同样是 null：顶部进度条
                已经在报这段等待，空列中间闪 150ms 的 loader 只像卡顿）。 */}
            <ErrorBoundary resetKey={pathname}>
              <Outlet />
            </ErrorBoundary>
          </div>
        </SidebarInset>
      </div>

      <HistoryDrawer />
      <CommandPalette />
      {/* Mounted here rather than at the router root: the shell is the one place
          every signed-in screen passes through. */}
      <Toaster position="bottom-center" />
    </SidebarProvider>
  )
}

/*
 * Zabbix 连不上的提示：填过地址、但 `/readyz` 返回 503（不是 zabbix_not_configured）。
 * 还没配的情况由首页的「初始配置」卡片（home/SetupChecklist）引导，这里不重复喊。
 * `/readyz` 免鉴权免 license 闸；请求本身失败（网关没起来）不是这里要讲的事。
 *
 * 连不上时每换一页重查一次 —— 在设置页修好、走开以后横幅就该消失。
 * 人已经站在设置页上时不显示。
 */
function ZabbixUnreachableBanner() {
  const t = useT(shellCopy)
  const loc = useLocation()
  const [down, setDown] = useState(false)
  const key = down ? loc.pathname : 'ok'

  useEffect(() => {
    let alive = true
    void fetch('/readyz')
      .then(async (r) => {
        if (r.status !== 503) {
          if (alive && r.ok) setDown(false)
          return
        }
        const body = (await r.json().catch(() => null)) as { detail?: { code?: string } } | null
        if (alive) setDown(body?.detail?.code !== 'zabbix_not_configured')
      })
      .catch(() => {})
    return () => {
      alive = false
    }
  }, [key])

  if (!down || loc.pathname.startsWith('/settings')) return null
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-3 rounded-lg border border-warning/30 bg-warning/5 px-4 py-3"
    >
      <span className="block size-1.5 shrink-0 rounded-full bg-warning" aria-hidden="true" />
      <p className="flex-1 text-13 leading-[1.6] text-warning-foreground">{t('esNotReady')}</p>
      <Button variant="outline" size="sm" render={<Link to="/settings" />}>
        {t('goConfigure')}
        <HugeiconsIcon icon={ArrowRight01Icon} strokeWidth={2} className="size-3" />
      </Button>
    </div>
  )
}
