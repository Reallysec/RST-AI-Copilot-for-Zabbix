// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { ReactNode } from 'react'
import { Link } from '@tanstack/react-router'

import { Badge, type BadgeProps } from '@/components/reui/badge'
import { Frame, FramePanel } from '@/components/reui/frame'
import { cn } from '@/lib/utils'

/*
 * 全站的指标带：几个数字放在同一块面板里，用细线隔开。
 * 读的顺序是 名称 → 数字 → 说明；要处理的那一格只给图标和徽标上色。
 */

export type MetricTone = 'success' | 'info' | 'warning' | 'destructive'

export interface MetricCardData {
  title: string
  value: string
  /** 跟在数字后面的次要部分，如「 / 291」「%」。 */
  valueSuffix?: string
  detail?: string
  /** 第二行说明。 */
  hint?: string
  icon?: ReactNode
  badge?: { label: string; tone: MetricTone | 'neutral' }
  /** 按时间排列的计数，画成说明右边的小折线。 */
  sparkline?: number[]
  tone?: MetricTone
  /** 给了就整格可点。 */
  href?: string
}

/* 正常状态不上色，免得四格一片绿，真正出事的那格反而不显眼。 */
const ALERT_TEXT: Partial<Record<MetricTone, string>> = {
  warning: 'text-warning',
  destructive: 'text-destructive',
}

const BADGE_VARIANT: Record<MetricTone | 'neutral', BadgeProps['variant']> = {
  success: 'success-light',
  info: 'info-light',
  warning: 'warning-light',
  destructive: 'destructive-light',
  neutral: 'secondary',
}

/* 列数跟着格子数走：三格不该排成 2 + 1，落单的那格像是少加载了一个。 */
const COLUMNS: Record<number, string> = {
  1: '',
  2: '@md:grid-cols-2',
  3: '@xl:grid-cols-3',
  4: '@md:grid-cols-2 @4xl:grid-cols-4',
}

export function MetricGrid({ cards }: { cards: MetricCardData[] }) {
  return (
    <Frame dense className="w-full min-w-0">
      <MetricPanel cards={cards} columns={COLUMNS[cards.length] ?? COLUMNS[4]} />
    </Frame>
  )
}

/** 只有面板、没有外框，给已经在 Frame 里的地方用。 */
export function MetricPanel({ cards, columns }: { cards: MetricCardData[]; columns: string }) {
  return (
    <FramePanel className="@container p-0">
      {/* 每格画自己的右线和下线，外侧那一圈用负边距推到面板外裁掉。 */}
      <dl className={cn('-mr-px -mb-px grid', columns)}>
        {cards.map((m) => (
          <Metric key={m.title} metric={m} />
        ))}
      </dl>
    </FramePanel>
  )
}

function Metric({ metric: m }: { metric: MetricCardData }) {
  const accent = (m.tone && ALERT_TEXT[m.tone]) ?? 'text-muted-foreground'
  return (
    <div
      className={cn(
        'relative flex min-w-0 flex-col border-r border-b px-5 py-4',
        m.href && 'transition-colors hover:bg-accent/40 has-focus-visible:bg-accent/40',
      )}
    >
      <dt className="flex min-w-0 items-center gap-2 text-sm text-muted-foreground">
        {m.icon ? (
          <span className={cn('shrink-0 [&_svg]:size-4', accent)}>{m.icon}</span>
        ) : (
          m.tone && m.tone in ALERT_TEXT && <span className={cn('size-1.5 shrink-0 rounded-full bg-current', accent)} />
        )}
        {m.href ? (
          <Link to={m.href as never} className="truncate outline-none after:absolute after:inset-0">{m.title}</Link>
        ) : (
          <span className="truncate">{m.title}</span>
        )}
      </dt>
      <dd className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="text-3xl leading-9 font-semibold tracking-tight tabular-nums">
          {m.value}
          {m.valueSuffix && <span className="text-lg font-medium text-muted-foreground">{m.valueSuffix}</span>}
        </span>
        {m.badge && <Badge variant={BADGE_VARIANT[m.badge.tone]}>{m.badge.label}</Badge>}
      </dd>
      <dd className="mt-1 flex items-end gap-3 text-xs text-muted-foreground">
        <div className="min-w-0 flex-1 space-y-1 break-words">
          {m.detail && <p>{m.detail}</p>}
          {m.hint && <p>{m.hint}</p>}
        </div>
        <Sparkline values={m.sparkline} className={accent} />
      </dd>
    </div>
  )
}

function Sparkline({ values = [], className }: { values?: number[]; className: string }) {
  const peak = Math.max(0, ...values)
  // 全是 0 时画出来是一条贴底的线，像有数据，所以不画。
  if (values.length < 2 || peak === 0) return null
  const line = values.map((v, i) => `${(i / (values.length - 1)) * 100},${31 - (v / peak) * 28}`).join(' ')
  return (
    <svg
      viewBox="0 0 100 32"
      preserveAspectRatio="none"
      aria-hidden="true"
      className={cn('h-8 w-20 shrink-0', className)}
    >
      <polygon points={`0,32 ${line} 100,32`} className="fill-current opacity-10" />
      <polyline points={line} fill="none" stroke="currentColor" strokeWidth={1.5} strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
    </svg>
  )
}
