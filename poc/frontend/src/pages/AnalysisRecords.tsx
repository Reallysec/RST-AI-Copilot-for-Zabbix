// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { useNavigate } from '@tanstack/react-router'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  AlertCircleIcon, ListChecksIcon, Loading03Icon, ScrollTextIcon, Search01Icon, SearchVisualIcon, SentIcon,
} from '@hugeicons/core-free-icons'
import { toast } from 'sonner'

import { api, type AnalysisRecord, type AnalysisSummary, type InvestigateResponse } from '@/lib/api'
import { listAnalysis, notifyInvestigation, type AnalysisKind } from '@/lib/api/analysis'
import { followUpQuestion, kindLabel, recordTitle } from '@/lib/analysisFollowUp'
import { useCan } from '@/lib/auth'
import { setPending } from '@/lib/history'
import { useT } from '@/lib/i18n'
import { timeAgo } from '@/lib/timeAgo'
import { cn } from '@/lib/utils'
import { analysisCopy, type AnalysisKey } from '@/locales/analysis'
import { commonCopy } from '@/locales/common'
import { InvestigationContent } from '@/components/InvestigationDialog'
import { SeverityBadge } from '@/components/severity-badge'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import { Frame, FramePanel } from '@/components/reui/frame'
import {
  Timeline, TimelineContent, TimelineHeader, TimelineIndicator, TimelineItem, TimelineSeparator,
} from '@/components/reui/timeline'
import { PageHeader } from '@/components/shell/page-header'
import { RootBadge } from '@/components/triage/ClusterQueue'
import { Button } from '@/components/ui/button'
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
import { InputGroup, InputGroupAddon, InputGroupInput } from '@/components/ui/input-group'
import { Sheet, SheetContent, SheetFooter, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'

/*
 * 分析记录：kind 分 tab、服务端搜索（防抖）、游标翻页、
 * 时间线列表、右侧抽屉回放；抽屉里能追问设备（回到对话）、把调查结论推给通知渠道。
 * 只有两种 kind：故障调查、告警收敛。
 */

const ALL = 'all'
const KIND_TABS: Array<{ id: string; label: AnalysisKey }> = [
  { id: ALL, label: 'kindAll' },
  { id: 'investigation', label: 'kindInvestigation' },
  { id: 'triage', label: 'kindTriage' },
]
const PAGE = 30

export function AnalysisRecords() {
  const t = useT(analysisCopy)
  const [items, setItems] = useState<AnalysisSummary[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [loadingMore, setLoadingMore] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [openId, setOpenId] = useState<string | null>(null)
  const [kind, setKind] = useState(ALL)
  const [term, setTerm] = useState('')
  const [q, setQ] = useState('')

  useEffect(() => {
    const id = setTimeout(() => setQ(term.trim()), 300)
    return () => clearTimeout(id)
  }, [term])

  /* 代次守卫：只认最后一次发出的请求（连打关键词 / 翻页途中切 tab）。 */
  const reqRef = useRef(0)
  const kindParam = kind === ALL ? undefined : (kind as AnalysisKind)

  const load = useCallback(async () => {
    const reqId = ++reqRef.current
    setLoading(true)
    setError(null)
    try {
      const r = await listAnalysis({ limit: PAGE, kind: kindParam, q: q || undefined })
      if (reqId !== reqRef.current) return
      setItems(r.records)
      setTotal(r.total)
    } catch (e) {
      if (reqId !== reqRef.current) return
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      if (reqId === reqRef.current) setLoading(false)
    }
  }, [kindParam, q])

  useEffect(() => {
    void load()
  }, [load])

  /* 游标翻页：`before` = 最后一条的 created_at。 */
  async function loadMore() {
    const last = items[items.length - 1]
    if (!last) return
    const reqId = ++reqRef.current
    setLoadingMore(true)
    try {
      const r = await listAnalysis({ limit: PAGE, kind: kindParam, q: q || undefined, before: last.created_at })
      if (reqId !== reqRef.current) return
      setItems((prev) => [...prev, ...r.records])
      setTotal(r.total)
    } catch (e) {
      if (reqId !== reqRef.current) return
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoadingMore(false)
    }
  }

  const filtered = kind !== ALL || q !== ''

  return (
    <div className="@container flex w-full flex-col gap-5">
      <PageHeader title={t('title')} />

      <section aria-label={t('secFilter')} className="flex flex-wrap items-center gap-3">
        <Tabs value={kind} onValueChange={(v) => setKind(String(v))}>
          <TabsList>
            {KIND_TABS.map((tab) => <TabsTrigger key={tab.id} value={tab.id}>{t(tab.label)}</TabsTrigger>)}
          </TabsList>
        </Tabs>
        <InputGroup className="w-full sm:w-72">
          <InputGroupAddon align="inline-start">
            <HugeiconsIcon icon={Search01Icon} strokeWidth={2} aria-hidden="true" className="size-4" />
          </InputGroupAddon>
          <InputGroupInput
            type="search"
            placeholder={t('searchPlaceholder')}
            aria-label={t('searchAria')}
            value={term}
            onChange={(e) => setTerm(e.target.value)}
          />
        </InputGroup>
        <span className="font-mono text-xs text-muted-foreground">
          {filtered ? t('countMatched', { n: total }) : t('countTotal', { n: total })}
        </span>
      </section>

      {error && (
        <Alert variant="destructive">
          <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {loading && items.length === 0 && !error && (
        <Frame dense spacing="sm">
          <FramePanel className="flex flex-col gap-4 bg-card px-5 py-4 shadow-none!">
            {[0, 1, 2].map((i) => (
              <div key={i} className="flex flex-col gap-2">
                <Skeleton className="h-4 w-2/5" />
                <Skeleton className="h-3 w-3/4" />
              </div>
            ))}
          </FramePanel>
        </Frame>
      )}

      {!error && items.length === 0 && !loading && (
        <Empty className="border border-dashed">
          <EmptyHeader>
            <EmptyMedia variant="icon">
              <HugeiconsIcon icon={ScrollTextIcon} strokeWidth={2} />
            </EmptyMedia>
            <EmptyTitle>{filtered ? t('emptyFilteredTitle') : t('emptyTitle')}</EmptyTitle>
            <EmptyDescription>{filtered ? t('emptyFilteredDesc') : t('emptyDesc')}</EmptyDescription>
          </EmptyHeader>
        </Empty>
      )}

      {items.length > 0 && (
        <section aria-label={t('secList')} className={cn(loading && 'opacity-60 transition-opacity')}>
          <Frame dense spacing="sm">
            <FramePanel className="bg-card px-5 py-4 shadow-none!">
              <Timeline defaultValue={items.length}>
                {items.map((r, i) => {
                  const triage = r.kind === 'triage'
                  return (
                    <TimelineItem
                      key={r.id}
                      step={i + 1}
                      className="group-data-[orientation=vertical]/timeline:ms-10 group-data-[orientation=vertical]/timeline:not-last:pb-5"
                    >
                      <TimelineHeader>
                        <TimelineSeparator className="bg-border! group-data-[orientation=vertical]/timeline:top-2 group-data-[orientation=vertical]/timeline:-left-8 group-data-[orientation=vertical]/timeline:h-[calc(100%-2.25rem)] group-data-[orientation=vertical]/timeline:translate-y-6" />
                        <TimelineIndicator
                          className={cn(
                            'flex size-7 items-center justify-center border-none group-data-[orientation=vertical]/timeline:-left-8 [&_svg]:size-3.5',
                            triage ? 'bg-info/15 text-info' : 'bg-primary/10 text-primary',
                          )}
                        >
                          <HugeiconsIcon icon={triage ? ListChecksIcon : SearchVisualIcon} strokeWidth={2} aria-hidden="true" />
                        </TimelineIndicator>
                      </TimelineHeader>
                      <TimelineContent className="min-w-0 pb-1">
                        <button
                          type="button"
                          onClick={() => setOpenId(r.id)}
                          className="group/rec block w-full min-w-0 cursor-pointer rounded-sm text-left outline-none focus-visible:ring-2 focus-visible:ring-ring"
                        >
                          <p className="text-sm leading-5">
                            <span className="font-medium text-foreground group-hover/rec:text-primary">{recordTitle(r)}</span>{' '}
                            <span className="text-muted-foreground">{kindLabel(r.kind)}</span>
                          </p>
                          {r.summary && <p className="mt-1 line-clamp-2 text-xs leading-4 text-muted-foreground">{r.summary}</p>}
                        </button>
                        <div className="mt-2 flex flex-wrap items-center gap-2">
                          <SeverityBadge severity={r.severity} />
                          <span className="font-mono text-11 text-muted-foreground">{timeAgo(r.created_at * 1000)}</span>
                        </div>
                      </TimelineContent>
                    </TimelineItem>
                  )
                })}
              </Timeline>
            </FramePanel>
          </Frame>
        </section>
      )}

      {items.length > 0 && items.length < total && (
        <Button variant="outline" className="self-center" disabled={loadingMore || loading} onClick={() => void loadMore()}>
          {loadingMore && <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-4 animate-spin" />}
          {t('loadMore', { n: total - items.length })}
        </Button>
      )}

      <AnalysisDetailSheet id={openId} onClose={() => setOpenId(null)} />
    </div>
  )
}

function AnalysisDetailSheet({ id, onClose }: { id: string | null; onClose: () => void }) {
  const t = useT(analysisCopy)
  const c = useT(commonCopy)
  const navigate = useNavigate()
  const canPushRole = useCan('notify.push')
  const [rec, setRec] = useState<AnalysisRecord | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [pushing, setPushing] = useState(false)

  useEffect(() => {
    if (!id) {
       
      setRec(null)
      setError(null)
      return
    }
    let alive = true
    setLoading(true)
    setError(null)
    api.analysisDetail(id)
      .then((r) => { if (alive) setRec(r) })
      .catch((e) => { if (alive) setError(e instanceof Error ? e.message : String(e)) })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [id])

  const followUp = rec ? followUpQuestion(rec) : null
  const canPush = rec?.kind === 'investigation' && canPushRole

  async function onPush() {
    if (!rec) return
    setPushing(true)
    try {
      const r = await notifyInvestigation(rec.payload)
      if (r.dispatched > 0) toast.success(t('okPushed', { n: r.dispatched }))
      else toast.warning(t('warnNoTarget'))
    } catch (e) {
      toast.error(e instanceof Error && e.message ? `${t('errPush')}: ${e.message}` : t('errPush'))
    } finally {
      setPushing(false)
    }
  }

  return (
    <Sheet open={!!id} onOpenChange={(v) => !v && onClose()}>
      <SheetContent side="right" variant="inset" className="flex flex-col gap-0 p-0">
        <SheetHeader className="flex-row items-start justify-between gap-4 border-b px-6 pt-5 pb-4 pr-14">
          <div className="flex min-w-0 flex-col gap-1">
            <span className="font-mono text-xs text-muted-foreground">
              {rec ? kindLabel(rec.kind) : c('loading')}
            </span>
            <SheetTitle className="text-base font-semibold">{rec ? recordTitle(rec) : t('detailFallbackTitle')}</SheetTitle>
          </div>
          {rec && <SeverityBadge severity={rec.severity} />}
        </SheetHeader>
        <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-auto px-6 py-5">
          {loading && (
            <div role="status" className="flex items-center gap-2 py-8 text-13 text-muted-foreground">
              <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-3.5 animate-spin" />
              {c('loading')}…
            </div>
          )}
          {error && (
            <Alert variant="destructive">
              <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}
          {rec && !loading && rec.kind === 'investigation' && (
            <InvestigationContent data={rec.payload as unknown as InvestigateResponse} />
          )}
          {rec && !loading && rec.kind === 'triage' && <TriageContent payload={rec.payload} />}
          {rec && !loading && rec.kind !== 'investigation' && rec.kind !== 'triage' && (
            // 没有专门渲染的类型：给摘要 + 原始内容，不留一张空抽屉。
            <div className="flex flex-col gap-3">
              {rec.summary && <p className="text-sm leading-relaxed text-foreground">{rec.summary}</p>}
              <p className="text-xs text-muted-foreground">{t('detailNoRenderer')}</p>
              <pre className="max-h-[480px] overflow-auto rounded-lg bg-accent p-3 font-mono text-11 leading-[1.5] text-foreground">
                {JSON.stringify(rec.payload, null, 2)}
              </pre>
            </div>
          )}
        </div>
        <SheetFooter className="flex-row flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            {followUp && (
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setPending({ question: followUp })
                  void navigate({ to: '/' })
                }}
              >
                <HugeiconsIcon icon={Search01Icon} strokeWidth={2} className="size-3.5" />
                {t('askAboutSubject')}
              </Button>
            )}
            {canPush && (
              <Button variant="outline" size="sm" disabled={pushing} title={t('pushTitle')} onClick={() => void onPush()}>
                <HugeiconsIcon icon={pushing ? Loading03Icon : SentIcon} strokeWidth={2} className={cn('size-3.5', pushing && 'animate-spin')} />
                {pushing ? t('pushing') : t('push')}
              </Button>
            )}
          </div>
          <Button size="sm" onClick={onClose}>{c('close')}</Button>
        </SheetFooter>
      </SheetContent>
    </Sheet>
  )
}

function TriageContent({ payload }: { payload: Record<string, unknown> }) {
  const clusters = Array.isArray(payload.clusters) ? (payload.clusters as Record<string, unknown>[]) : []
  return (
    <div className="flex flex-col gap-3">
      {clusters.map((cl, i) => (
        <div key={String(cl.cluster_id ?? i)} className="rounded-xl border border-border px-4 py-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-xs text-muted-foreground">#{String(cl.priority_rank ?? i + 1)}</span>
            <SeverityBadge severity={String(cl.severity ?? 'info')} />
            {cl.attack_intent ? <Badge size="sm" variant="secondary">{String(cl.attack_intent)}</Badge> : null}
            {cl.is_root_cause ? <RootBadge n={Number(cl.symptom_hosts ?? 0)} /> : null}
          </div>
          {cl.subject_value ? <Line><code className="font-mono text-11">{String(cl.subject_value)}</code></Line> : null}
          {cl.recommendation ? <Line>{String(cl.recommendation)}</Line> : null}
        </div>
      ))}
    </div>
  )
}

function Line({ children }: { children: ReactNode }) {
  return <p className="mt-2 text-13 leading-[1.55] text-muted-foreground">{children}</p>
}
