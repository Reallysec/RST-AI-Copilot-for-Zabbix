// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  AlertCircleIcon,
  ArrowDataTransferHorizontalIcon,
  ArrowLeft01Icon,
  CheckIcon,
  ChevronDownIcon,
  ChevronRightIcon,
  Clock01Icon,
  CopyIcon,
  Download01Icon,
  FileTextIcon,
  Loading03Icon,
  RefreshCwIcon,
  TriangleAlertIcon,
  WifiConnected01Icon,
} from '@hugeicons/core-free-icons'

import type { ApiError, InspectionReport, InspectionReportRow } from '@/lib/api'
import {
  reportsApi,
  type ArchivedReportRow,
  type AuditSummary,
  type LinkRow,
  type ReportData,
  type ReportPeriod,
  type SlaReport,
  type SlaRow,
} from '@/lib/api/reports'
import { useGate } from '@/hooks/useGate'
import { useT, type Translate, uiLocale } from '@/lib/i18n'
import { downloadText, foldZabbixSeverity, formatBps, formatDuration, zabbixSeverityKey } from '@/lib/netFormat'
import { severityLabel } from '@/lib/severity'
import { formatTs } from '@/lib/alertsFeed'
import { cn } from '@/lib/utils'
import { commonCopy } from '@/locales/common'
import { reportsCopy, type ReportsKey } from '@/locales/reports'
import { GateNotice } from '@/components/gated-button'
import { HintTip } from '@/components/hint-tip'
import { Markdown } from '@/components/markdown'
import { SeverityBadge } from '@/components/severity-badge'
import { MixDonut, type DonutSlice } from '@/components/charts/mix-donut'
import { MetricGrid, type MetricCardData } from '@/components/metric-grid'
import { Alert, AlertDescription, AlertTitle } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import { Frame, FrameDescription, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { BlockError, BlockLoading } from '@/components/shared/block-states'
import { PageHeader } from '@/components/shell/page-header'
import { EnterpriseNotice } from '@/components/license/enterprise-notice'
import { useEntitlements } from '@/lib/entitlements'
import { Button } from '@/components/ui/button'
import { Pill } from '@/components/ui/Pill'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

/*
 * 运维报告 —— 一段时间的**结论**（与网络态势那一页的「此刻状态」分开）。
 *
 *   运维报告  POST /api/reports/generate：链路容量（P95、Top-N、≥阈值、跑满预测）、
 *             故障统计（MTTA/MTTR、Top 触发器/设备）、可用性、月报带 SLA，AI 用量作附录；
 *             下面是定时报告的归档（/api/reports/history）。
 *   SLA       GET /api/reports/sla：Zabbix sla.getsli，可选单个 SLA。
 *   巡检报告  /api/inspection/reports：定期巡检的历史。
 */

type Tab = 'ops' | 'sla' | 'inspection'

const PERIODS: Array<{ key: ReportPeriod; name: ReportsKey; hint: ReportsKey }> = [
  { key: 'daily', name: 'periodDaily', hint: 'periodDailyHint' },
  { key: 'weekly', name: 'periodWeekly', hint: 'periodWeeklyHint' },
  { key: 'monthly', name: 'periodMonthly', hint: 'periodMonthlyHint' },
]

const SEV_FILL: Record<string, string> = {
  critical: 'var(--color-foreground)',
  high: 'var(--color-destructive)',
  medium: 'var(--color-warning)',
  low: 'var(--color-muted-foreground)',
  info: 'var(--color-info)',
}

const FRAME = 'flex w-full min-w-0 flex-col [--frame-panel-header-py-adjust:2px]'
const PANEL = 'bg-card shadow-none!'

export function ReportsPage() {
  const t = useT(reportsCopy)
  const [tab, setTab] = useState<Tab>('ops')
  return (
    <div className="@container flex w-full flex-col gap-5">
      <PageHeader title={t('title')} />
      <Tabs value={tab} onValueChange={(v) => setTab(v as Tab)} className="gap-5">
        <TabsList>
          <TabsTrigger value="ops">{t('tabOps')}</TabsTrigger>
          <TabsTrigger value="sla">{t('tabSla')}</TabsTrigger>
          <TabsTrigger value="inspection">{t('tabInspection')}</TabsTrigger>
        </TabsList>
        <TabsContent value="ops" className="flex flex-col gap-5">
          <OpsReport />
        </TabsContent>
        <TabsContent value="sla" className="flex flex-col gap-5">
          <SlaPanel />
        </TabsContent>
        <TabsContent value="inspection" className="flex flex-col gap-5">
          <InspectionReports />
        </TabsContent>
      </Tabs>
    </div>
  )
}

export default ReportsPage

/* ---------------- 运维报告 ---------------- */

function OpsReport() {
  const t = useT(reportsCopy)
  const c = useT(commonCopy)
  // 生成是 POST，只读账号会被后端拦（viewer）；按钮跟着灰掉并说明原因。
  const gate = useGate('view')
  const [period, setPeriod] = useState<ReportPeriod | null>(null)
  const [data, setData] = useState<ReportData | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // 竞态：慢的旧周期请求不能盖掉新周期的结果。
  const reqRef = useRef(0)

  async function generate(p: ReportPeriod) {
    if (!gate.allowed) return
    const id = ++reqRef.current
    setPeriod(p)
    setLoading(true)
    setError(null)
    try {
      const r = await reportsApi.generate(p)
      if (id === reqRef.current) setData(r)
    } catch (e) {
      if (id === reqRef.current) setError((e as ApiError).message || c('failed'))
    } finally {
      if (id === reqRef.current) setLoading(false)
    }
  }

  return (
    <>
      <section aria-label={t('secPeriod')} className="space-y-3">
        <GateNotice gate="view" />
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          {PERIODS.map((p) => {
            const active = period === p.key
            return (
              <button
                key={p.key}
                type="button"
                disabled={loading || !gate.allowed}
                aria-pressed={active}
                data-testid={`report-period-${p.key}`}
                title={gate.allowed ? undefined : gate.reason}
                onClick={() => void generate(p.key)}
                className={cn(
                  'rounded-lg border bg-card px-5 py-4 text-left transition-colors',
                  'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring',
                  'disabled:cursor-not-allowed disabled:opacity-60',
                  active ? 'border-primary ring-2 ring-primary/30' : 'hover:border-foreground/30',
                )}
              >
                <div className="flex items-baseline justify-between gap-2">
                  <span className="text-base font-semibold text-foreground">{t(p.name)}</span>
                  {active && (
                    <span className="inline-flex items-center gap-1 text-11 text-foreground">
                      <span className="block size-1.5 rounded-full bg-primary" aria-hidden="true" />
                      {t('selected')}
                    </span>
                  )}
                </div>
                <div className="mt-0.5 text-12 text-muted-foreground">{t(p.hint)}</div>
              </button>
            )
          })}
        </div>
        {period && (
          <div className="flex justify-end">
            <Button variant="outline" size="sm" className="rounded-full" data-testid="report-regenerate" onClick={() => void generate(period)} disabled={loading || !gate.allowed}>
              <HugeiconsIcon icon={RefreshCwIcon} strokeWidth={2} className={cn('size-3.5', loading && 'animate-spin')} aria-hidden="true" />
              {t('regenerate')}
            </Button>
          </div>
        )}
      </section>

      {error && <BlockError message={error} onRetry={period ? () => void generate(period) : undefined} />}

      {!period && !loading && !error && (
        <Frame dense spacing="sm" className={FRAME}>
          <FramePanel className={cn('flex flex-col items-center gap-4 py-16 text-center', PANEL)}>
            <div className="inline-flex size-12 items-center justify-center rounded-full bg-muted">
              <HugeiconsIcon icon={FileTextIcon} strokeWidth={2} className="size-5 text-muted-foreground" aria-hidden="true" />
            </div>
            <p className="max-w-[420px] text-14 text-fg-muted">{t('emptyPick')}</p>
          </FramePanel>
        </Frame>
      )}

      {loading && (
        <Frame dense spacing="sm" className={FRAME}>
          <FramePanel className={cn('flex flex-col items-center gap-3 py-16 text-center', PANEL)}>
            <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-5 animate-spin text-muted-foreground" aria-hidden="true" />
            <p className="text-14 text-fg-muted" role="status">{t('generating')}</p>
          </FramePanel>
        </Frame>
      )}

      {!loading && data && <ReportView data={data} />}

      <ArchiveHistory />
    </>
  )
}

function ReportView({ data }: { data: ReportData }) {
  const t = useT(reportsCopy)
  const net = data.network
  return (
    <div className="flex min-w-0 flex-col gap-5">
      <Frame dense spacing="sm" className={FRAME}>
        <FrameHeader>
          <div className="flex flex-wrap items-baseline justify-between gap-3">
            <div className="space-y-0.5">
              <FrameTitle>{data.label}</FrameTitle>
              <p className="font-mono text-11 text-muted-foreground">
                {t('reportRange', { start: formatTs(data.start_at), end: formatTs(data.end_at), generated: formatTs(data.generated_at) })}
              </p>
            </div>
            {data.license_status && (
              <Pill tone="gray">
                {t('licenseLabel')} · <code className="font-mono">{data.license_status}</code>
              </Pill>
            )}
          </div>
        </FrameHeader>
      </Frame>

      {(data.degraded?.length ?? 0) > 0 && (
        <Alert variant="warning">
          <HugeiconsIcon icon={TriangleAlertIcon} strokeWidth={2} className="size-4" aria-hidden="true" />
          <AlertTitle>{t('degradedTitle')}</AlertTitle>
          <AlertDescription>
            <ul className="list-disc pl-4">
              {data.degraded!.map((d) => (
                <li key={d.source}>
                  {d.label}：{d.reason}
                </li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      )}

      {!net ? (
        <Alert variant="info">
          <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" aria-hidden="true" />
          <AlertDescription>{t('legacyBody')}</AlertDescription>
        </Alert>
      ) : (
        <>
          <section aria-label={t('secExec')}>
            <MetricGrid cards={execCards(t, data)} />
          </section>

          <section className="grid items-stretch gap-5 @4xl:grid-cols-3">
            <MixDonut
              className="h-full min-w-0"
              title={t('severityMix')}
              centerLabel={t('centerProblems')}
              slices={severitySlices(net.problems.severity)}
              emptyText={t('noProblems')}
            />
            <RankCard
              title={t('topTriggers')}
              rows={net.problems.top_triggers.map((r) => ({
                key: r.triggerid,
                label: r.name,
                lead: <SeverityBadge severity={zabbixSeverityKey(r.severity)} />,
                value: t('times', { n: r.count.toLocaleString(uiLocale()) }),
              }))}
            />
            <RankCard
              title={t('topHosts')}
              rows={net.problems.top_hosts.map((r) => ({ key: r.hostid, label: r.host, value: t('times', { n: r.count.toLocaleString(uiLocale()) }) }))}
            />
          </section>

          <LinksCard rows={net.links.top} threshold={net.links.busy_threshold_pct} />

          <section className="grid items-stretch gap-5 @4xl:grid-cols-2">
            <RankCard
              title={t('forecastTitle')}
              hint={t('forecastDesc')}
              empty={t('forecastEmpty')}
              rows={net.links.forecast.map((l) => ({
                key: `${l.hostid}-${l.interface}`,
                label: `${l.host} · ${l.name || l.interface}`,
                value: t('daysLeft', { n: l.days_left ?? '—' }),
                tone: (l.days_left ?? Infinity) <= 30 ? 'destructive' : undefined,
              }))}
            />
            <RankCard
              title={t('availabilityTitle')}
              hint={t('availabilityDesc')}
              empty={net.availability.hosts > 0 ? t('availabilityAllUp') : t('noData')}
              rows={net.availability.worst.map((r) => ({
                key: r.host,
                label: r.host,
                value: `${r.availability_pct.toFixed(2)}%`,
                tone: r.availability_pct < 99 ? 'destructive' : undefined,
              }))}
            />
          </section>

          {net.sla && (
            <Frame dense spacing="sm" className={FRAME}>
              <FrameHeader>
                <FrameTitle>{t('slaTitle')}</FrameTitle>
              </FrameHeader>
              <FramePanel className={cn('p-0!', PANEL)}>
                <SlaTables slas={net.sla.slas} />
              </FramePanel>
            </Frame>
          )}
        </>
      )}

      <AiUsage s={data.summary} />

      <MarkdownBlock markdown={data.markdown} filename={`report-${data.period}-${data.generated_at.slice(0, 10)}`} />
    </div>
  )
}

function execCards(t: Translate<ReportsKey>, data: ReportData): MetricCardData[] {
  const { problems: p, availability: a, links: l } = data.network!
  return [
    {
      title: t('kpiProblems'),
      value: p.total.toLocaleString(uiLocale()),
      detail: t('kpiProblemsHint', { open: p.open, ack: p.acknowledged }),
      icon: <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} aria-hidden="true" />,
      tone: p.open > 0 ? 'warning' : undefined,
    },
    {
      title: t('kpiMttr'),
      value: formatDuration(p.mttr_s),
      detail: t('kpiMttrHint', { mtta: formatDuration(p.mtta_s) }),
      icon: <HugeiconsIcon icon={Clock01Icon} strokeWidth={2} aria-hidden="true" />,
    },
    {
      title: t('kpiAvailability'),
      value: a.avg_pct == null ? '—' : `${a.avg_pct.toFixed(2)}%`,
      detail: t('kpiAvailabilityHint', { n: a.hosts }),
      icon: <HugeiconsIcon icon={WifiConnected01Icon} strokeWidth={2} aria-hidden="true" />,
      tone: a.avg_pct != null && a.avg_pct < 99 ? 'warning' : undefined,
    },
    {
      title: t('kpiBusyLinks'),
      value: l.busy.length.toLocaleString(uiLocale()),
      detail: t('kpiBusyLinksHint', { pct: l.busy_threshold_pct, n: l.total }),
      icon: <HugeiconsIcon icon={ArrowDataTransferHorizontalIcon} strokeWidth={2} aria-hidden="true" />,
      tone: l.busy.length > 0 ? 'destructive' : undefined,
    },
  ]
}

function severitySlices(rows: Array<{ severity: string; count: number }>): DonutSlice[] {
  return foldZabbixSeverity(rows)
    .reverse()
    .map((r) => ({ key: r.key, name: severityLabel(r.key), count: r.count, color: SEV_FILL[r.key] }))
}

function LinksCard({ rows, threshold }: { rows: LinkRow[]; threshold: number }) {
  const t = useT(reportsCopy)
  return (
    <Frame dense spacing="sm" className={FRAME}>
      <FrameHeader>
        <div className="flex items-center gap-1.5">
          <FrameTitle>{t('linksTitle', { n: rows.length })}</FrameTitle>
          <HintTip text={t('linksDesc')} />
        </div>
      </FrameHeader>
      <FramePanel className={cn('p-0!', PANEL)}>
        {rows.length === 0 ? (
          <p className="px-5 py-6 text-13 text-muted-foreground">{t('linksEmpty')}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-13">
              <thead>
                <tr className="border-b">
                  {[t('colHost'), t('colInterface'), t('colSpeed'), t('colInP95'), t('colOutP95'), t('colUtil'), t('colDaysLeft')].map((h) => (
                    <th key={h} scope="col" className="px-4 py-2 text-left text-11 font-medium text-muted-foreground">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((l) => {
                  const busy = (l.util_pct ?? 0) >= threshold
                  return (
                    <tr key={`${l.hostid}-${l.interface}`} className="border-b last:border-0">
                      <td className="px-4 py-2 font-mono text-12">{l.host}</td>
                      <td className="max-w-[220px] truncate px-4 py-2 text-12" title={l.name}>{l.name || l.interface}</td>
                      <td className="px-4 py-2 font-mono text-12 tabular-nums">{formatBps(l.speed_bps)}</td>
                      <td className="px-4 py-2 font-mono text-12 tabular-nums">{formatBps(l.in_p95_bps)}</td>
                      <td className="px-4 py-2 font-mono text-12 tabular-nums">{formatBps(l.out_p95_bps)}</td>
                      <td className="px-4 py-2">
                        {l.util_pct == null ? (
                          <span className="text-muted-foreground">—</span>
                        ) : (
                          <span className="flex items-center gap-2">
                            <span className="h-1.5 w-20 overflow-hidden rounded-full bg-muted" aria-hidden="true">
                              <span
                                className={cn('block h-full rounded-full', busy ? 'bg-destructive' : 'bg-primary/60')}
                                style={{ width: `${Math.min(100, l.util_pct)}%` }}
                              />
                            </span>
                            <span className={cn('font-mono text-12 tabular-nums', busy && 'text-destructive')}>{l.util_pct}%</span>
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-2 font-mono text-12 tabular-nums">
                        {l.days_left == null ? '—' : t('daysLeft', { n: l.days_left })}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </FramePanel>
    </Frame>
  )
}

interface RankRow {
  key: string
  label: string
  value: string
  lead?: ReactNode
  tone?: 'destructive'
}

function RankCard({ title, hint, rows, empty, className }: {
  title: string
  /** 计算口径：进标题旁的问号，不占一行。 */
  hint?: string
  rows: RankRow[]
  empty?: string
  className?: string
}) {
  const t = useT(reportsCopy)
  return (
    <Frame dense spacing="sm" className={cn(FRAME, 'h-full', className)}>
      <FrameHeader>
        <div className="flex items-center gap-1.5">
          <FrameTitle>{title}</FrameTitle>
          {hint && <HintTip text={hint} />}
        </div>
      </FrameHeader>
      <FramePanel className={cn('flex-1 py-3', PANEL)}>
        {rows.length === 0 ? (
          <p className="py-2 text-13 text-muted-foreground">{empty ?? t('noData')}</p>
        ) : (
          <ul className="divide-y">
            {rows.slice(0, 10).map((r) => (
              <li key={r.key} className="flex items-center justify-between gap-2 py-1.5 text-13">
                <span className="flex min-w-0 items-center gap-2">
                  {r.lead}
                  <span className="truncate" title={r.label}>{r.label || '—'}</span>
                </span>
                <span className={cn('shrink-0 font-mono text-12 tabular-nums text-fg-muted', r.tone === 'destructive' && 'text-destructive')}>
                  {r.value}
                </span>
              </li>
            ))}
          </ul>
        )}
      </FramePanel>
    </Frame>
  )
}

function SlaTables({ slas }: { slas: SlaRow[] }) {
  const t = useT(reportsCopy)
  if (slas.length === 0) return <p className="px-5 py-6 text-13 text-muted-foreground">{t('slaEmpty')}</p>
  return (
    <div className="divide-y">
      {slas.map((s) => (
        <div key={s.slaid} className="overflow-x-auto">
          <div className="flex items-baseline gap-2 px-4 pt-3 pb-1">
            <span className="text-13 font-medium text-foreground">{s.name}</span>
            <span className="font-mono text-11 text-muted-foreground">SLO {s.slo == null ? '—' : `${s.slo}%`}</span>
          </div>
          <table className="w-full border-collapse text-13">
            <thead>
              <tr className="border-b">
                {[t('colService'), t('colSli'), t('colDowntime'), t('colMet')].map((h) => (
                  <th key={h} scope="col" className="px-4 py-2 text-left text-11 font-medium text-muted-foreground">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {s.services.map((sv) => (
                <tr key={sv.serviceid} className="border-b last:border-0">
                  <td className="px-4 py-2 text-12">{sv.name}</td>
                  <td className="px-4 py-2 font-mono text-12 tabular-nums">{sv.sli == null ? '—' : `${sv.sli.toFixed(3)}%`}</td>
                  <td className="px-4 py-2 font-mono text-12 tabular-nums">{formatDuration(sv.downtime_s)}</td>
                  <td className="px-4 py-2">
                    {sv.slo_met == null ? (
                      <Badge size="xs" variant="secondary">{t('slaNoSlo')}</Badge>
                    ) : sv.slo_met ? (
                      <Badge size="xs" variant="success-light">{t('slaMet')}</Badge>
                    ) : (
                      <Badge size="xs" variant="destructive-light">{t('slaMissed')}</Badge>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </div>
  )
}

function AiUsage({ s }: { s: AuditSummary }) {
  const t = useT(reportsCopy)
  const cards: MetricCardData[] = [
    { title: t('aiCalls'), value: s.total.toLocaleString(uiLocale()) },
    { title: t('aiSuccessRate'), value: `${(s.success_rate * 100).toFixed(1)}%`, tone: s.fail > 0 ? 'warning' : undefined },
    { title: t('aiUsers'), value: s.unique_users.toLocaleString(uiLocale()) },
    { title: t('aiAvgDuration'), value: s.avg_duration_ms == null ? '—' : `${Math.round(s.avg_duration_ms).toLocaleString(uiLocale())} ms` },
  ]
  return (
    <section aria-label={t('aiTitle')} className="flex flex-col gap-3">
      <h2 className="text-sm font-medium text-foreground">{t('aiTitle')}</h2>
      <MetricGrid cards={cards} />
      <div className="grid items-stretch gap-5 @4xl:grid-cols-2">
        <RankCard title={t('aiByAction')} rows={s.by_action.map((a) => ({ key: a.action, label: a.action, value: a.count.toLocaleString(uiLocale()) }))} />
        <RankCard title={t('aiTopUsers')} rows={s.top_users.map((u) => ({ key: u.user, label: u.user, value: u.count.toLocaleString(uiLocale()) }))} />
      </div>
    </section>
  )
}

function MarkdownBlock({ markdown, filename, title }: { markdown: string; filename: string; title?: string }) {
  const t = useT(reportsCopy)
  const c = useT(commonCopy)
  const [copied, setCopied] = useState(false)
  async function copy() {
    try {
      await navigator.clipboard.writeText(markdown)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      /* 剪贴板不可用 —— 还有下载 */
    }
  }
  return (
    <Frame dense spacing="sm" className={FRAME}>
      <FrameHeader>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <FrameTitle>{title ?? t('markdownTitle')}</FrameTitle>
          <div className="flex items-center gap-2">
            <Button variant="outline" className="rounded-full" size="sm" onClick={() => void copy()}>
              <HugeiconsIcon icon={copied ? CheckIcon : CopyIcon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
              {copied ? c('copied') : c('copy')}
            </Button>
            <Button className="rounded-full" size="sm" onClick={() => downloadText(markdown, `${filename}.md`)}>
              <HugeiconsIcon icon={Download01Icon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
              {t('downloadMd')}
            </Button>
          </div>
        </div>
      </FrameHeader>
      <FramePanel className={cn('py-5', PANEL)}>
        <div className="max-h-[480px] overflow-auto rounded-lg bg-muted/40 px-4 py-3">
          <Markdown>{markdown}</Markdown>
        </div>
      </FramePanel>
    </Frame>
  )
}

/* ---------------- 定时报告归档 ---------------- */

function ArchiveHistory() {
  const t = useT(reportsCopy)
  const c = useT(commonCopy)
  const [rows, setRows] = useState<ArchivedReportRow[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [openId, setOpenId] = useState<string | null>(null)
  const [bodies, setBodies] = useState<Record<string, string>>({})
  // 展开一行时正文取失败：记在这一行上，行内报错 + 重试（以前一直转圈）。
  const [bodyErrors, setBodyErrors] = useState<Record<string, string>>({})
  const canSchedule = useEntitlements().can('scheduled_reports')

  const load = useCallback(() => {
    setError(null)
    reportsApi
      .history(50)
      .then(setRows)
      .catch((e) => setError((e as ApiError).message || c('failed')))
  }, [c])

  useEffect(() => {
    load()
  }, [load])

  function loadBody(id: string) {
    setBodyErrors((m) => { const n = { ...m }; delete n[id]; return n })
    reportsApi
      .historyItem(id)
      .then((r) => setBodies((b) => ({ ...b, [id]: r.markdown })))
      .catch((e) => setBodyErrors((m) => ({ ...m, [id]: (e as ApiError).message || c('failed') })))
  }

  function toggle(id: string) {
    const next = openId === id ? null : id
    setOpenId(next)
    if (next && bodies[next] === undefined) loadBody(next)
  }

  return (
    <section aria-label={t('archiveTitle')}>
      <Frame dense spacing="sm" className={FRAME}>
        <FrameHeader>
          <div className="flex items-center justify-between gap-3">
            <FrameTitle>{t('archiveTitle')}</FrameTitle>
            <Button variant="ghost" size="sm" onClick={load}>
              <HugeiconsIcon icon={RefreshCwIcon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
              {c('refresh')}
            </Button>
          </div>
        </FrameHeader>
        <FramePanel className={cn('py-3', PANEL)}>
          {error && <BlockError message={error} onRetry={load} className="mb-2" />}
          {rows === null && !error ? (
            <BlockLoading className="py-6" />
          ) : rows && rows.length === 0 && !canSchedule ? (
            // 只在没有归档时说：许可到期后，以前存下的报告照样能看。
            <EnterpriseNotice feature="scheduled_reports">{t('archiveLocked')}</EnterpriseNotice>
          ) : rows && rows.length === 0 ? (
            <p className="py-3 text-13 leading-[1.7] text-muted-foreground">{t('archiveEmpty')}</p>
          ) : (
            <ul className="space-y-1.5">
              {(rows ?? []).map((r) => {
                const open = openId === r.id
                return (
                  <li key={r.id} className="overflow-hidden rounded-lg border">
                    <button
                      type="button"
                      aria-expanded={open}
                      onClick={() => toggle(r.id)}
                      className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-left transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"
                    >
                      <HugeiconsIcon
                        icon={open ? ChevronDownIcon : ChevronRightIcon}
                        strokeWidth={2}
                        className="size-3.5 shrink-0 text-muted-foreground"
                        aria-hidden="true"
                      />
                      <Pill tone="gray">{r.period}</Pill>
                      <span className="font-mono text-11 text-muted-foreground">{formatTs(r.generated_at)}</span>
                      {r.summary?.total != null && (
                        <span className="ml-auto font-mono text-11 text-muted-foreground">
                          {t('archiveCalls', { n: r.summary.total.toLocaleString(uiLocale()) })}
                        </span>
                      )}
                    </button>
                    {open && (
                      <div className="px-3 pb-3">
                        {bodyErrors[r.id] ? (
                          <BlockError message={bodyErrors[r.id]} onRetry={() => loadBody(r.id)} className="mt-1" />
                        ) : bodies[r.id] === undefined ? (
                          <BlockLoading className="py-4" />
                        ) : (
                          <MarkdownBlock markdown={bodies[r.id]} filename={`report-archive-${r.id}`} />
                        )}
                      </div>
                    )}
                  </li>
                )
              })}
            </ul>
          )}
        </FramePanel>
      </Frame>
    </section>
  )
}

/* ---------------- SLA ---------------- */

function SlaPanel() {
  const t = useT(reportsCopy)
  const c = useT(commonCopy)
  const [period, setPeriod] = useState<ReportPeriod>('monthly')
  const [slaId, setSlaId] = useState('')
  const [report, setReport] = useState<SlaReport | null>(null)
  const [names, setNames] = useState<Array<{ id: string; name: string }>>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const reqRef = useRef(0)

  const load = useCallback(() => {
    const id = ++reqRef.current
    setLoading(true)
    setError(null)
    reportsApi
      .sla(period, slaId || undefined)
      .then((r) => {
        if (id !== reqRef.current) return
        setReport(r)
        // 选择器的候选来自「全部」那次的结果；选中单个之后列表不缩水。
        if (!slaId) setNames(r.slas.map((s) => ({ id: s.slaid, name: s.name })))
      })
      .catch((e) => id === reqRef.current && setError((e as ApiError).message || c('failed')))
      .finally(() => id === reqRef.current && setLoading(false))
  }, [period, slaId, c])

  useEffect(() => {
    load()
  }, [load])

  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-13 text-fg-muted">{t('slaPeriod')}</span>
        <Select value={period} onValueChange={(v) => setPeriod((v as ReportPeriod) ?? 'monthly')}>
          <SelectTrigger aria-label={t('slaPeriod')}>
            <SelectValue>{(v: string | null) => t(PERIODS.find((p) => p.key === v)?.name ?? 'periodMonthly')}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            {PERIODS.map((p) => (
              <SelectItem key={p.key} value={p.key}>{t(p.name)}</SelectItem>
            ))}
          </SelectContent>
        </Select>
        <span className="ml-2 text-13 text-fg-muted">{t('slaPicker')}</span>
        <Select value={slaId} onValueChange={(v) => setSlaId(v ?? '')}>
          <SelectTrigger aria-label={t('slaPicker')} className="max-w-64">
            <SelectValue>{(v: string | null) => names.find((n) => n.id === v)?.name ?? t('slaAll')}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="">{t('slaAll')}</SelectItem>
            {names.map((n) => (
              <SelectItem key={n.id} value={n.id}>{n.name}</SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Button variant="ghost" size="sm" onClick={load} disabled={loading}>
          <HugeiconsIcon icon={RefreshCwIcon} strokeWidth={2} className={cn('size-3.5', loading && 'animate-spin')} aria-hidden="true" />
          {c('refresh')}
        </Button>
      </div>

      {error && <BlockError message={error} onRetry={load} />}
      {loading && !report ? (
        <BlockLoading />
      ) : report ? (
        <>
          <Frame dense spacing="sm" className={FRAME}>
            <FrameHeader>
              <FrameTitle>{t('slaTitle')}</FrameTitle>
              <FrameDescription className="font-mono text-11">
                {formatTs(report.start_at)} → {formatTs(report.end_at)}
              </FrameDescription>
            </FrameHeader>
            <FramePanel className={cn('p-0!', PANEL)}>
              <SlaTables slas={report.slas} />
            </FramePanel>
          </Frame>
          {report.slas.length > 0 && (
            <MarkdownBlock markdown={report.markdown} filename={`sla-${report.period}-${report.end_at.slice(0, 10)}`} />
          )}
        </>
      ) : null}
    </>
  )
}

/* ---------------- 巡检报告 ---------------- */

function InspectionReports() {
  const t = useT(reportsCopy)
  const c = useT(commonCopy)
  const [rows, setRows] = useState<InspectionReportRow[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [detail, setDetail] = useState<InspectionReport | null>(null)
  const [detailError, setDetailError] = useState<string | null>(null)
  // 代次守卫：点了 A 又点 B（或返回再点），A 的慢响应不能盖掉 B。
  const detailReq = useRef(0)

  const load = useCallback(() => {
    setError(null)
    setRows(null)
    reportsApi
      .inspectionList(100)
      .then(setRows)
      .catch((e) => setError((e as ApiError).message || c('failed')))
  }, [c])

  useEffect(() => {
    load()
  }, [load])

  const open = useCallback((id: string) => {
    const req = ++detailReq.current
    setSelectedId(id)
    setDetail(null)
    setDetailError(null)
    reportsApi
      .inspectionItem(id)
      .then((d) => { if (req === detailReq.current) setDetail(d) })
      .catch((e) => { if (req === detailReq.current) setDetailError((e as ApiError).message || c('failed')) })
  }, [c])

  if (selectedId) {
    return (
      <>
        <div>
          <Button variant="outline" size="sm" className="rounded-full" onClick={() => { detailReq.current++; setSelectedId(null) }}>
            <HugeiconsIcon icon={ArrowLeft01Icon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
            {t('backToList')}
          </Button>
        </div>
        {detailError && <BlockError message={detailError} onRetry={() => open(selectedId)} />}
        {!detail && !detailError && <BlockLoading />}
        {detail && (
          <>
            <Frame dense spacing="sm" className={FRAME}>
              <FrameHeader>
                <div className="flex flex-wrap items-baseline justify-between gap-3">
                  <div className="space-y-0.5">
                    <FrameTitle>{detail.task_name}</FrameTitle>
                    <p className="font-mono text-11 text-muted-foreground">
                      {formatTs(detail.created_at)} · {detail.status}
                    </p>
                  </div>
                  <span className="flex items-center gap-2 text-12 text-muted-foreground">
                    {t('severityMax')} <SeverityBadge severity={detail.severity_max} />
                    <span className="ml-2">{t('findings')}</span>
                    <span className="font-mono tabular-nums text-foreground">{detail.findings_count}</span>
                  </span>
                </div>
              </FrameHeader>
              {detail.summary && (
                <FramePanel className={cn('py-4', PANEL)}>
                  <p className="text-13 leading-[1.6] text-fg-muted">{detail.summary}</p>
                </FramePanel>
              )}
            </Frame>
            <MarkdownBlock markdown={detail.markdown} filename={`inspection-report-${detail.id}`} />
          </>
        )}
      </>
    )
  }

  return (
    <Frame dense spacing="sm" className={FRAME}>
      <FrameHeader>
        <div className="flex items-center justify-between gap-3">
          <div className="flex flex-col gap-px">
            <FrameTitle>{t('inspectionTitle')}</FrameTitle>
            {rows && <FrameDescription className="text-xs">{t('count', { n: rows.length })}</FrameDescription>}
          </div>
          <Button variant="ghost" size="sm" onClick={load}>
            <HugeiconsIcon icon={RefreshCwIcon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
            {c('refresh')}
          </Button>
        </div>
      </FrameHeader>
      <FramePanel className={cn('p-0!', PANEL)}>
        {error ? (
          <BlockError message={error} onRetry={load} className="m-4" />
        ) : rows === null ? (
          <BlockLoading />
        ) : rows.length === 0 ? (
          <p className="px-5 py-10 text-center text-13 leading-[1.7] text-muted-foreground">{t('inspectionEmpty')}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-13">
              <thead>
                <tr className="border-b">
                  {[t('colTask'), t('colCreated'), t('colStatus'), t('colSeverityMax'), t('colFindings')].map((h) => (
                    <th key={h} scope="col" className="px-4 py-2 text-left text-11 font-medium text-muted-foreground">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id} className="border-b last:border-0 hover:bg-accent">
                    <td className="px-4 py-2">
                      <button
                        type="button"
                        onClick={() => open(r.id)}
                        className="text-left font-medium text-foreground underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-ring"
                      >
                        {r.task_name}
                      </button>
                    </td>
                    <td className="px-4 py-2 font-mono text-11 text-muted-foreground">{formatTs(r.created_at)}</td>
                    <td className="px-4 py-2 text-12 text-fg-muted">{r.status}</td>
                    <td className="px-4 py-2"><SeverityBadge severity={r.severity_max} /></td>
                    <td className="px-4 py-2 font-mono text-12 tabular-nums">{r.findings_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </FramePanel>
    </Frame>
  )
}
