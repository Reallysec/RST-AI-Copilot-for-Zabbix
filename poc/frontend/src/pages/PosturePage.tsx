// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from '@tanstack/react-router'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  AlertCircleIcon,
  Loading03Icon,
  PauseIcon,
  PlayIcon,
  RefreshCwIcon,
  RouterIcon,
  ServerStack01Icon,
  ArrowDataTransferHorizontalIcon,
  WifiDisconnected01Icon,
} from '@hugeicons/core-free-icons'

import { api, type ApiError } from '@/lib/api'
import { alertsApi, postureApi, type PostureSummary, type RealtimeAlert } from '@/lib/api/alerts'
import { useT, uiLocale } from '@/lib/i18n'
import { severityLabel, SEVERITY_ORDER } from '@/lib/severity'
import { formatBucket, presetHours, urgentCount } from '@/lib/netFormat'
import { presetLabel } from '@/lib/timeRangePicker'
import { cn } from '@/lib/utils'
import { reduceRecentLoad } from '@/lib/alertsFeed'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { BlockError } from '@/components/shared/block-states'
import { MetricGrid, type MetricCardData } from '@/components/metric-grid'
import { TrendCard } from '@/components/charts/trend-card'
import { MixDonut } from '@/components/charts/mix-donut'
import { EntityList } from '@/components/shared/entity-list'
import { RecentAlertsGrid } from '@/components/posture/RecentAlertsGrid'
import { SeverityBadge } from '@/components/severity-badge'
import { PageHeader } from '@/components/shell/page-header'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { commonCopy } from '@/locales/common'
import { postureCopy } from '@/locales/posture'

/*
 * 网络态势 —— 值班的第一屏：**此刻**哪里坏了。
 *
 * 与运维报告的分界：报告是一段时间的**结论**（P95、MTTR、SLA，要生成、可归档）；
 * 这一页是此刻的**状态**，纯聚合、自动刷新、不调 LLM，挂在值班大屏上一天也没有代价。
 *
 * 每个数字都要能点进去：最吵的触发器带着 `?rule=` 跳实时告警，最新告警整行直达那一条。
 *
 * 从上到下：指标带、时间线和严重度占比、四张排行、最新告警。
 */

const REFRESH_MS = 30_000
const PRESETS = ['1h', '6h', '24h', '7d', '30d']
const RECENT_LIMIT = 10

/* 严重度在环形图里用自己的语义色刻度，不是调色板轮到哪个槽。 */
const SEV_FILL: Record<string, string> = {
  critical: 'var(--color-foreground)',
  high: 'var(--color-destructive)',
  medium: 'var(--color-warning)',
  low: 'var(--color-muted-foreground)',
  info: 'var(--color-info)',
}

interface Loadable<T> {
  data: T | null
  error: string | null
}

export function PosturePage() {
  const t = useT(postureCopy)
  const c = useT(commonCopy)
  const [preset, setPreset] = useState('24h')
  const [group, setGroup] = useState('')
  /* 自动刷新可暂停：正在看一张图的时候底下数字自己跳，比不刷新更烦人。 */
  const [live, setLive] = useState(true)
  const [groups, setGroups] = useState<string[]>([])
  const [summary, setSummary] = useState<Loadable<PostureSummary>>({ data: null, error: null })
  const [recent, setRecent] = useState<RealtimeAlert[]>([])
  const [recentFailed, setRecentFailed] = useState(false)
  const [refreshing, setRefreshing] = useState(false)
  const [lastAt, setLastAt] = useState<number | null>(null)
  /* 后端启用主机组白名单时不给看「全部」（400）：此时自动落到第一个组，也不再列「全部」。 */
  const [groupRequired, setGroupRequired] = useState(false)

  useEffect(() => {
    api
      .indices()
      .then((r) => setGroups(r.indices.map((i) => i.name)))
      .catch(() => setGroups([])) // 主机组列表只是筛选的便利；取不到就只剩「全部」
  }, [])

  /* 代次守卫：自动刷新和用户切时间窗会同时在飞，只认最后一次的结果。 */
  const reqRef = useRef(0)
  const reload = useCallback(async () => {
    const id = ++reqRef.current
    const fresh = () => id === reqRef.current
    setRefreshing(true)
    const hours = presetHours(preset)
    const since = new Date(Date.now() - hours * 3_600_000).toISOString()
    await Promise.all([
      postureApi
        .summary({ group: group || undefined, hours })
        .then((d) => fresh() && setSummary({ data: d, error: null }))
        // 取不到时保留上一次的数，同时把错误亮出来 —— 写成 0 会被读成「很太平」。
        .catch((e) => {
          if (!fresh()) return
          if (!group && (e as ApiError).status === 400) setGroupRequired(true)
          setSummary((s) => ({ data: s.data, error: (e as ApiError).message || c('failed') }))
        }),
      alertsApi
        .list({ limit: RECENT_LIMIT, since, group: group || undefined })
        .then((r) => {
          if (!fresh()) return
          const next = reduceRecentLoad([], { ok: true, alerts: r.alerts })
          setRecent(next.alerts)
          setRecentFailed(next.failed)
        })
        .catch(() => {
          if (!fresh()) return
          // 失败不等于「这段时间没有故障」。留着上一屏，并标明没刷新成。
          setRecent((prev) => reduceRecentLoad(prev, { ok: false }).alerts)
          setRecentFailed(true)
        }),
    ])
    if (!fresh()) return
    setLastAt(Date.now())
    setRefreshing(false)
  }, [preset, group, c])

  useEffect(() => {
    if (groupRequired && !group && groups.length) setGroup(groups[0])
  }, [groupRequired, group, groups])

  useEffect(() => {
    void reload()
  }, [reload])

  useEffect(() => {
    if (!live) return
    const timer = window.setInterval(() => void reload(), REFRESH_MS)
    return () => window.clearInterval(timer)
  }, [live, reload])

  const s = summary.data
  const urgent = urgentCount(s?.problems.by_severity)
  const links = s?.links
  const flapping = s?.top_flapping_interfaces ?? []
  const dash = (v: number | undefined) => (s && v !== undefined ? v.toLocaleString(uiLocale()) : '—')

  const cards: MetricCardData[] = [
    {
      title: t('kpiProblemsTitle'),
      detail: s ? t('kpiProblemsLabel', { n: s.problems.unacknowledged }) : '—',
      value: dash(s?.problems.total),
      icon: <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} aria-hidden="true" />,
      sparkline: (s?.timeline ?? []).map((p) => p.count),
      badge: s
        ? urgent > 0
          ? { label: t('kpiUrgentBadge', { n: urgent }), tone: 'destructive' }
          : { label: t('kpiClearBadge'), tone: 'success' }
        : undefined,
      tone: urgent > 0 ? 'destructive' : 'info',
    },
    {
      title: t('kpiUnreachableTitle'),
      detail: s ? t('kpiUnreachableLabel', { n: s.hosts.monitored }) : '—',
      value: dash(s?.unreachable_hosts.total),
      icon: <HugeiconsIcon icon={WifiDisconnected01Icon} strokeWidth={2} aria-hidden="true" />,
      badge: (s?.unreachable_hosts.total ?? 0) > 0 ? { label: t('kpiNeedsWork'), tone: 'warning' } : undefined,
      tone: (s?.unreachable_hosts.total ?? 0) > 0 ? 'warning' : 'success',
    },
    {
      title: t('kpiLinksTitle'),
      detail: !links
        ? '—'
        : links.total === 0
          ? t('kpiLinksNone')
          : t('kpiLinksLabel', { pct: links.threshold_pct, n: links.total }),
      value: links ? links.busy.toLocaleString(uiLocale()) : '—',
      icon: <HugeiconsIcon icon={ArrowDataTransferHorizontalIcon} strokeWidth={2} aria-hidden="true" />,
      badge: (links?.busy ?? 0) > 0 ? { label: t('kpiNeedsWork'), tone: 'warning' } : undefined,
      tone: (links?.busy ?? 0) > 0 ? 'warning' : 'success',
    },
    {
      title: t('kpiFlapTitle'),
      detail: t('kpiFlapLabel'),
      value: s ? flapping.length.toLocaleString(uiLocale()) : '—',
      icon: <HugeiconsIcon icon={RouterIcon} strokeWidth={2} aria-hidden="true" />,
      badge: flapping.length > 0 ? { label: t('kpiNeedsWork'), tone: 'warning' } : undefined,
      tone: flapping.length > 0 ? 'warning' : 'success',
    },
  ]

  const bucket = s?.window.bucket_seconds ?? 3600
  const sevSlices = [...SEVERITY_ORDER].reverse().map((k) => ({
    key: k,
    name: severityLabel(k),
    count: s?.problems.by_severity.find((b) => b.key === k)?.count ?? 0,
    color: SEV_FILL[k],
  })).filter((x) => x.count > 0)

  return (
    <div className="@container flex w-full flex-col gap-5">
      <PageHeader
        title={t('title')}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Select value={group} onValueChange={(v) => setGroup(v ?? '')}>
              <SelectTrigger aria-label={t('groupLabel')} className="max-w-56">
                <SelectValue>{(v: string | null) => v || t('groupAll')}</SelectValue>
              </SelectTrigger>
              <SelectContent>
                {!groupRequired && <SelectItem value="">{t('groupAll')}</SelectItem>}
                {groups.map((g) => (
                  <SelectItem key={g} value={g}>{g}</SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Select value={preset} onValueChange={(v) => setPreset(v ?? '24h')}>
              <SelectTrigger aria-label={t('rangeLabel')}>
                <SelectValue>{(v: string | null) => presetLabel(v ?? '24h')}</SelectValue>
              </SelectTrigger>
              <SelectContent>
                {PRESETS.map((p) => (
                  <SelectItem key={p} value={p}>{presetLabel(p)}</SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button variant="outline" size="sm" onClick={() => setLive((v) => !v)}>
              <HugeiconsIcon icon={live ? PauseIcon : PlayIcon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
              {live ? t('pause') : t('resume')}
            </Button>
            <Button variant="outline" size="sm" onClick={() => void reload()} disabled={refreshing}>
              <HugeiconsIcon
                icon={refreshing ? Loading03Icon : RefreshCwIcon}
                strokeWidth={2}
                className={cn('size-3.5', refreshing && 'animate-spin')}
                aria-hidden="true"
              />
              {c('refresh')}
            </Button>
          </div>
        }
      />

      {summary.error && (
        <Alert variant="destructive">
          <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" aria-hidden="true" />
          <AlertDescription>{summary.error}</AlertDescription>
        </Alert>
      )}

      {lastAt && (
        <p className="-mb-2 text-xs text-muted-foreground" aria-live="polite">
          {t('updatedAt', { time: new Date(lastAt).toLocaleTimeString(uiLocale()) })}
          {s?.events_truncated && <span className="ml-2 text-warning">{t('truncated')}</span>}
        </p>
      )}

      <section aria-label={t('secKpi')}>
        <MetricGrid cards={cards} />
      </section>

      <section aria-label={t('secTimeline')} className="grid auto-rows-fr items-stretch gap-5 @4xl:grid-cols-3">
        <div className="min-w-0 @4xl:col-span-2">
          <TrendCard
            className="h-full"
            title={t('timelineTitle')}
            points={(s?.timeline ?? []).map((p) => ({ period: formatBucket(p.ts, bucket), value: p.count }))}
            valueLabel={t('unitEvents')}
            empty={!s && summary.error ? summary.error : t('noEventsInWindow')}
          />
        </div>
        <div className="min-w-0">
          <MixDonut
            className="h-full"
            title={t('severityMix')}
            centerLabel={t('unitProblems')}
            slices={sevSlices}
            emptyText={!s && summary.error ? summary.error : t('noProblems')}
          />
        </div>
      </section>

      <section aria-label={t('secLists')} className="grid items-stretch gap-5 @4xl:grid-cols-2">
        <EntityList
          className="h-full min-w-0"
          title={t('noisyTitle')}
          rows={(s?.top_noisy_triggers ?? []).map((n) => ({
            id: n.triggerid,
            title: (
              <span className="flex min-w-0 items-center gap-2">
                <SeverityBadge severity={n.severity} />
                <span className="truncate" title={n.name}>{n.name}</span>
              </span>
            ),
            meta: t('noisyMeta', { host: n.host || '—', n: n.count.toLocaleString(uiLocale()) }),
            /* 带上触发器筛选跳过去 —— 这一格说的是「这个触发器太吵」，点进去就该只看它。 */
            action: (
              <Button variant="ghost" size="sm" aria-label={`${c('view')} ${n.name}`} render={<Link to="/alerts" search={{ rule: n.name }} />}>
                {c('view')}
              </Button>
            ),
          }))}
          footer={(s?.top_noisy_triggers ?? []).length === 0 ? <Muted>{t('noEventsInWindow')}</Muted> : undefined}
        />
        <EntityList
          className="h-full min-w-0"
          title={t('flapTitle')}
          rows={flapping.map((f) => ({
            id: `${f.hostid}-${f.triggerid}`,
            title: <span className="block truncate" title={f.name}>{f.name}</span>,
            meta: t('flapMeta', { host: f.host || '—', n: f.count }),
            action: (
              <Button variant="ghost" size="sm" aria-label={`${c('view')} ${f.name}`} render={<Link to="/alerts" search={{ rule: f.name }} />}>
                {c('view')}
              </Button>
            ),
          }))}
          footer={flapping.length === 0 ? <Muted>{t('flapEmpty')}</Muted> : undefined}
        />
        <EntityList
          className="h-full min-w-0"
          title={t('unreachableTitle')}
          rows={(s?.unreachable_hosts.hosts ?? []).map((h) => ({
            id: h.hostid,
            icon: <HugeiconsIcon icon={ServerStack01Icon} strokeWidth={2} aria-hidden="true" />,
            title: h.host,
            meta: h.reasons.map((r) => [r.type.toUpperCase(), r.ip, r.error].filter(Boolean).join(' · ')).join('；'),
          }))}
          footer={s && s.unreachable_hosts.total === 0 ? <Muted>{t('unreachableEmpty')}</Muted> : undefined}
        />
        <EntityList
          className="h-full min-w-0"
          title={t('busyLinksTitle')}
          rows={(links?.top ?? []).map((l) => ({
            id: `${l.hostid}-${l.interface}`,
            title: <span className="block truncate" title={l.name}>{l.name || l.interface}</span>,
            meta: l.host,
            action: <span className="font-mono text-sm tabular-nums text-warning">{l.util_pct}%</span>,
          }))}
          footer={links && links.busy === 0 ? <Muted>{t('busyLinksEmpty')}</Muted> : undefined}
        />
      </section>

      <section aria-label={t('recentTitle')} className="flex flex-col gap-3">
        {recentFailed && (
          <BlockError
            message={recent.length > 0 ? t('recentFailed') : t('recentFailedEmpty')}
            onRetry={() => void reload()}
          />
        )}
        {!(recentFailed && recent.length === 0) && (
          <RecentAlertsGrid alerts={recent} emptyText={t('noEventsInWindow')} />
        )}
      </section>
    </div>
  )
}

function Muted({ children }: { children: string }) {
  return <span className="text-13 text-muted-foreground">{children}</span>
}

export default PosturePage
