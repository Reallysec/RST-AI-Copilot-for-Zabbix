// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useState } from 'react'
import { Link } from '@tanstack/react-router'

import { Badge } from '@/components/reui/badge'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { Button } from '@/components/ui/button'
import { api } from '@/lib/api'
import { adminApi } from '@/lib/api/admin'
import { useCan } from '@/lib/auth'
import { useT } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { componentsCopy } from '@/locales/components'

/*
 * 首页给管理员的「初始配置」，和 Elastic / Splunk / Prometheus / QRadar 同一套
 * （一步一格、「稍后」、必填项配完整块消失）。
 *
 * 一键安装（deploy.sh 不提问）之后，Zabbix 连接和大模型都在网页里配，这两项必填；
 * license 只显示状态（未激活 =「可选」），不挡完成 —— 社区版不需要 license。
 *
 * - Zabbix：`/readyz` 503 且 code 为 zabbix_not_configured 才算没配；填了但连不上
 *   算已配（那是 AppShell 顶部「连不上」提示的事）。
 * - 取不到状态的那一项按已完成算：宁可少提醒一次，也不要对着一台配好的机器一直喊。
 * - 「稍后」只在这个浏览器标签页里收起，下次打开还会出现。
 */
const DISMISS_KEY = 'rst.setupChecklist.dismissed'
const ACTIVATED = new Set(['valid', 'expiring', 'grace'])

/** license 为 null：这份构建不含企业版模块，没有激活这一步。 */
type Done = { zabbix: boolean; llm: boolean; license: boolean | null }

function readDismissed(): boolean {
  try {
    return sessionStorage.getItem(DISMISS_KEY) === '1'
  } catch {
    return false
  }
}

async function zabbixConfigured(): Promise<boolean> {
  try {
    const r = await fetch('/readyz')
    if (r.status !== 503) return true
    const body = (await r.json().catch(() => null)) as { detail?: { code?: string } } | null
    return body?.detail?.code !== 'zabbix_not_configured'
  } catch {
    return true
  }
}

export function SetupChecklist() {
  const t = useT(componentsCopy)
  const isAdmin = useCan('config.manage')
  const [done, setDone] = useState<Done | null>(null)
  const [dismissed, setDismissed] = useState(readDismissed)

  useEffect(() => {
    if (!isAdmin || dismissed) return
    let alive = true
    void Promise.all([
      zabbixConfigured(),
      adminApi.llmProviders().then((r) => r.providers.some((p) => p.enabled), () => true),
      api.licenseStatus().then((r) => (r.can_activate === false ? null : ACTIVATED.has(r.status)), () => false),
    ]).then(([zabbix, llm, license]) => {
      if (alive) setDone({ zabbix, llm, license })
    })
    return () => {
      alive = false
    }
  }, [isAdmin, dismissed])

  if (!isAdmin || dismissed || !done || (done.zabbix && done.llm)) return null
  const count = Number(done.zabbix) + Number(done.llm) + Number(done.license)

  const status = (ok: boolean, optional = false) => (
    <Badge size="sm" variant={ok ? 'success-light' : optional ? 'secondary' : 'warning-light'}>
      {ok ? t('setupDone') : optional ? t('setupOptional') : t('setupTodo')}
    </Badge>
  )
  const steps = [
    { title: t('setupZabbixTitle'), description: t('setupZabbixDesc'), href: '/settings', status: status(done.zabbix) },
    { title: t('setupLlmTitle'), description: t('setupLlmDesc'), href: '/ai-settings', status: status(done.llm) },
    ...(done.license === null ? [] : [
      { title: t('setupLicTitle'), description: t('setupLicDesc'), href: '/license', status: status(done.license, true) },
    ]),
  ]

  function dismiss() {
    try {
      sessionStorage.setItem(DISMISS_KEY, '1')
    } catch {
      /* private mode: dismissed for this render only */
    }
    setDismissed(true)
  }

  return (
    <Frame dense className="@container w-full">
      <FrameHeader className="flex-row items-center justify-between gap-2">
        <FrameTitle>
          {t('setupTitle')}
          <span className="ms-2 text-xs font-normal text-muted-foreground">
            {t('setupProgress', { done: count, total: steps.length })}
          </span>
        </FrameTitle>
        <Button variant="ghost" size="sm" onClick={dismiss}>
          {t('setupLater')}
        </Button>
      </FrameHeader>
      <FramePanel className="p-0">
        <ol className={cn('-mr-px -mb-px grid', steps.length === 2 ? '@lg:grid-cols-2' : '@lg:grid-cols-3')}>
          {steps.map((step, i) => (
            <li
              key={step.href}
              className="relative flex flex-col gap-1 border-r border-b px-5 py-4 transition-colors hover:bg-accent/40 has-focus-visible:bg-accent/40"
            >
              <div className="mb-1 flex items-center justify-between gap-2 text-sm text-muted-foreground tabular-nums">
                {i + 1}
                {step.status}
              </div>
              <Link to={step.href} className="text-sm font-medium outline-none after:absolute after:inset-0">
                {step.title}
              </Link>
              <p className="text-xs leading-relaxed text-muted-foreground">{step.description}</p>
            </li>
          ))}
        </ol>
      </FramePanel>
    </Frame>
  )
}
