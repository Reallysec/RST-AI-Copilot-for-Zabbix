// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useId, useMemo, useRef, useState, type ReactNode } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  AlertCircleIcon, Cancel01Icon, CheckmarkCircle02Icon, Download01Icon, HierarchyIcon, HistoryIcon,
  LightbulbIcon, SaveIcon, ShieldAlertIcon, SparklesIcon, StopCircleIcon, TriangleAlertIcon,
} from '@hugeicons/core-free-icons'
import { toast } from 'sonner'

import { api } from '@/lib/api'
import { streamTriage, triageEscalate, type TriageCluster, type TriageIncident, type TriageRequest, type TriageResult } from '@/lib/api/triage'
import { useCan } from '@/lib/auth'
import { confirmDialog } from '@/lib/confirm'
import { downloadCsv } from '@/lib/csv'
import { classifyError } from '@/lib/errorHelp'
import { expandPath, takeHandoff } from '@/lib/handoff'
import { useT, uiLocale } from '@/lib/i18n'
import { severityLabel } from '@/lib/severity'
import { syncWarning } from '@/lib/syncHealth'
import { getStatusLocal, loadStatuses, probeSync, saveStatus, statusLabel, STATUS_ORDER, type TriageStatus } from '@/lib/triageStatus'
import { clampInt, clustersToCsv, fmtTime, investigateGroupFor, normalizeSev, SEVERITIES, sevCounts } from '@/lib/triageView'
import { cn } from '@/lib/utils'
import { commonCopy } from '@/locales/common'
import { triageCopy } from '@/locales/triage'
import { IndexCombobox } from '@/components/IndexCombobox'
import { InvestigationDialog } from '@/components/InvestigationDialog'
import { MixDonut, type DonutSlice } from '@/components/charts/mix-donut'
import { MetricGrid, type MetricCardData } from '@/components/metric-grid'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { PageHeader } from '@/components/shell/page-header'
import { GatedButton } from '@/components/gated-button'
import { HintTip } from '@/components/hint-tip'
import { AdvancedSection } from '@/components/shared/advanced-section'
import { ClusterQueue, InvestigateButton, RootBadge } from '@/components/triage/ClusterQueue'
import { IncidentPanel } from '@/components/triage/IncidentPanel'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
import { Input } from '@/components/ui/input'
import { InputGroup, InputGroupAddon, InputGroupInput } from '@/components/ui/input-group'
import { Label } from '@/components/ui/label'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import { Pill } from '@/components/ui/Pill'

/*
 * 告警收敛 —— KPI、严重度环图、处置队列、筛选、
 * 批量处置、升级推送、保存/加载、并排对比、CSV，数据是 Zabbix 故障事件，
 * 外加后端 correlation 的产出：告警风暴、根因设备、收敛数、受威胁邻居。
 * 生成走流式（/api/triage/batch/stream），进度条显示已运行秒数和已收字数，可中途停止。
 */

/* Base UI 的 Select 不能拿空串当值，「全部」用哨兵。 */
const ALL = '__all__'

const SEV_FILL: Record<string, string> = {
  critical: 'var(--color-foreground)',
  high: 'var(--color-destructive)',
  medium: 'var(--color-warning)',
  low: 'var(--color-muted-foreground)',
  info: 'var(--color-info)',
}

const QUERY_PLACEHOLDER = `{\n  "severities": [4, 5]\n}`

interface SavedRun {
  id: string
  created_at: string
  note: string
  index?: string
  result: TriageResult
}

export function TriagePage() {
  const t = useT(triageCopy)
  const canWrite = useCan('library.write')
  const canAi = useCan('ai.use')
  const c = useT(commonCopy)
  const [handoffAlerts, setHandoffAlerts] = useState<Record<string, unknown>[]>([])
  const [handoffNote, setHandoffNote] = useState<string | null>(null)
  const [handoffIndex, setHandoffIndex] = useState('')
  const [index, setIndex] = useState('')
  // 跨主机组：风暴横跨核心 + 接入时，单组分诊收敛不到根因（白名单内的全部组）。
  const [allGroups, setAllGroups] = useState(false)
  const [query, setQuery] = useState('')
  const [windowMinutes, setWindowMinutes] = useState(60)
  const [maxAlerts, setMaxAlerts] = useState(100)
  const [maxClusters, setMaxClusters] = useState(30)
  const [loading, setLoading] = useState(false)
  const [streamChars, setStreamChars] = useState(0)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [truncateNote, setTruncateNote] = useState<string | null>(null)
  const [result, setResult] = useState<TriageResult | null>(null)
  // 当前结果跑在哪个主机组（单组模式 / 交接带来的组）；跨全部组时是 ''。调查要带它。
  const [runIndex, setRunIndex] = useState('')
  // 保存结果后让「历史」Popover 重新拉一次列表（换 key 重挂）。
  const [savedTick, setSavedTick] = useState(0)
  const [statuses, setStatuses] = useState<Record<string, TriageStatus>>({})
  const [syncWarn, setSyncWarn] = useState<string | null>(null)
  const [compareIds, setCompareIds] = useState<string[]>([])
  const [active, setActive] = useState<TriageCluster | null>(null)
  const [investigate, setInvestigate] = useState<{ doc: Record<string, unknown>; index: string } | null>(null)
  const [sevFilter, setSevFilter] = useState<string>(ALL)
  const [statusFilter, setStatusFilter] = useState<string>(ALL)
  const ctrlRef = useRef<AbortController | null>(null)

  useEffect(() => () => ctrlRef.current?.abort(), [])

  // 实时告警 / 查询页「送去收敛」的交接。
  useEffect(() => {
    const h = takeHandoff('triage')
    if (h && h.alerts.length > 0) {
       
      setHandoffAlerts(h.alerts)
      setHandoffIndex(h.index?.trim() ?? '')
      setHandoffNote(h.sourceNote ?? t('handoffReceived', { n: h.alerts.length }))
    }
  }, [t])

  // 新结果落地时拉一次全队的处置状态。
  useEffect(() => {
    if (!result) return
    void loadStatuses().then(setStatuses)
    void probeSync().then((ok) => setSyncWarn(ok ? null : syncWarning(t('syncScopeStatus'))))
  }, [result, t])

  const toggleCompare = useCallback((id: string) => {
    setCompareIds((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]))
  }, [])

  const incidents = result?.incidents
  /* 调查要带的主机组；定不下来（跨全部组且不属于任何风暴）时是 null —— 不能送 ''，
   * 后端 _check_index('') 在白名单下 403。 */
  const groupFor = useCallback(
    (cl: TriageCluster) => investigateGroupFor(cl, runIndex, incidents ?? []),
    [runIndex, incidents],
  )
  const investigateBlock = useCallback(
    (cl: TriageCluster) => (!canAi ? c('noPermission') : groupFor(cl) ? '' : t('investigateNoGroup')),
    [canAi, c, groupFor, t],
  )

  const openInvestigate = useCallback((cl: TriageCluster) => {
    const group = groupFor(cl)
    if (!canAi || !group) return
    setInvestigate({
      doc: {
        ...expandPath(cl.subject_field || 'host', cl.subject_value),
        rule: { id: cl.rule_id, name: cl.attack_intent },
        'problem.name': cl.attack_intent || cl.rule_id,
        event: { action: cl.attack_intent },
      },
      index: group,
    })
  }, [canAi, groupFor])

  /* 处置状态只在这一处改：队列、抽屉、批量条都走它。升级先确认再落状态：取消就什么都
   * 不改（以前先写状态再问，取消后停在「升级」却没推送，之后也再推不出去）。 */
  const changeStatus = useCallback(async (cs: TriageCluster[], next: TriageStatus) => {
    const toEscalate = next === 'escalated'
      ? cs.filter((cl) => (statuses[cl.cluster_id] ?? getStatusLocal(cl.cluster_id)) !== 'escalated')
      : []
    if (toEscalate.length > 0 && !(await confirmDialog({ message: t('confirmEscalate') }))) return false
    setStatuses((s) => ({ ...s, ...Object.fromEntries(cs.map((cl) => [cl.cluster_id, next])) }))
    for (const cl of cs) {
      void saveStatus(cl.cluster_id, next).then((ok) => setSyncWarn(ok ? null : syncWarning(t('syncScopeStatus'))))
    }
    for (const cl of toEscalate) {
      triageEscalate(cl)
        .then((r) => (r.dispatched > 0 ? toast.success(t('okDispatched', { n: r.dispatched })) : setSyncWarn(t('warnNoChannel'))))
        .catch((e) => setSyncWarn(t('errEscalate', { err: e instanceof Error ? e.message : '' })))
    }
    return true
  }, [statuses, t])

  function onSubmit() {
    if (loading) return
    setErrorMsg(null)
    setTruncateNote(null)
    let req: TriageRequest
    if (handoffAlerts.length > 0) {
      let alerts = handoffAlerts
      if (alerts.length > maxAlerts) {
        setTruncateNote(t('truncateNote', { got: alerts.length, max: maxAlerts }))
        alerts = alerts.slice(0, maxAlerts)
      }
      req = { alerts, max_alerts: maxAlerts, max_clusters_to_llm: maxClusters }
      setRunIndex(handoffIndex)
    } else {
      if (!allGroups && !index.trim()) return setErrorMsg(t('errIndexRequired'))
      let q: Record<string, unknown> | undefined
      if (query.trim()) {
        try {
          q = JSON.parse(query)
        } catch (e) {
          return setErrorMsg(t('errQueryJson', { err: (e as Error).message }))
        }
      }
      req = {
        ...(allGroups ? { all_groups: true } : { index: index.trim() }),
        query: q, window_minutes: windowMinutes, max_alerts: maxAlerts, max_clusters_to_llm: maxClusters,
      }
      setRunIndex(allGroups ? '' : index.trim())
    }
    setResult(null)
    setActive(null)
    setCompareIds([])
    setLoading(true)
    setStreamChars(0)
    ctrlRef.current = streamTriage(req, {
      onChunk: (_d, full) => setStreamChars(full.length),
      onDone: (r) => {
        setResult(r)
        setLoading(false)
      },
      onError: (msg) => {
        setErrorMsg(msg || t('errRequest'))
        setLoading(false)
      },
    })
  }

  function onStop() {
    ctrlRef.current?.abort()
    ctrlRef.current = null
    setLoading(false)
  }

  const sorted = useMemo(
    () => (result ? [...result.clusters].sort((a, b) => a.priority_rank - b.priority_rank) : []),
    [result],
  )
  const counts = useMemo(() => sevCounts(sorted), [sorted])
  const sevSlices = useMemo<DonutSlice[]>(
    () => SEVERITIES.map((sv) => ({ key: sv, name: severityLabel(sv), count: counts[sv], color: SEV_FILL[sv] })).filter((s) => s.count > 0),
    [counts],
  )
  const visible = useMemo(
    () => sorted.filter((c) => {
      if (sevFilter !== ALL && normalizeSev(c.severity) !== sevFilter) return false
      if (statusFilter !== ALL && (statuses[c.cluster_id] ?? getStatusLocal(c.cluster_id)) !== statusFilter) return false
      return true
    }),
    [sorted, sevFilter, statusFilter, statuses],
  )
  // 全部分组（不只是筛选后可见的）：从风暴卡片打开的根因分组可能被筛选藏起来了。
  const allStatuses = useMemo(
    () => Object.fromEntries(sorted.map((c) => [c.cluster_id, statuses[c.cluster_id] ?? getStatusLocal(c.cluster_id)])),
    [sorted, statuses],
  )

  function openRoot(inc: TriageIncident) {
    const c = sorted.find((x) => inc.root_cluster_ids.includes(x.cluster_id))
    if (c) setActive(c)
  }

  async function onSaveRun() {
    if (!result) return
    const note = window.prompt(t('promptSaveNote'), '')
    if (note === null) return
    const id = `${Date.now()}`
    try {
      await api.statePut('triage_result', id, {
        id, created_at: new Date().toISOString(), note, index: runIndex || undefined, result,
      } satisfies SavedRun)
      toast.success(t('okSaved'))
      setSavedTick((n) => n + 1)
    } catch (e) {
      toast.error(e instanceof Error && e.message ? `${t('errSave')}: ${e.message}` : t('errSave'), { duration: Infinity })
    }
  }

  function onExportCsv() {
    const ts = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19)
    downloadCsv(`triage-${ts}.csv`, clustersToCsv(sorted, statuses))
  }

  const isEmpty = !!result && result.clusters.length === 0

  return (
    <div className="@container flex w-full flex-col gap-5">
      <PageHeader title={t('title')} />

      <section aria-label={t('secSubmit')}>
        <Frame dense spacing="sm" className="flex w-full min-w-0 flex-col [--frame-panel-header-py-adjust:2px]">
          <FrameHeader>
            <FrameTitle>{t('cardSubmitTitle')}</FrameTitle>
          </FrameHeader>
          <FramePanel className="flex flex-col gap-4 bg-card shadow-none!">
            {handoffAlerts.length > 0 ? (
              <div className="flex flex-wrap items-center gap-2 rounded-md bg-info-subtle px-3 py-2 text-12 text-badge-fg">
                <HugeiconsIcon icon={ShieldAlertIcon} strokeWidth={2} className="size-3.5 shrink-0" aria-hidden="true" />
                <span>{handoffNote}</span>
                <Button variant="ghost" size="sm" className="ms-auto h-6 px-2 text-12" onClick={() => { setHandoffAlerts([]); setHandoffNote(null); setHandoffIndex('') }}>
                  {t('switchToEs')}
                </Button>
              </div>
            ) : (
              <Field label={t('fieldIndex')}>
                {() => (
                  <>
                    <IndexCombobox value={index} onChange={setIndex} placeholder={t('fieldIndexPlaceholder')} disabled={allGroups} />
                    <label className="mt-2 flex items-center gap-2 text-12 text-muted-foreground">
                      <Checkbox checked={allGroups} onCheckedChange={(v) => setAllGroups(v === true)} data-testid="triage-all-groups" />
                      {t('allGroups')}
                    </label>
                  </>
                )}
              </Field>
            )}

            <Field label={t('fieldWindow')} hint={handoffAlerts.length > 0 ? t('windowHintHandoff') : t('windowHintEs')}>
              {(id) => (
                <InputGroup className="max-w-[160px]">
                  <InputGroupInput
                    id={id}
                    type="number"
                    min={1}
                    value={windowMinutes}
                    onChange={(e) => setWindowMinutes(clampInt(e.target.value, 1, 7 * 24 * 60, 60))}
                    className="tabular-nums"
                  />
                  <InputGroupAddon align="inline-end">{c('unitMin')}</InputGroupAddon>
                </InputGroup>
              )}
            </Field>

            {/* 覆盖参数和两个上限平时用默认值就行，收起来，默认视图只留「看哪、看多久」。 */}
            <AdvancedSection testId="triage-advanced">
              {handoffAlerts.length === 0 && (
                <Field label={t('fieldQuery')}>
                  {(id) => (
                    <Textarea
                      id={id}
                      value={query}
                      onChange={(e) => setQuery(e.target.value)}
                      placeholder={QUERY_PLACEHOLDER}
                      spellCheck={false}
                      className="min-h-[96px] font-mono text-12 leading-[1.55]"
                    />
                  )}
                </Field>
              )}
              <div className="grid grid-cols-2 gap-4">
                <Field label={t('fieldMaxAlerts')}>
                  {(id) => <Input id={id} type="number" min={1} max={100} value={maxAlerts} onChange={(e) => setMaxAlerts(clampInt(e.target.value, 1, 100, 100))} className="tabular-nums" />}
                </Field>
                <Field label={t('fieldMaxClusters')}>
                  {(id) => <Input id={id} type="number" min={1} max={30} value={maxClusters} onChange={(e) => setMaxClusters(clampInt(e.target.value, 1, 30, 30))} className="tabular-nums" />}
                </Field>
              </div>
            </AdvancedSection>

            <div className="flex items-center gap-3 pt-2">
              <GatedButton gate="ai.use" className="rounded-full" onClick={onSubmit} disabled={loading}>
                <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} className="size-3.5" />
                {loading ? t('running') : t('start')}
              </GatedButton>
              {loading && (
                <Button variant="ghost" className="rounded-full" onClick={onStop}>
                  <HugeiconsIcon icon={StopCircleIcon} strokeWidth={2} className="size-3.5" />
                  {t('cancel')}
                </Button>
              )}
            </div>
          </FramePanel>
        </Frame>
      </section>

      {errorMsg && <ErrorBanner message={errorMsg} />}
      {truncateNote && <Banner>{truncateNote}</Banner>}
      {loading && <LoadingSkeleton chars={streamChars} />}

      {isEmpty && !loading && (
        <Empty className="border border-dashed">
          <EmptyHeader>
            <EmptyMedia variant="icon">
              <HugeiconsIcon icon={CheckmarkCircle02Icon} strokeWidth={2} />
            </EmptyMedia>
            <EmptyTitle>{t('emptyTitle')}</EmptyTitle>
            <EmptyDescription>{t('emptyDesc')}</EmptyDescription>
          </EmptyHeader>
        </Empty>
      )}

      {result && !isEmpty && !loading && (
        <section aria-label={t('secResult')} className="flex w-full min-w-0 flex-col gap-5">
          {!!result.rag_chunks_used && <div className="font-mono text-11 text-info">{t('ragUsed', { n: result.rag_chunks_used })}</div>}
          {result.degraded && <Banner>{t('degradedFallback')}</Banner>}
          {result.truncated && (
            <Banner>{t('truncatedClusters', { n: Math.max(0, result.total_clusters - result.scored_clusters - (result.collapsed_clusters ?? 0)), max: maxClusters })}</Banner>
          )}

          <div className="grid min-w-0 auto-rows-fr items-stretch gap-5 @4xl:grid-cols-3">
            <div className="min-w-0 @4xl:col-span-2">
              <SummaryStrip result={result} />
            </div>
            <MixDonut className="h-full" title={t('sevMix')} centerLabel={t('centerClusters')} slices={sevSlices} emptyText={t('sevMixEmpty')} />
          </div>

          <IncidentPanel incidents={result.incidents ?? []} collapsedClusters={result.collapsed_clusters ?? 0} onOpenRoot={openRoot} />

          <div className="flex flex-wrap items-center gap-2">
            {canWrite && (
              <Button variant="outline" className="rounded-full" size="sm" onClick={() => void onSaveRun()}>
                <HugeiconsIcon icon={SaveIcon} strokeWidth={2} className="size-3.5" />
                {t('saveRun')}
              </Button>
            )}
            <Button variant="outline" className="rounded-full" size="sm" onClick={onExportCsv}>
              <HugeiconsIcon icon={Download01Icon} strokeWidth={2} className="size-3.5" />
              {t('exportCsv')}
            </Button>
            <PastRuns key={savedTick} onLoad={(run) => { setResult(run.result); setRunIndex(run.index ?? ''); if (run.index) setIndex(run.index) }} />
          </div>
          {!canWrite && <p className="text-xs text-muted-foreground">{t('readOnlyHint')}</p>}
          {syncWarn && <Banner>{syncWarn}</Banner>}

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="text-sm text-muted-foreground">
              {visible.length === sorted.length
                ? t('countAll', { n: sorted.length })
                : t('countFiltered', { shown: visible.length, total: sorted.length })}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Select value={sevFilter} onValueChange={(v) => setSevFilter(String(v))}>
                <SelectTrigger className="h-8! w-36" aria-label={t('filterBySeverity')}>
                  <SelectValue>
                    {(v) => (String(v) === ALL
                      ? t('sevAll', { n: sorted.length })
                      : t('sevOption', { name: severityLabel(String(v)), n: counts[normalizeSev(String(v))] }))}
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={ALL}>{t('sevAll', { n: sorted.length })}</SelectItem>
                  {SEVERITIES.filter((sv) => counts[sv] > 0).map((sv) => (
                    <SelectItem key={sv} value={sv}>{t('sevOption', { name: severityLabel(sv), n: counts[sv] })}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Select value={statusFilter} onValueChange={(v) => setStatusFilter(String(v))}>
                <SelectTrigger className="h-8! w-36" aria-label={t('filterByStatus')}>
                  <SelectValue>{(v) => (String(v) === ALL ? t('statusAll') : statusLabel(String(v) as TriageStatus))}</SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={ALL}>{t('statusAll')}</SelectItem>
                  {STATUS_ORDER.map((st) => <SelectItem key={st} value={st}>{statusLabel(st)}</SelectItem>)}
                </SelectContent>
              </Select>
            </div>
          </div>

          <ClusterQueue
            clusters={visible}
            statuses={allStatuses}
            compareIds={compareIds}
            readOnly={!canWrite}
            active={active}
            onActiveChange={setActive}
            onChangeStatus={changeStatus}
            onToggleCompare={toggleCompare}
            onInvestigate={openInvestigate}
            investigateBlock={investigateBlock}
            emptyText={t('noMatchingClusters')}
          />
        </section>
      )}

      {compareIds.length > 0 && (
        <CompareTray
          clusters={sorted.filter((c) => compareIds.includes(c.cluster_id))}
          statuses={statuses}
          onRemove={toggleCompare}
          onClear={() => setCompareIds([])}
          onInvestigate={openInvestigate}
          investigateBlock={investigateBlock}
        />
      )}

      <InvestigationDialog
        open={!!investigate}
        onOpenChange={(v) => !v && setInvestigate(null)}
        alert={investigate?.doc ?? null}
        index={investigate?.index ?? ''}
        windowMinutes={windowMinutes}
      />
    </div>
  )
}

/* 标签用 htmlFor 指向控件（以前是 <label> 里再套 <Label>，嵌套 label 不合法）。
 * children 拿到 id 自己挂到控件上；不是单个原生控件的（主机组）不挂，靠它自己的 aria-label。 */
function Field({ label, hint, children }: { label: string; hint?: string; children: (id: string) => ReactNode }) {
  const id = useId()
  return (
    <div className="space-y-2">
      <div className="flex items-center gap-1">
        <Label htmlFor={id} className="text-xs text-muted-foreground">{label}</Label>
        {hint && <HintTip text={hint} />}
      </div>
      {children(id)}
    </div>
  )
}

function SummaryStrip({ result }: { result: TriageResult }) {
  const t = useT(triageCopy)
  const urgent = result.clusters.filter((c) => ['high', 'critical'].includes(normalizeSev(c.severity))).length
  const incidents = result.incidents ?? []
  const collapsedAlerts = incidents.reduce((n, i) => n + (i.collapsed_alerts ?? 0), 0)
  const cards: MetricCardData[] = [
    {
      detail: t('kpiTotalLabel', { n: result.total_clusters }),
      title: t('kpiTotal'),
      value: result.total_alerts.toLocaleString(uiLocale()),
      icon: <HugeiconsIcon icon={ShieldAlertIcon} strokeWidth={2} aria-hidden="true" />,
    },
    {
      detail: t('kpiScoredLabel', { n: result.total_clusters }),
      title: t('kpiScored'),
      value: result.scored_clusters.toLocaleString(uiLocale()),
      tone: result.truncated ? 'warning' : undefined,
      icon: <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} aria-hidden="true" />,
    },
    {
      detail: t('kpiCollapsedLabel', { n: incidents.length }),
      title: t('kpiCollapsed'),
      value: collapsedAlerts.toLocaleString(uiLocale()),
      icon: <HugeiconsIcon icon={HierarchyIcon} strokeWidth={2} aria-hidden="true" />,
    },
    {
      detail: t('kpiUrgentLabel', { n: result.clusters.length }),
      title: t('kpiUrgent'),
      value: String(urgent),
      tone: urgent > 0 ? 'destructive' : undefined,
      icon: <HugeiconsIcon icon={TriangleAlertIcon} strokeWidth={2} aria-hidden="true" />,
    },
  ]
  return <MetricGrid cards={cards} />
}

function Banner({ children }: { children: ReactNode }) {
  return (
    <Alert variant="warning">
      <HugeiconsIcon icon={TriangleAlertIcon} strokeWidth={2} className="size-4" />
      <AlertDescription>{children}</AlertDescription>
    </Alert>
  )
}

function ErrorBanner({ message }: { message: string }) {
  const help = classifyError(message)
  return (
    <Alert variant="destructive">
      <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
      <AlertDescription>
        <div className="flex flex-col gap-1">
          <div className="break-words">{message}</div>
          {help.hint && (
            <div className="flex items-start gap-1 text-muted-foreground">
              <HugeiconsIcon icon={LightbulbIcon} strokeWidth={2} className="mt-0.5 size-3.5 shrink-0" />
              <span>{help.hint}</span>
            </div>
          )}
        </div>
      </AlertDescription>
    </Alert>
  )
}

function LoadingSkeleton({ chars }: { chars: number }) {
  const t = useT(triageCopy)
  const [secs, setSecs] = useState(0)
  const rootRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    rootRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    const id = setInterval(() => setSecs((s) => s + 1), 1000)
    return () => clearInterval(id)
  }, [])
  const slow = secs >= 30
  return (
    <div ref={rootRef} className="reveal flex w-full min-w-0 flex-col gap-3">
      <div role="status" className="flex flex-wrap items-center gap-2 px-1">
        <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} className="size-3.5 animate-pulse text-info" />
        <span className={cn('font-mono text-12 tabular-nums', slow ? 'text-destructive' : 'text-muted-foreground')}>
          {t('loadingLine', { secs })}
          {slow ? t('loadingSlowHint') : ''}
        </span>
        {chars > 0 && <span className="font-mono text-11 text-fg-faint">· {t('streamChars', { n: chars })}</span>}
      </div>
      {[0, 1, 2].map((i) => (
        <Frame key={i} dense spacing="sm">
          <FramePanel className="flex flex-col gap-3 bg-card shadow-none!">
            <Skeleton className="h-4 w-2/5 rounded bg-secondary" />
            <Skeleton className="h-3 w-3/4 rounded bg-secondary" />
            <Skeleton className="h-3 w-1/2 rounded bg-secondary" />
          </FramePanel>
        </Frame>
      ))}
    </div>
  )
}

const SEV_TONE = {
  info: 'sev-info', low: 'sev-low', medium: 'sev-medium', high: 'sev-high', critical: 'sev-critical',
} as const

function CompareTray({
  clusters, statuses, onRemove, onClear, onInvestigate, investigateBlock,
}: {
  clusters: TriageCluster[]
  statuses: Record<string, TriageStatus>
  onRemove: (id: string) => void
  onClear: () => void
  onInvestigate: (c: TriageCluster) => void
  investigateBlock: (c: TriageCluster) => string
}) {
  const t = useT(triageCopy)
  return (
    <section aria-label={t('secCompare')} className="w-full min-w-0">
      <div className="mb-2 flex items-center justify-between">
        <span className="font-mono text-xs text-muted-foreground">{t('compareHeading', { n: clusters.length })}</span>
        <Button variant="ghost" size="sm" onClick={onClear}>{t('clearCompare')}</Button>
      </div>
      <div className="flex gap-3 overflow-x-auto p-1 pb-2">
        {clusters.map((c) => {
          const sev = normalizeSev(c.severity)
          return (
            <div key={c.cluster_id} className="flex w-[280px] shrink-0 flex-col gap-2 rounded-xl bg-card p-3 [box-shadow:var(--shadow-ring-light)]">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="text-16 font-semibold tabular-nums tracking-[-0.5px] text-foreground">#{c.priority_rank}</span>
                  <Pill tone={SEV_TONE[sev]}>{severityLabel(sev)}</Pill>
                </div>
                <Button variant="ghost" size="icon-xs" onClick={() => onRemove(c.cluster_id)} aria-label={t('removeFromCompare')} title={t('removeFromCompare')}>
                  <HugeiconsIcon icon={Cancel01Icon} strokeWidth={2} className="size-3.5" />
                </Button>
              </div>
              <div className="text-13 font-medium text-foreground">{c.attack_intent || c.rule_id}</div>
              <code className="block truncate font-mono text-11 text-muted-foreground" title={c.subject_value}>{c.subject_value}</code>
              {c.is_root_cause && <RootBadge n={c.symptom_hosts ?? 0} />}
              <div className="flex items-center gap-2 font-mono text-11 text-muted-foreground">
                <span className="tabular-nums">{t('problems', { n: c.count })}</span>
                <span>·</span>
                <span>{statusLabel(statuses[c.cluster_id] ?? 'open')}</span>
              </div>
              <p className="line-clamp-4 text-12 leading-[1.5] text-fg-strong">{c.recommendation}</p>
              <InvestigateButton variant="outline" size="sm" className="mt-auto" reason={investigateBlock(c)} onClick={() => onInvestigate(c)}>
                <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} className="size-3.5" />
                {t('investigate')}
              </InvestigateButton>
            </div>
          )
        })}
      </div>
    </section>
  )
}

function PastRuns({ onLoad }: { onLoad: (r: SavedRun) => void }) {
  const t = useT(triageCopy)
  const c = useT(commonCopy)
  const [open, setOpen] = useState(false)
  const [runs, setRuns] = useState<Array<{ key: string; value: SavedRun }> | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function load() {
    setError(null)
    try {
      const { items } = await api.stateList<SavedRun>('triage_result')
      setRuns(items.filter((it) => it.value?.result).sort((a, b) => b.key.localeCompare(a.key)))
    } catch (e) {
      setError(e instanceof Error && e.message ? e.message : t('errLoadRuns'))
    }
  }

  return (
    <Popover open={open} onOpenChange={(next) => { setOpen(next); if (next && runs === null) void load() }}>
      <PopoverTrigger render={<Button variant="outline" className="rounded-full" size="sm" />}>
        <HugeiconsIcon icon={HistoryIcon} strokeWidth={2} className="size-3.5" />
        {t('pastRuns')}
      </PopoverTrigger>
      <PopoverContent align="start" sideOffset={6} className="max-h-[360px] w-[320px] gap-0 overflow-auto rounded-lg bg-card p-1.5 ring-0 [box-shadow:var(--shadow-pop)]">
        {error ? (
          <div className="px-3 py-4 text-center text-12 text-destructive">
            <div className="mb-2">{t('loadFailed', { err: error })}</div>
            <Button variant="link" size="sm" onClick={() => void load()}>{c('retry')}</Button>
          </div>
        ) : runs === null ? (
          <div className="px-3 py-4 text-center text-12 text-muted-foreground">{c('loading')}…</div>
        ) : runs.length === 0 ? (
          <div className="px-3 py-4 text-center text-12 text-fg-faint">{t('noSavedRuns')}</div>
        ) : (
          runs.map((r) => (
            <button
              key={r.key}
              type="button"
              onClick={() => { onLoad(r.value); setOpen(false) }}
              className="block w-full rounded-md px-2.5 py-2 text-left transition-colors hover:bg-accent focus-visible:bg-accent focus-visible:outline-none"
            >
              <div className="truncate text-13 text-foreground">{r.value.note || t('noNote')}</div>
              <div className="font-mono text-11 text-muted-foreground">
                {t('runMeta', { time: fmtTime(r.value.created_at), n: r.value.result?.total_clusters ?? '?' })}
              </div>
            </button>
          ))
        )}
      </PopoverContent>
    </Popover>
  )
}
