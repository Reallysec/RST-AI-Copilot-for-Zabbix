// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { HugeiconsIcon } from '@hugeicons/react'
import {
  Activity02Icon, AiSearch02Icon, Analytics01Icon, BookOpen02Icon, CalendarClockIcon, FileTextIcon, KeyframesDoubleIcon,
  LinkSquare01Icon, Login01Icon, MinusSignCircleIcon, ScrollTextIcon,
  ShieldAlertIcon, TaskDone02Icon, Tick02Icon, UserGroupIcon, AiBrain01Icon, WorkHistoryIcon,
} from '@hugeicons/core-free-icons'

import { Badge } from '@/components/reui/badge'
import { Frame, FrameDescription, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { IconTile } from '@/components/reui/icon-tile'
import type { Edition, PaidFeature } from '@/lib/api'
import { useT } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { licenseCopy, type LicenseKey } from '@/locales/license'
import { upgradeCopy, type UpgradeKey } from '@/locales/upgrade'

/*
 * 版本对比 —— 每行左边是图标格 + 功能名，右边每档一格（打勾 / 减号 / 一个短值），
 * 外壳是 Frame。两档，底色面板落在**当前版本**那一列（试用落在企业版列），用
 * 主题色的浅底，不另起一套品牌色。
 *
 * 不标价：价格随地区和渠道变，写进界面迟早和官网对不上。
 */

const TIERS = ['community', 'enterprise'] as const
type Tier = (typeof TIERS)[number]

/** 免费、但单独占一行的 AI 功能。 */
type FreeEngine =
  | 'alert_triage' | 'alert_investigation' | 'detection_rule_copilot' | 'platform_ops_copilot' | 'reports'

/** 每格：true 打勾、false 减号、字符串直接显示。 */
type Cell = boolean | string

interface Row {
  id: string
  icon: typeof Tick02Icon
  label: string
  cells: Record<Tier, Cell>
}


function Mark({ cell, yes, no }: { cell: Cell; yes: string; no: string }) {
  if (typeof cell === 'string') return <span className="text-sm font-medium tabular-nums">{cell}</span>
  return cell ? (
    <span className="flex h-7 items-center text-primary [&_svg]:size-4.5">
      <span className="sr-only">{yes}</span>
      <HugeiconsIcon icon={Tick02Icon} strokeWidth={2.5} aria-hidden="true" />
    </span>
  ) : (
    <span className="flex h-7 items-center text-foreground/20 [&_svg]:size-3.5">
      <span className="sr-only">{no}</span>
      <HugeiconsIcon icon={MinusSignCircleIcon} strokeWidth={2} aria-hidden="true" />
    </span>
  )
}

export function EditionCompare({ edition }: { edition: Edition | null }) {
  const t = useT(licenseCopy)
  const u = useT(upgradeCopy)
  const current: Tier | null = edition === 'trial' ? 'enterprise' : edition
  const f = (id: PaidFeature | FreeEngine) => u(`fName_${id}` as UpgradeKey)

  const both = { community: true, enterprise: true }
  const ent = { community: false, enterprise: true }
  const unlimited = { community: t('cmpUnlimited'), enterprise: t('cmpUnlimited') }
  const rows: Row[] = [
    { id: 'base', icon: BookOpen02Icon, label: t('cmpBase'), cells: both },
    { id: 'users', icon: UserGroupIcon, label: t('cmpUsers'), cells: unlimited },
    { id: 'triage', icon: TaskDone02Icon, label: f('alert_triage'), cells: both },
    { id: 'investigation', icon: WorkHistoryIcon, label: f('alert_investigation'), cells: both },
    { id: 'rules', icon: ShieldAlertIcon, label: f('detection_rule_copilot'), cells: both },
    { id: 'platform', icon: Activity02Icon, label: f('platform_ops_copilot'), cells: both },
    { id: 'reports', icon: Analytics01Icon, label: f('reports'), cells: both },
    { id: 'agentic', icon: AiSearch02Icon, label: f('agentic_investigation'), cells: ent },
    { id: 'incident', icon: FileTextIcon, label: f('incident_report'), cells: ent },
    { id: 'scheduled', icon: CalendarClockIcon, label: f('scheduled_reports'), cells: ent },
    { id: 'sso', icon: Login01Icon, label: f('sso_oidc'), cells: ent },
    { id: 'audit', icon: ScrollTextIcon, label: f('audit_forwarding'), cells: ent },
    { id: 'failover', icon: KeyframesDoubleIcon, label: f('llm_failover'), cells: ent },
    { id: 'offline', icon: LinkSquare01Icon, label: f('offline_issuance'), cells: ent },
    { id: 'calls', icon: AiBrain01Icon, label: t('cmpModelCalls'), cells: unlimited },
  ]
  // 真正的 <table>：读屏能按「行 × 列」报出「单点登录 · 社区版 · 不包含」，原来的
  // div 网格只是一串没有关系的格子。当前版本那一列用每格的浅底标出。
  const colCls = (tier: Tier) => tier === current && 'bg-primary/5'
  // 窄屏（手机）：版本列至少 4.75rem、表头版本名用小一号字、功能图标收起 —— 否则英文下
  // 「Community」比列宽，版本名挤成一串。

  return (
    <Frame dense spacing="sm" className="flex w-full min-w-0 flex-col [--frame-panel-header-py-adjust:2px]">
      <FrameHeader className="gap-1">
        <FrameTitle id="edition-compare-title">{t('cmpTitle')}</FrameTitle>
        <FrameDescription>{t('cmpDesc')}</FrameDescription>
      </FrameHeader>
      <FramePanel className="bg-card px-5 py-4 shadow-none!">
        <table aria-labelledby="edition-compare-title" className="w-full table-fixed border-separate border-spacing-0">
          <colgroup>
            <col />
            {TIERS.map((tier) => <col key={tier} className="w-[max(4.75rem,18%)]" />)}
          </colgroup>
          <thead>
            <tr>
              <th scope="col" className="pb-2 text-left align-top text-sm font-medium text-muted-foreground">{t('cmpFeature')}</th>
              {TIERS.map((tier) => (
                <th key={tier} scope="col" className="pb-2 align-top font-normal">
                  <div className="flex flex-col items-center gap-1 text-center">
                    <span className={cn('text-xs font-medium @md:text-sm', tier === current ? 'text-foreground' : 'text-muted-foreground')}>
                      {t(`edition_${tier}` as LicenseKey)}
                    </span>
                    {tier === current && (
                      <Badge size="sm" variant="primary-light">{edition === 'trial' ? t('cmpTrialing') : t('cmpCurrent')}</Badge>
                    )}
                  </div>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => {
              const edge = cn('py-3', i > 0 && 'border-t')
              const last = i === rows.length - 1
              return (
                <tr key={row.id}>
                  <th scope="row" className={cn('pr-2 text-left font-normal', edge)}>
                    <div className="flex min-w-0 items-center gap-2.5">
                      <IconTile variant="frame" className="hidden border-0 bg-primary/5 [--icon-tile-icon-size:--spacing(3.5)] [--icon-tile-size:--spacing(7)] @md:inline-flex">
                        <HugeiconsIcon icon={row.icon} strokeWidth={2} aria-hidden="true" />
                      </IconTile>
                      <span className="min-w-0 text-xs font-medium hyphens-auto [overflow-wrap:anywhere] @md:text-sm">{row.label}</span>
                    </div>
                  </th>
                  {TIERS.map((tier) => (
                    <td
                      key={tier}
                      className={cn(edge, colCls(tier), tier === current && i === 0 && 'rounded-t-lg', tier === current && last && 'rounded-b-lg')}
                    >
                      <div className="flex items-center justify-center">
                        <Mark cell={row.cells[tier]} yes={t('cmpIncluded')} no={t('cmpNotIncluded')} />
                      </div>
                    </td>
                  ))}
                </tr>
              )
            })}
          </tbody>
        </table>
      </FramePanel>
    </Frame>
  )
}
