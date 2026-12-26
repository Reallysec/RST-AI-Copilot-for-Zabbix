// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useState } from 'react'
import { Link } from '@tanstack/react-router'
import { HugeiconsIcon, type IconSvgElement } from '@hugeicons/react'
import {
  AlertDiamondIcon, ArrowRight01Icon, PlugSocketIcon, ScrollTextIcon, WifiDisconnected01Icon,
} from '@hugeicons/core-free-icons'

import { Badge } from '@/components/reui/badge'
import { Frame, FrameFooter, FramePanel } from '@/components/reui/frame'
import { MetricPanel, type MetricCardData } from '@/components/metric-grid'
import { SeverityBadge } from '@/components/severity-badge'
import { api, type AnalysisSummary, type ApiError } from '@/lib/api'
import { kindLabel } from '@/lib/analysisFollowUp'
import { chatApi, type PostureSummary } from '@/lib/api/chat'
import { relTime } from '@/lib/chatTurns'
import { useT, uiLocale } from '@/lib/i18n'
import { chatCopy } from '@/locales/chat'

/*
 * 首页空态上的「网络运行概览」：四格指标（2×2），下面两张短表：
 * 最近的故障（点一条就把它问出去）和最近的分析记录。问出第一个问题后整块随空态消失。
 *
 * 数据：/api/posture/summary（24h，全部主机组，和「网络态势」页默认一致）+ /api/analysis。
 * 启用了主机组白名单时后端不给汇总全部组（group_required_by_whitelist），这时退到
 * 输入框选中的组，并在卡片上写明是哪个组。取不到写「—」和「读不到」，绝不写 0 ——
 * 0 在这里是「没有故障」的意思。
 */

/** 汇总全部主机组；白名单要求指定组时退到 `group`。scope = null 表示全部组。 */
async function loadPosture(group: string): Promise<{ summary: PostureSummary; scope: string | null }> {
  try {
    return { summary: await chatApi.posture(), scope: null }
  } catch (e) {
    const code = ((e as ApiError).body as { code?: unknown } | undefined)?.code
    if (code !== 'group_required_by_whitelist' || !group) throw e
    return { summary: await chatApi.posture(group), scope: group }
  }
}

type Load<T> = { data: T | null; error: boolean }

function useLoad<T>(fn: () => Promise<T>, dep: string): Load<T> {
  const [s, setS] = useState<Load<T>>({ data: null, error: false })
  useEffect(() => {
    let live = true
    setS({ data: null, error: false })
    fn()
      .then((data) => live && setS({ data, error: false }))
      .catch(() => live && setS({ data: null, error: true }))
    return () => {
      live = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- refetch only when the scope changes
  }, [dep])
  return s
}

export function OperatingOverview({ group, onAsk }: { group: string; onAsk: (q: string) => void }) {
  const t = useT(chatCopy)
  const posture = useLoad(() => loadPosture(group), group)
  // total 是归档里的总条数；records 只取 5 条给下面的短表，不能拿它的长度当总数。
  const analyses = useLoad<{ total: number; records: AnalysisSummary[] }>(() => api.analysisList({ limit: 5 }), '')
  const p = posture.data?.summary ?? null
  const scope = posture.data?.scope ?? null

  /* 读不到写「—」和「读不到」，还在取写「…」。0 在这里是「没有故障」的意思。 */
  const metric = (
    base: { title: string; href: string; icon: IconSvgElement },
    load: Load<unknown>,
    n: number | undefined,
    badge: NonNullable<MetricCardData['badge']>,
  ): MetricCardData => ({
    ...base,
    icon: <HugeiconsIcon icon={base.icon} strokeWidth={2} aria-hidden="true" />,
    value: load.error ? '—' : n === undefined ? '…' : n.toLocaleString(uiLocale()),
    badge: load.error ? { label: t('ovUnreadable'), tone: 'neutral' } : n === undefined ? undefined : badge,
    tone: !load.error && n && badge.tone !== 'neutral' ? badge.tone : undefined,
  })

  const cards: MetricCardData[] = [
    metric(
      { title: t('ovProblems'), icon: AlertDiamondIcon, href: '/alerts' }, posture, p?.problems.total,
      p && p.problems.unacknowledged > 0
        ? { label: t('ovUnacked', { n: p.problems.unacknowledged }), tone: 'destructive' }
        : { label: t('ovAllAcked'), tone: 'success' },
    ),
    metric(
      { title: t('ovUnreachable'), icon: WifiDisconnected01Icon, href: '/posture' }, posture, p?.hosts.unreachable,
      p && p.hosts.unreachable > 0
        ? { label: t('ovOfMonitored', { n: p.hosts.monitored }), tone: 'warning' }
        : { label: t('ovAllReachable'), tone: 'success' },
    ),
    metric(
      { title: t('ovFlapping'), icon: PlugSocketIcon, href: '/posture' }, posture, p?.top_flapping_interfaces.length,
      p && p.top_flapping_interfaces.length > 0
        ? { label: t('ovLast24h'), tone: 'warning' }
        : { label: t('ovStable'), tone: 'success' },
    ),
    metric(
      { title: t('ovAnalysis'), icon: ScrollTextIcon, href: '/analysis' }, analyses, analyses.data?.total,
      { label: t('ovReplayable'), tone: 'neutral' },
    ),
  ]

  const [now] = useState(Date.now)
  const recent = p?.recent_problems.slice(0, 5) ?? []
  const records = analyses.data?.records.slice(0, 3) ?? []

  return (
    <Frame dense className="@container w-full">
      <MetricPanel cards={cards} columns="grid-cols-2" />

      {(recent.length > 0 || records.length > 0) && (
        <FramePanel className="grid gap-4 @xl:grid-cols-2">
          {recent.length > 0 && (
            <section aria-labelledby="ov-recent-problems" className="min-w-0 space-y-1">
              <h3 id="ov-recent-problems" className="px-1.5 text-xs font-medium text-muted-foreground">
                {t('ovRecentProblems')}
              </h3>
              <ul>
                {recent.map((r) => (
                  <li key={r.eventid}>
                    <button
                      type="button"
                      onClick={() => onAsk(t('askAboutProblem', { host: r.host, name: r.name }))}
                      title={t('ovAskTitle')}
                      className="group flex w-full min-w-0 items-center gap-2 rounded-md px-1.5 py-1 text-left text-xs outline-none hover:bg-accent/50 focus-visible:ring-2 focus-visible:ring-ring/50"
                    >
                      <SeverityBadge severity={r.severity} />
                      <span className="min-w-0 flex-1 truncate">
                        <span className="text-muted-foreground">{r.host} · </span>
                        {r.name}
                      </span>
                      <span className="shrink-0 tabular-nums text-muted-foreground">
                        {relTime(r.clock * 1000, now, t)}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {records.length > 0 && (
            <section aria-labelledby="ov-recent-analysis" className="min-w-0 space-y-1">
              <h3 id="ov-recent-analysis" className="px-1.5 text-xs font-medium text-muted-foreground">
                {t('ovRecentAnalysis')}
              </h3>
              <ul>
                {records.map((r) => (
                  <li key={r.id}>
                    <Link
                      to="/analysis"
                      className="flex min-w-0 items-center gap-2 rounded-md px-1.5 py-1 text-xs outline-none hover:bg-accent/50 focus-visible:ring-2 focus-visible:ring-ring/50"
                    >
                      <Badge size="sm" variant="secondary">
                        {r.kind === 'triage' ? t('kindTriage') : r.kind === 'investigation' ? t('kindInvestigation') : kindLabel(r.kind)}
                      </Badge>
                      <span className="min-w-0 flex-1 truncate">{r.title}</span>
                      <span className="shrink-0 tabular-nums text-muted-foreground">
                        {relTime(r.created_at * 1000, now, t)}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </FramePanel>
      )}

      <FrameFooter className="flex flex-wrap items-center justify-between gap-2">
        {posture.data && (
          <span className="text-xs text-muted-foreground" data-testid="overview-scope">
            {scope ? t('ovScopeGroup', { group: scope }) : t('ovScopeAll')}
          </span>
        )}
        <Link
          to="/posture"
          className="inline-flex items-center gap-1 text-xs text-muted-foreground underline-offset-4 outline-none hover:text-foreground hover:underline focus-visible:underline"
        >
          {t('ovSeeAll')}
          <HugeiconsIcon icon={ArrowRight01Icon} strokeWidth={2} className="size-3" aria-hidden="true" />
        </Link>
      </FrameFooter>
    </Frame>
  )
}
