// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useMemo, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  Activity02Icon, CheckListIcon, CheckmarkCircle02Icon, ClipboardCheckIcon, Loading03Icon, PlayIcon,
  TriangleAlertIcon,
} from '@hugeicons/core-free-icons'

import { GatedButton } from '@/components/gated-button'
import type { ApiError } from '@/lib/api'
import {
  baselineApi, type BaselineHostScore, type BaselineResult, type BaselineRunSummary,
} from '@/lib/api/baseline'
import { useT, type Translate } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { baselineCopy, type BaselineKey } from '@/locales/baseline'
import { MixDonut } from '@/components/charts/mix-donut'
import { TrendCard } from '@/components/charts/trend-card'
import { MetricGrid, type MetricCardData } from '@/components/metric-grid'
import { EntityList, type EntityRow } from '@/components/shared/entity-list'
import { BaselineResultsTable } from '@/components/baseline/BaselineResultsTable'
import { BaselineRulesTab } from '@/components/baseline/BaselineRulesTab'
import { BaselineRunsTab } from '@/components/baseline/BaselineRunsTab'
import { EolSection } from '@/components/baseline/EolSection'
import { VERDICTS, trendPoints, verdictLabel, verdictSlices } from '@/components/baseline/verdictStyle'
import { BlockLoading } from '@/components/shared/block-states'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import { PageHeader } from '@/components/shell/page-header'
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

/*
 * 监控健康度基线 —— 每台设备是不是按应有的方式被监控着（ICMP、接口发现、模板、
 * 不支持的监控项、无数据、触发器依赖、重复主机、资产字段）+ 设备 EOL/固件。
 * 只读 Zabbix，写 SQLite。版式：KPI、趋势、判定分布、
 * 结果表、设备评分，规则与历史轮次各一个 tab。
 */

type Tab = 'results' | 'eol' | 'rules' | 'runs'

const ALL_VERDICTS = '__all__'

const TABS: { id: Tab; label: BaselineKey }[] = [
  { id: 'results', label: 'tabResults' },
  { id: 'eol', label: 'tabEol' },
  { id: 'rules', label: 'tabRules' },
  { id: 'runs', label: 'tabRuns' },
]

export function BaselinePage() {
  const t = useT(baselineCopy)
  const [tab, setTab] = useState<Tab>('results')
  const [summary, setSummary] = useState<BaselineRunSummary | null>(null)
  const [runs, setRuns] = useState<BaselineRunSummary[]>([])
  const [results, setResults] = useState<BaselineResult[]>([])
  const [hostScores, setHostScores] = useState<BaselineHostScore[]>([])
  const [running, setRunning] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [verdictFilter, setVerdictFilter] = useState('')

  async function loadRun(run: BaselineRunSummary | null) {
    setSummary(run)
    if (!run) {
      setResults([])
      setHostScores([])
      return
    }
    const [r, h] = await Promise.all([
      baselineApi.results({ run_id: run.run_id }),
      // 评分是附加信息，取不到不该拖垮整页。
      baselineApi.hosts(run.run_id).catch(() => null),
    ])
    setResults(r.results)
    setHostScores(h?.hosts ?? [])
  }

  async function loadLatest() {
    setLoading(true)
    setError(null)
    try {
      const [s, rs] = await Promise.all([
        baselineApi.summary(),
        baselineApi.runs(30).catch(() => null),
      ])
      setRuns(rs?.runs ?? [])
      await loadRun(s.run)
    } catch (e) {
      setError((e as ApiError).message || t('errLoad'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadLatest()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  async function runNow() {
    setRunning(true)
    setError(null)
    try {
      const s = await baselineApi.run()
      await loadRun(s)
      const rs = await baselineApi.runs(30).catch(() => null)
      setRuns(rs?.runs ?? [])
    } catch (e) {
      setError((e as ApiError).message || t('errRun'))
    } finally {
      setRunning(false)
    }
  }

  const filtered = useMemo(
    () => (verdictFilter ? results.filter((r) => r.verdict === verdictFilter) : results),
    [results, verdictFilter],
  )
  const hostCount = useMemo(() => new Set(filtered.map((r) => r.hostid)).size, [filtered])

  return (
    <div className="@container flex w-full flex-col gap-5">
      <PageHeader
        title={t('title')}
        actions={
          tab === 'results' || tab === 'eol' ? (
            <GatedButton gate="job.run" onClick={() => void runNow()} disabled={running}>
              <HugeiconsIcon
                icon={running ? Loading03Icon : PlayIcon}
                strokeWidth={2}
                className={cn('size-4', running && 'animate-spin')}
                aria-hidden="true"
              />
              {running ? t('running') : t('runNow')}
            </GatedButton>
          ) : undefined
        }
      />

      {error && (
        <Alert variant="destructive">
          <HugeiconsIcon icon={TriangleAlertIcon} strokeWidth={2} className="size-4" aria-hidden="true" />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      <Tabs value={tab} onValueChange={(v) => setTab(v as Tab)} className="flex-col gap-5">
        <TabsList>
          {TABS.map((it) => (
            <TabsTrigger key={it.id} value={it.id}>{t(it.label)}</TabsTrigger>
          ))}
        </TabsList>

        <TabsContent value="results">
          {loading ? (
            <BlockLoading />
          ) : !summary ? (
            <Empty className="border border-dashed">
              <EmptyHeader>
                <EmptyMedia variant="icon">
                  <HugeiconsIcon icon={CheckListIcon} strokeWidth={2} />
                </EmptyMedia>
                <EmptyTitle>{t('emptyTitle')}</EmptyTitle>
                <EmptyDescription>{t('emptyDesc')}</EmptyDescription>
              </EmptyHeader>
              <EmptyContent>
                <GatedButton gate="job.run" onClick={() => void runNow()} disabled={running}>
                  <HugeiconsIcon
                    icon={running ? Loading03Icon : PlayIcon}
                    strokeWidth={2}
                    className={cn('size-4', running && 'animate-spin')}
                    aria-hidden="true"
                  />
                  {running ? t('running') : t('runNow')}
                </GatedButton>
              </EmptyContent>
            </Empty>
          ) : (
            <div className="flex min-w-0 flex-col gap-5">
              <section aria-label={t('secSummary')}>
                <MetricGrid cards={summaryCards(t, summary)} />
              </section>
              <section aria-label={t('secTrend')} className="grid auto-rows-fr items-stretch gap-5 @4xl:grid-cols-3">
                <div className="min-w-0 @4xl:col-span-2">
                  <TrendCard
                    title={t('trendTitle')}
                    points={trendPoints(runs)}
                    valueLabel={t('unitScore')}
                    kind="line"
                    empty={t('trendEmpty')}
                    className="h-full"
                  />
                </div>
                <div className="min-w-0">
                  <MixDonut
                    title={t('verdictMix')}
                    className="h-full"
                    centerLabel={t('unitResults')}
                    slices={verdictSlices(summary)}
                    emptyText={t('verdictMixEmpty')}
                  />
                </div>
              </section>

              <section aria-label={t('secFilter')} className="flex flex-wrap items-center gap-2">
                <Select
                  value={verdictFilter || ALL_VERDICTS}
                  onValueChange={(v) => setVerdictFilter(v === ALL_VERDICTS ? '' : String(v))}
                >
                  <SelectTrigger className="w-[170px]" aria-label={t('filterByVerdict')}>
                    <SelectValue>{(v) => (v === ALL_VERDICTS ? t('verdictAll') : verdictLabel(String(v)))}</SelectValue>
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value={ALL_VERDICTS}>{t('verdictAll')}</SelectItem>
                    {VERDICTS.map((v) => (
                      <SelectItem key={v} value={v}>{verdictLabel(v)}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <span className="ml-auto text-xs text-muted-foreground">
                  {t('countHostsResults', { hosts: hostCount, results: filtered.length })}
                </span>
              </section>

              <section aria-label={t('secResults')} className="min-w-0">
                <BaselineResultsTable results={filtered} />
              </section>

              {hostScores.length > 0 && (
                <section aria-label={t('secHostScores')}>
                  <EntityList title={t('hostScoresTitle')} hint={t('hostScoresDesc')} rows={hostRows(t, hostScores)} />
                </section>
              )}
            </div>
          )}
        </TabsContent>
        <TabsContent value="eol">
          {loading ? <BlockLoading /> : <EolSection summary={summary} />}
        </TabsContent>
        <TabsContent value="rules">
          <BaselineRulesTab />
        </TabsContent>
        <TabsContent value="runs">
          <BaselineRunsTab />
        </TabsContent>
      </Tabs>
    </div>
  )
}

/* score 为 null = 这一轮什么都没评到。显示成 100 等于给没人检查过的设备报「完全健康」。 */
function summaryCards(t: Translate<BaselineKey>, s: BaselineRunSummary): MetricCardData[] {
  return [
    {
      title: t('kpiScore'),
      detail: t('kpiScoreLabel', { hosts: s.host_count, rules: s.rule_count }),
      value: s.score == null ? t('notScored') : String(s.score),
      tone: s.score != null && s.score < 80 ? 'warning' : undefined,
      icon: <HugeiconsIcon icon={ClipboardCheckIcon} strokeWidth={2} aria-hidden="true" />,
    },
    {
      title: t('kpiPass'),
      detail: t('kpiPassLabel', { n: s.pass + s.fail }),
      value: String(s.pass),
      icon: <HugeiconsIcon icon={CheckmarkCircle02Icon} strokeWidth={2} aria-hidden="true" />,
    },
    {
      title: t('kpiFail'),
      detail: t('kpiFailLabel'),
      value: String(s.fail),
      tone: s.fail > 0 ? 'destructive' : undefined,
      icon: <HugeiconsIcon icon={TriangleAlertIcon} strokeWidth={2} aria-hidden="true" />,
    },
    {
      title: t('kpiOther'),
      detail: t('kpiOtherLabel'),
      value: `${s.manual_review} / ${s.error}`,
      tone: s.error > 0 ? 'warning' : undefined,
      icon: <HugeiconsIcon icon={Activity02Icon} strokeWidth={2} aria-hidden="true" />,
    },
  ]
}

function hostRows(t: Translate<BaselineKey>, hosts: BaselineHostScore[]): EntityRow[] {
  return hosts.map((h) => ({
    id: h.hostid,
    title: <span className="font-mono">{h.host}</span>,
    meta: t('hostScoreMeta', { pass: h.pass, fail: h.fail }),
    action: (
      <Badge
        size="sm"
        variant={h.score == null ? 'secondary' : h.score >= 80 ? 'success-light' : 'destructive-light'}
        className="shrink-0 tabular-nums"
      >
        {h.score == null ? t('notScored') : h.score}
      </Badge>
    ),
  }))
}
