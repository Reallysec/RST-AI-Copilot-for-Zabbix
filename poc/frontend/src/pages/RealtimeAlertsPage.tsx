// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { memo, useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import { useNavigate } from '@tanstack/react-router'
import { useVirtualizer } from '@tanstack/react-virtual'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  Activity02Icon,
  ArrowUp01Icon,
  BellRingIcon,
  Bookmark01Icon,
  Cancel01Icon,
  CheckIcon,
  ChevronDownIcon,
  ChevronRightIcon,
  CopyIcon,
  Download01Icon,
  ExternalLinkIcon,
  Layers01Icon,
  ListChecksIcon,
  Loading03Icon,
  PauseIcon,
  PlayIcon,
  RadioIcon,
  Search01Icon,
  ShieldAlertIcon,
  SparklesIcon,
  Tick02Icon,
  TriangleAlertIcon,
  WifiDisconnected01Icon,
} from '@hugeicons/core-free-icons'
import { toast } from 'sonner'

import { api, type ApiError } from '@/lib/api'
import {
  alertStreamUrl,
  INGEST_PATH,
  MEDIA_TYPE_URL,
  alertsApi,
  type AlertDetail,
  type AlertEnrichment,
  type AlertIngestStatus,
  type AlertStats,
  type AlertZabbixLink,
  type RealtimeAlert,
} from '@/lib/api/alerts'
import { applyLive, buildDisplayItems, formatTs, matchesFilters, pickInvestigateGroupOrFallback, reduceAlertLoad, selectionAck, type Filters } from '@/lib/alertsFeed'
import { useCan } from '@/lib/auth'
import { confirmDialog } from '@/lib/confirm'
import { setHandoff } from '@/lib/handoff'
import { translate, useT, uiLocale } from '@/lib/i18n'
import { formatBucket, urgentCount } from '@/lib/netFormat'
import { severityLabel, SEVERITY_ORDER } from '@/lib/severity'
import { parseRange, resolveRange, serializeRange } from '@/lib/timeRangePicker'
import { cn } from '@/lib/utils'
import { alertsCopy, type AlertsKey } from '@/locales/alerts'
import { commonCopy } from '@/locales/common'
import { Route as AlertsRoute } from '@/routes/_app/alerts'
import { GatedButton } from '@/components/gated-button'
import { InvestigationDialog } from '@/components/InvestigationDialog'
import { ThinkingToggle } from '@/components/ThinkingToggle'
import { MixDonut, type DonutSlice } from '@/components/charts/mix-donut'
import { TrendCard, type TrendStat } from '@/components/charts/trend-card'
import { MetricGrid, type MetricCardData } from '@/components/metric-grid'
import { Frame, FrameDescription, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { BlockError, BlockLoading } from '@/components/shared/block-states'
import { TimeRangePicker } from '@/components/shared/time-range-picker'
import { PageHeader } from '@/components/shell/page-header'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Input } from '@/components/ui/input'
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupInput } from '@/components/ui/input-group'
import { Label } from '@/components/ui/label'
import { Pill } from '@/components/ui/Pill'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Sheet, SheetContent, SheetFooter, SheetHeader, SheetTitle } from '@/components/ui/sheet'

/*
 * 实时告警 —— Zabbix 故障事件。存量走 /api/alerts（后端游标翻页），增量走 SSE
 * /api/alerts/stream（EventSource 自动重连，状态在顶部「推送」汇总卡上）。告警来自两路：
 * 网关轮询 event.get，以及 Zabbix Webhook 媒介推送；恢复消息会把同一条标成已恢复。
 *
 * 列表是虚拟滚动的，连续的同触发器同设备合并成一组；用户滚离顶部或手动暂停时，
 * 新推来的告警先进缓冲区，不把正在看的行顶走。
 */

const PAGE_SIZE = 50
const ROW_EST = 56
const OVERSCAN = 8
const RULE_DEBOUNCE_MS = 400
const TOP_THRESHOLD_PX = 8
const VIEWS_KEY = 'rst.alertViews'
/* 概览聚合最快多久跟一次实时告警：请求量按时间封顶，与告警速率无关。 */
const STATS_REFRESH_MS = 30_000
const ALERT_PRESETS = ['5m', '15m', '1h', '6h', '24h', '7d']

const OVERVIEW_RANGES: { value: string; label: AlertsKey; bucket: number }[] = [
  { value: '1h', label: 'range1h', bucket: 60 },
  { value: '6h', label: 'range6h', bucket: 600 },
  { value: '24h', label: 'range24h', bucket: 3600 },
  { value: '7d', label: 'range7d', bucket: 86400 },
]

const SEV_FILL: Record<string, string> = {
  critical: 'var(--color-foreground)',
  high: 'var(--color-destructive)',
  medium: 'var(--color-warning)',
  low: 'var(--color-muted-foreground)',
  info: 'var(--color-info)',
}

const SEV_TONE: Record<string, 'sev-info' | 'sev-low' | 'sev-medium' | 'sev-high' | 'sev-critical'> = {
  info: 'sev-info',
  low: 'sev-low',
  medium: 'sev-medium',
  high: 'sev-high',
  critical: 'sev-critical',
}

const ORIGIN_KEY: Record<string, AlertsKey> = { poll: 'originPoll', webhook: 'originWebhook' }

function originLabel(origin: string): string {
  const key = ORIGIN_KEY[origin]
  return key ? translate(alertsCopy, key) : origin
}

interface SavedView extends Filters {
  name: string
}

function loadViews(): SavedView[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(VIEWS_KEY) ?? '[]')
    return Array.isArray(parsed) ? (parsed as SavedView[]).map((v) => ({ ...v, openOnly: !!v.openOnly })) : []
  } catch {
    return []
  }
}

/** 调查要的是一份告警文档：有原始 payload 用原始的，否则用归一后的字段拼一份。 */
function alertToDoc(d: AlertDetail): Record<string, unknown> {
  if (d.raw && typeof d.raw === 'object' && Object.keys(d.raw).length > 0) {
    return { ...d.raw, '@timestamp': d['@timestamp'] }
  }
  return {
    '@timestamp': d['@timestamp'],
    eventid: d.eventid,
    objectid: d.triggerid,
    name: d.rule_name,
    severity: d.zabbix_severity,
    hosts: [{ hostid: d.hostid, name: d.host }],
  }
}

/* 数据 + SSE + 翻页 + 暂停缓冲，一个 hook，页面主体只管渲染。SSE 回调只建一次，
 * 读的是 refs。 */
function useAlertFeed(filters: Filters) {
  const [alerts, setAlerts] = useState<RealtimeAlert[]>([])
  const [buffer, setBuffer] = useState<RealtimeAlert[]>([])
  const [loading, setLoading] = useState(true)
  const [loadingMore, setLoadingMore] = useState(false)
  const [hasMore, setHasMore] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [connected, setConnected] = useState(false)
  const [manualPaused, setManualPaused] = useState(false)
  const [atTop, setAtTop] = useState(true)

  const scrollRef = useRef<HTMLDivElement | null>(null)
  const mountedRef = useRef(true)
  const atTopRef = useRef(true)
  const manualPausedRef = useRef(false)
  const filtersRef = useRef(filters)
  const sinceRef = useRef<string | undefined>(undefined)
  const untilRef = useRef<string | undefined>(undefined)
  const alertsRef = useRef<RealtimeAlert[]>([])
  const bufferRef = useRef<RealtimeAlert[]>([])
  const hasMoreRef = useRef(true)
  const loadingMoreRef = useRef(false)
  const [reloadTick, setReloadTick] = useState(0)
  const [listGeneration, setListGeneration] = useState(0)

  // 渲染后同步到 refs（不在渲染期间写 ref）；两个读者（SSE、滚动）都在绘制之后触发。
  useEffect(() => {
    filtersRef.current = filters
    alertsRef.current = alerts
    bufferRef.current = buffer
    manualPausedRef.current = manualPaused
    hasMoreRef.current = hasMore
    loadingMoreRef.current = loadingMore
  })

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
    }
  }, [])

  // 第一页：筛选一变就重取。since 在查询时定下，翻页游标和实时过滤都沿用它。
  useEffect(() => {
    let alive = true
    const { since, until } = resolveRange(parseRange(filters.timeRange))
    sinceRef.current = since
    untilRef.current = until
    setLoading(true)
    setError(null)
    setBuffer([])
    setHasMore(true)
    // 这一屏要换了。页面据此丢掉上一屏的勾选，避免失败后还能点确认。
    setListGeneration((n) => n + 1)
    alertsApi
      .list({
        limit: PAGE_SIZE,
        severity: filters.severity || undefined,
        rule: filters.rule || undefined,
        status: filters.openOnly ? 'problem' : undefined,
        group: filters.group || undefined,
        since,
        until,
      })
      .then((r) => {
        if (!alive) return
        const next = reduceAlertLoad({ ok: true, alerts: r.alerts })
        setAlerts(next.alerts)
        setError(next.error)
        setHasMore(r.alerts.length >= PAGE_SIZE)
      })
      .catch((e) => {
        if (!alive) return
        // 失败的是这一次筛选。留下上一筛选的行，操作员会确认错的故障。
        const next = reduceAlertLoad({ ok: false, message: (e as ApiError).message || translate(alertsCopy, 'errLoad') })
        setAlerts(next.alerts)
        setHasMore(false)
        setError(next.error)
      })
      .finally(() => alive && setLoading(false))
    return () => {
      alive = false
    }
  }, [filters.severity, filters.rule, filters.timeRange, filters.openOnly, filters.group, reloadTick])

  const reload = useCallback(() => setReloadTick((n) => n + 1), [])

  const noteAcknowledged = useCallback((eventids: string[]) => {
    const ids = new Set(eventids.map(String))
    const mark = (a: RealtimeAlert) => (ids.has(a.eventid) ? { ...a, acknowledged: true } : a)
    setAlerts((prev) => prev.map(mark))
    setBuffer((prev) => prev.map(mark))
  }, [])

  const loadMore = useCallback(() => {
    if (loadingMoreRef.current || !hasMoreRef.current) return
    const oldest = alertsRef.current[alertsRef.current.length - 1]
    if (!oldest) return
    loadingMoreRef.current = true
    setLoadingMore(true)
    const f = filtersRef.current
    alertsApi
      .list({
        limit: PAGE_SIZE,
        severity: f.severity || undefined,
        rule: f.rule || undefined,
        status: f.openOnly ? 'problem' : undefined,
        group: f.group || undefined,
        since: sinceRef.current,
        until: untilRef.current,
        before: oldest['@timestamp'],
      })
      .then((r) => {
        // 请求在飞时筛选变了：这一页是按旧筛选取的，丢掉。
        if (!mountedRef.current || filtersRef.current !== f) return
        const seen = new Set(alertsRef.current.map((a) => a.alert_id))
        const fresh = r.alerts.filter((a) => !seen.has(a.alert_id))
        setAlerts((prev) => {
          const cur = new Set(prev.map((a) => a.alert_id))
          return [...prev, ...fresh.filter((a) => !cur.has(a.alert_id))]
        })
        // 去重后没有新增 = 游标推不动（同一时间戳的告警多于一页），收摊，免得热循环。
        setHasMore(fresh.length > 0 && r.alerts.length >= PAGE_SIZE)
      })
      .catch((e) => {
        if (mountedRef.current && filtersRef.current === f) {
          setError((e as ApiError).message || translate(alertsCopy, 'errLoadMore'))
        }
      })
      .finally(() => {
        loadingMoreRef.current = false
        if (mountedRef.current) setLoadingMore(false)
      })
  }, [])

  const flushBuffer = useCallback(() => {
    const buf = bufferRef.current
    if (buf.length) {
      setAlerts((prev) => buf.reduceRight((acc, a) => applyLive(acc, a, true), prev))
    }
    setBuffer([])
    scrollRef.current?.scrollTo({ top: 0 })
    atTopRef.current = true
    setAtTop(true)
  }, [])

  const handleScroll = useCallback(() => {
    const el = scrollRef.current
    if (!el) return
    const top = el.scrollTop <= TOP_THRESHOLD_PX
    const wasTop = atTopRef.current
    atTopRef.current = top
    setAtTop(top)
    if (top && !wasTop && !manualPausedRef.current) flushBuffer()
  }, [flushBuffer])

  const setPaused = useCallback(
    (next: boolean) => {
      manualPausedRef.current = next
      setManualPaused(next)
      if (!next && atTopRef.current) flushBuffer()
    },
    [flushBuffer],
  )

  // SSE 每个主机组开一条（服务端按组和白名单过滤）。已在列表里的那条（恢复消息）原地更新，不受暂停影响；新告警在
  // 暂停或滚离顶部时进缓冲区。
  useEffect(() => {
    const es = new EventSource(alertStreamUrl(filters.group))
    es.onopen = () => mountedRef.current && setConnected(true)
    es.onerror = () => mountedRef.current && setConnected(false)
    es.onmessage = (e) => {
      let a: RealtimeAlert
      try {
        a = JSON.parse(e.data) as RealtimeAlert
      } catch {
        return
      }
      const keep = matchesFilters(a, filtersRef.current, sinceRef.current, untilRef.current)
      const known = alertsRef.current.some((x) => x.alert_id === a.alert_id)
      if (known) {
        setAlerts((prev) => applyLive(prev, a, keep))
        return
      }
      if (!keep) return
      if (manualPausedRef.current || !atTopRef.current) {
        setBuffer((prev) => applyLive(prev, a, true))
      } else {
        setAlerts((prev) => applyLive(prev, a, true))
      }
    }
    return () => es.close()
  }, [filters.group])

  return {
    alerts, buffer, loading, loadingMore, hasMore, error, connected, manualPaused,
    setPaused, atTop, scrollRef, handleScroll, flushBuffer, loadMore, reload, noteAcknowledged,
    listGeneration,
  }
}

/** 同一时刻只发一次确认。连点会在按钮变禁用之前再打一发。 */
let ackFlight: Promise<string[] | null> | null = null

/** 在 Zabbix 中确认一批故障事件。成功时返回 Zabbix 接受的 event id。 */
function ackEvents(alerts: RealtimeAlert[]): Promise<string[] | null> {
  if (ackFlight) return ackFlight
  const eventids = [...new Set(alerts.map((a) => a.eventid).filter(Boolean))]
  if (eventids.length === 0) {
    toast.error(translate(alertsCopy, 'ackNoEvent'))
    return Promise.resolve(null)
  }
  ackFlight = api
    .problemAck({ eventids })
    .then((r) => {
      const done = (r.eventids ?? eventids).map(String)
      toast.success(translate(alertsCopy, 'ackDone', { n: r.acknowledged ?? done.length }))
      return done
    })
    .catch((e: unknown) => {
      toast.error(translate(alertsCopy, 'ackFailed', { err: (e as ApiError).message || String(e) }))
      return null
    })
    .finally(() => {
      ackFlight = null
    })
  return ackFlight
}

/* 概览读服务端聚合（整个窗口），不是屏幕上已经滚出来的那几行。严重度筛选不传 —— 那正是它要画的。 */
function useAlertStats(range: string, rule: string, group: string, tick: string | undefined) {
  const [stats, setStats] = useState<AlertStats | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    let live = true
    const { since } = resolveRange(parseRange(range))
    alertsApi
      .stats({ rule: rule || undefined, group: group || undefined, since })
      .then((r) => {
        if (!live) return
        setStats(r)
        setError(null)
      })
      .catch((e) => {
        if (!live) return
        setStats(null)
        setError((e as ApiError).message || String(e))
      })
    return () => {
      live = false
    }
  }, [range, rule, group, tick])
  return { stats, error }
}

export function RealtimeAlertsPage() {
  const t = useT(alertsCopy)
  const c = useT(commonCopy)
  const navigate = useNavigate()
  /* 深链：?alert= 打开那一条，?rule= 预置触发器筛选。用完从地址栏抹掉（replace），
     否则手动改了筛选一刷新又被地址栏拉回去。 */
  const { alert: deepLinkAlert, rule: deepLinkRule } = AlertsRoute.useSearch()
  const clearDeepLink = AlertsRoute.useNavigate()
  const [investigate, setInvestigate] = useState<{ doc: Record<string, unknown>; index: string } | null>(null)
  const [severity, setSeverity] = useState('')
  const [timeRange, setTimeRange] = useState('')
  const [ruleInput, setRuleInput] = useState('')
  const [rule, setRule] = useState('')
  const [openOnly, setOpenOnly] = useState(false)
  const [group, setGroup] = useState('')
  const [groups, setGroups] = useState<string[]>([])
  const [grouped, setGrouped] = useState(true)
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set())
  const [selected, setSelected] = useState<RealtimeAlert | null>(null)
  const [picked, setPicked] = useState<Set<string>>(() => new Set())
  const [acking, setAcking] = useState(false)
  const [views, setViews] = useState<SavedView[]>(() => loadViews())
  const [viewName, setViewName] = useState('')

  useEffect(() => {
    const id = setTimeout(() => setRule(ruleInput.trim()), RULE_DEBOUNCE_MS)
    return () => clearTimeout(id)
  }, [ruleInput])

  useEffect(() => {
    if (!deepLinkRule) return
    setRuleInput(deepLinkRule)
    setRule(deepLinkRule)
    void clearDeepLink({ search: (prev) => ({ ...prev, rule: undefined }), replace: true })
  }, [deepLinkRule, clearDeepLink])

  /* ?alert= 直接按 id 取详情 —— 那条可能不在当前筛选或第一页里。取不到就当没这个参数。 */
  useEffect(() => {
    if (!deepLinkAlert) return
    let alive = true
    alertsApi.detail(deepLinkAlert).then((d) => alive && setSelected(d)).catch(() => {})
    void clearDeepLink({ search: (prev) => ({ ...prev, alert: undefined }), replace: true })
    return () => {
      alive = false
    }
  }, [deepLinkAlert, clearDeepLink])

  // 主机组列表只是筛选的便利；取不到就只剩「全部」。
  useEffect(() => {
    api.indices().then((r) => setGroups(r.indices.map((i) => i.name))).catch(() => setGroups([]))
  }, [])

  const filters = useMemo<Filters>(
    () => ({ severity, rule, openOnly, timeRange, group }),
    [severity, rule, openOnly, timeRange, group],
  )
  const [overviewRange, setOverviewRange] = useState('24h')
  const feed = useAlertFeed(filters)
  const { alerts, buffer, loading, loadingMore, hasMore, error, connected, manualPaused, setPaused, atTop, loadMore, reload, noteAcknowledged, listGeneration } = feed

  // 第一页重取（换筛选或重试）后，勾选不再指向这屏的行。
  useEffect(() => {
    setPicked(new Set())
  }, [listGeneration])

  // 列表被确认（本页操作或轮询推送）时，开着的详情要跟着变，否则抽屉里的按钮还在。
  useEffect(() => {
    setSelected((cur) => {
      if (!cur) return cur
      const fresh = alerts.find((a) => a.alert_id === cur.alert_id)
      if (!fresh || fresh.acknowledged === cur.acknowledged) return cur
      return { ...cur, acknowledged: fresh.acknowledged }
    })
  }, [alerts])

  /* 固定 30s 采样一次最新 id 作为概览的刷新节拍，而不是每条实时告警都重算一次聚合。 */
  const newestId = alerts[0]?.alert_id
  const newestIdRef = useRef(newestId)
  useEffect(() => {
    newestIdRef.current = newestId
  })
  const [statsTick, setStatsTick] = useState(newestId)
  useEffect(() => {
    const id = window.setInterval(() => setStatsTick(newestIdRef.current), STATS_REFRESH_MS)
    return () => window.clearInterval(id)
  }, [])
  const { stats, error: statsError } = useAlertStats(overviewRange, rule, group, statsTick)
  const overview = OVERVIEW_RANGES.find((r) => r.value === overviewRange) ?? OVERVIEW_RANGES[2]

  const ratePoints = useMemo(
    () => (stats?.over_time ?? []).map((p) => ({ period: formatBucket(p.ts, overview.bucket), value: p.count })),
    [stats, overview.bucket],
  )

  const sevSlices = useMemo<DonutSlice[]>(() => {
    const rows = stats?.by_severity ?? []
    return [...SEVERITY_ORDER]
      .reverse()
      .map((k) => ({ key: k, name: severityLabel(k), count: rows.find((r) => r.key === k)?.count ?? 0, color: SEV_FILL[k] }))
      .filter((s) => s.count > 0)
  }, [stats])

  const urgent = urgentCount(stats?.by_severity)
  const openCount = alerts.filter((a) => a.status === 'problem').length
  const num = (n: number) => (stats ? n.toLocaleString(uiLocale()) : '—')

  const summaryCards: MetricCardData[] = [
    {
      title: t('kpiAlerts'),
      value: num(stats?.total ?? 0),
      detail: t('sumTotalDesc', { range: t(overview.label) }),
      icon: <HugeiconsIcon icon={BellRingIcon} strokeWidth={2} aria-hidden="true" />,
      sparkline: ratePoints.map((p) => p.value),
    },
    {
      title: t('kpiUrgent'),
      value: num(urgent),
      detail: t('sumUrgentDesc'),
      icon: <HugeiconsIcon icon={TriangleAlertIcon} strokeWidth={2} aria-hidden="true" />,
      tone: stats && urgent > 0 ? 'destructive' : undefined,
    },
    {
      title: t('kpiOpen'),
      value: String(openCount),
      detail: t('sumOpenDesc', { n: alerts.length }),
      icon: <HugeiconsIcon icon={Activity02Icon} strokeWidth={2} aria-hidden="true" />,
    },
    {
      title: t('kpiStream'),
      value: manualPaused ? t('paused') : connected ? t('live') : t('reconnecting'),
      detail: manualPaused ? t('sumStreamPaused') : connected ? t('sumStreamLive') : t('sumStreamDown'),
      icon: <HugeiconsIcon icon={connected ? RadioIcon : WifiDisconnected01Icon} strokeWidth={2} aria-hidden="true" />,
      tone: connected ? undefined : 'warning',
    },
  ]

  const topRule = stats?.by_rule?.[0]
  const overviewStats: TrendStat[] = [
    {
      id: 'top',
      label: t('kpiNoisiest'),
      value: topRule ? String(topRule.count) : '—',
      note: topRule?.key,
      icon: <HugeiconsIcon icon={Activity02Icon} strokeWidth={2} aria-hidden="true" />,
    },
  ]

  const items = useMemo(() => buildDisplayItems(alerts, grouped, expanded), [alerts, grouped, expanded])

  const virt = useVirtualizer({
    count: items.length,
    getScrollElement: () => feed.scrollRef.current,
    estimateSize: () => ROW_EST,
    overscan: OVERSCAN,
  })
  const virtualItems = virt.getVirtualItems()

  // 虚拟列表滚到最后一条时取下一页（loadMore 自己防重入）。
  useEffect(() => {
    const last = virtualItems[virtualItems.length - 1]
    if (last && last.index >= items.length - 1) loadMore()
  }, [virtualItems, items.length, loadMore])

  const togglePick = useCallback((id: string) => {
    setPicked((cur) => {
      const next = new Set(cur)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }, [])

  const toggleGroup = useCallback((key: string) => {
    setExpanded((prev) => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }, [])

  async function ackPicked() {
    const decision = selectionAck(alerts, picked)
    if (decision.action === 'idle') return
    if (decision.action === 'already') {
      toast(t('ackAlready'))
      setPicked(new Set())
      return
    }
    setAcking(true)
    const ids = await ackEvents(decision.alerts)
    setAcking(false)
    if (!ids) return
    noteAcknowledged(ids)
    setPicked(new Set())
    setSelected((cur) => (cur && ids.includes(cur.eventid) ? { ...cur, acknowledged: true } : cur))
  }

  function persistViews(next: SavedView[]) {
    setViews(next)
    try {
      localStorage.setItem(VIEWS_KEY, JSON.stringify(next))
    } catch {
      /* localStorage 不可用：视图只在这次会话里有效 */
    }
  }
  function saveCurrentView() {
    const name = viewName.trim()
    if (!name) return
    persistViews([...views.filter((v) => v.name !== name), { name, severity, rule, openOnly, timeRange, group }])
    setViewName('')
  }
  function applyView(v: SavedView) {
    setSeverity(v.severity)
    setRuleInput(v.rule)
    setRule(v.rule)
    setOpenOnly(v.openOnly)
    setTimeRange(v.timeRange)
    setGroup(v.group ?? '')
  }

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
                <SelectItem value="">{t('groupAll')}</SelectItem>
                {groups.map((g) => (
                  <SelectItem key={g} value={g}>{g}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        }
      />

      <section aria-label={t('secSummary')}>
        <MetricGrid cards={summaryCards} />
      </section>

      <section aria-label={t('secOverview')} className="grid min-w-0 auto-rows-fr items-stretch gap-5 @4xl:grid-cols-3">
        <TrendCard
          className="h-full min-w-0 @4xl:col-span-2"
          title={t('chartRate')}
          tabs={OVERVIEW_RANGES.map((r) => ({ value: r.value, label: t(r.label) }))}
          activeTab={overviewRange}
          onTabChange={setOverviewRange}
          stats={overviewStats}
          points={ratePoints}
          valueLabel={t('unitAlerts')}
          empty={statsError ? t('statsError', { err: statsError }) : t('noAlertsInWindow')}
        />
        <MixDonut
          className="h-full"
          title={t('severityMix')}
          centerLabel={t('centerAlerts')}
          slices={sevSlices}
          emptyText={statsError ? t('statsErrorDonut') : t('noAlertsInWindow')}
        />
      </section>

      <section aria-label={t('secFeed')}>
        <Frame dense spacing="sm" className="flex w-full min-w-0 flex-col [--frame-panel-header-py-adjust:2px]">
          <FrameHeader className="flex-row items-center justify-between gap-3">
            <div className="flex flex-col gap-px">
              <FrameTitle className="text-balance">{t('feedTitle')}</FrameTitle>
              <FrameDescription className="text-xs text-pretty">{t('countAlerts', { n: alerts.length })}</FrameDescription>
            </div>
            <div className="flex shrink-0 items-center gap-2">
              <Button
                variant={grouped ? 'default' : 'outline'}
                className="rounded-full"
                size="sm"
                aria-pressed={grouped}
                onClick={() => setGrouped((g) => !g)}
              >
                <HugeiconsIcon icon={Layers01Icon} strokeWidth={2} className="size-3.5" aria-hidden="true" /> {t('group')}
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={() => setPaused(!manualPaused)}
                title={manualPaused ? t('paused') : !atTop ? t('pausedOffTop') : t('live')}
              >
                <HugeiconsIcon icon={manualPaused ? PlayIcon : PauseIcon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
                {manualPaused ? t('resume') : t('pause')}
              </Button>
            </div>
          </FrameHeader>
          <FramePanel className="flex flex-col gap-3 bg-card shadow-none!">
            <FilterBar
              severity={severity}
              onSeverity={setSeverity}
              ruleInput={ruleInput}
              onRuleInput={setRuleInput}
              openOnly={openOnly}
              onOpenOnly={setOpenOnly}
              timeRange={timeRange}
              onTimeRange={setTimeRange}
              views={views}
              viewName={viewName}
              onViewName={setViewName}
              onSaveView={saveCurrentView}
              onApplyView={applyView}
              onDeleteView={(name) => persistViews(views.filter((v) => v.name !== name))}
            />

            {picked.size > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-xs">{t('picked', { n: picked.size })}</span>
                <GatedButton gate="problem.ack" variant="outline" size="sm" onClick={() => void ackPicked()} disabled={acking}>
                  <HugeiconsIcon icon={acking ? Loading03Icon : Tick02Icon} strokeWidth={2} className={cn('size-3.5', acking && 'animate-spin')} aria-hidden="true" />
                  {t('ackSelected')}
                </GatedButton>
                <Button variant="ghost" size="sm" onClick={() => setPicked(new Set())}>{t('clearSelection')}</Button>
              </div>
            )}

            {error && <BlockError message={error} onRetry={reload} />}

            {loading ? (
              <BlockLoading className="py-12 text-13" />
            ) : items.length === 0 ? (
              error ? null : <p className="py-10 text-center text-13 leading-[1.7] text-muted-foreground">{t('noAlertsYet')}</p>
            ) : (
              <div className="relative">
                {buffer.length > 0 && (
                  <button
                    type="button"
                    onClick={feed.flushBuffer}
                    className="absolute left-1/2 top-2 z-10 inline-flex -translate-x-1/2 items-center gap-1.5 rounded-full bg-foreground px-3 py-1 text-12 font-medium text-background shadow-md transition-opacity hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                  >
                    <HugeiconsIcon icon={ArrowUp01Icon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
                    {t('newAlerts', { n: buffer.length })}
                  </button>
                )}
                <div
                  ref={feed.scrollRef}
                  onScroll={feed.handleScroll}
                  className="max-h-[calc(100vh-360px)] min-h-[360px] overflow-y-auto p-1"
                >
                  <div style={{ height: `${virt.getTotalSize()}px`, width: '100%', position: 'relative' }}>
                    {virtualItems.map((vi) => {
                      const item = items[vi.index]
                      return (
                        <div
                          key={item.id}
                          data-index={vi.index}
                          ref={virt.measureElement}
                          style={{ position: 'absolute', top: 0, left: 0, width: '100%', transform: `translateY(${vi.start}px)`, paddingBottom: 6 }}
                        >
                          {item.kind === 'group' ? (
                            <AlertRow
                              alert={item.head}
                              count={item.count}
                              expanded={item.expanded}
                              onToggle={() => toggleGroup(item.groupKey)}
                              onOpen={setSelected}
                              checked={picked.has(item.head.alert_id)}
                              onCheck={togglePick}
                            />
                          ) : (
                            <AlertRow
                              alert={item.alert}
                              child={item.child}
                              onOpen={setSelected}
                              checked={picked.has(item.alert.alert_id)}
                              onCheck={togglePick}
                            />
                          )}
                        </div>
                      )
                    })}
                  </div>
                  {(loadingMore || !hasMore) && (
                    <div className="py-3 text-center text-12 text-muted-foreground">
                      {loadingMore ? (
                        <span className="inline-flex items-center gap-1.5">
                          <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-3.5 animate-spin" aria-hidden="true" /> {c('loading')}…
                        </span>
                      ) : (
                        t('noMore')
                      )}
                    </div>
                  )}
                </div>
              </div>
            )}
          </FramePanel>
        </Frame>
      </section>

      {/* 接入配置是装机时配一次的东西，沉到告警流下面，折叠态只露状态药丸。 */}
      <section aria-label={t('secIngest')}>
        <IngestBlock />
      </section>

      {selected && (
        <AlertDetailSheet
          alert={selected}
          onClose={() => setSelected(null)}
          onInvestigate={(doc, hostGroups) => {
            // hostGroups === null：主机上下文没取到，退到页面选中的组。
            const index = pickInvestigateGroupOrFallback(hostGroups, groups, group)
            if (!index) {
              toast.error(t('investigateNoGroup'))
              return
            }
            setInvestigate({ doc, index })
            setSelected(null)
          }}
          onSendToTriage={(doc, note, hostGroups) => {
            // 带上主机组，收敛页才调查得了这条（后端拒绝空主机组）。
            const index = pickInvestigateGroupOrFallback(hostGroups, groups, group) ?? undefined
            setHandoff('triage', { alerts: [doc], sourceNote: note, index })
            void navigate({ to: '/triage' })
          }}
          onAcknowledged={(ids) => {
            noteAcknowledged(ids)
            setSelected((cur) => (cur && ids.includes(cur.eventid) ? { ...cur, acknowledged: true } : cur))
          }}
        />
      )}

      <InvestigationDialog
        open={!!investigate}
        onOpenChange={(v) => !v && setInvestigate(null)}
        alert={investigate?.doc ?? null}
        index={investigate?.index ?? ''}
        windowMinutes={30}
      />
    </div>
  )
}

function FilterBar({
  severity, onSeverity, ruleInput, onRuleInput, openOnly, onOpenOnly, timeRange, onTimeRange,
  views, viewName, onViewName, onSaveView, onApplyView, onDeleteView,
}: {
  severity: string
  onSeverity: (v: string) => void
  ruleInput: string
  onRuleInput: (v: string) => void
  openOnly: boolean
  onOpenOnly: (v: boolean) => void
  timeRange: string
  onTimeRange: (v: string) => void
  views: SavedView[]
  viewName: string
  onViewName: (v: string) => void
  onSaveView: () => void
  onApplyView: (v: SavedView) => void
  onDeleteView: (name: string) => void
}) {
  const t = useT(alertsCopy)
  const c = useT(commonCopy)
  return (
    <div className="flex flex-wrap items-center gap-x-2 gap-y-2">
      <span className="flex items-center gap-2 text-13 text-fg-muted">
        {t('filterSeverity')}
        <Select value={severity} onValueChange={(v) => onSeverity(v ?? '')}>
          <SelectTrigger aria-label={t('filterSeverity')} className="text-13">
            <SelectValue>{(v: string | null) => (v ? severityLabel(v) : t('filterAll'))}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="">{t('filterAll')}</SelectItem>
            {[...SEVERITY_ORDER].reverse().map((s) => (
              <SelectItem key={s} value={s}>{severityLabel(s)}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      </span>

      <InputGroup className="h-8 w-[200px]">
        <InputGroupAddon align="inline-start">
          <HugeiconsIcon icon={Search01Icon} strokeWidth={2} className="size-4 text-muted-foreground" aria-hidden="true" />
        </InputGroupAddon>
        <InputGroupInput
          value={ruleInput}
          onChange={(e) => onRuleInput(e.target.value)}
          placeholder={t('rulePlaceholder')}
          aria-label={t('rulePlaceholder')}
          className="text-13"
        />
        {ruleInput.length > 0 && (
          <InputGroupAddon align="inline-end">
            <InputGroupButton size="icon-xs" aria-label={t('clearRule')} onClick={() => onRuleInput('')}>
              <HugeiconsIcon icon={Cancel01Icon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
            </InputGroupButton>
          </InputGroupAddon>
        )}
      </InputGroup>

      <TimeRangePicker
        value={parseRange(timeRange)}
        onChange={(v) => onTimeRange(serializeRange(v))}
        presets={ALERT_PRESETS}
        className="h-8"
      />

      <Label className="cursor-pointer text-xs font-normal text-muted-foreground">
        <Checkbox checked={openOnly} onCheckedChange={(v) => onOpenOnly(!!v)} />
        {t('openOnly')}
      </Label>

      {/* 已存视图和「保存当前视图」收进一个弹层：筛选条上只留一个入口。 */}
      <Popover>
        <PopoverTrigger
          render={<Button variant="outline" size="sm" data-testid="alert-views" />}
        >
          <HugeiconsIcon icon={Bookmark01Icon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
          {t('views')}
          {views.length > 0 && <span className="font-mono text-11 text-muted-foreground tabular-nums">{views.length}</span>}
        </PopoverTrigger>
        <PopoverContent align="end">
          {views.length > 0 && (
            <ul aria-label={t('views')} className="-mx-1 flex flex-col">
              {views.map((v) => (
                <li key={v.name} className="flex items-center gap-1 rounded-md px-1 hover:bg-accent">
                  <button
                    type="button"
                    onClick={() => onApplyView(v)}
                    className="min-w-0 flex-1 cursor-pointer truncate rounded py-1.5 text-left text-13 focus-visible:outline-2 focus-visible:outline-ring"
                  >
                    {v.name}
                  </button>
                  <button
                    type="button"
                    onClick={async () => {
                      if (!(await confirmDialog({ message: t('confirmDeleteView', { name: v.name }), confirmLabel: c('delete'), danger: true }))) return
                      onDeleteView(v.name)
                    }}
                    aria-label={t('deleteView', { name: v.name })}
                    className="shrink-0 cursor-pointer rounded p-1 text-muted-foreground hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
                  >
                    <HugeiconsIcon icon={Cancel01Icon} strokeWidth={2} className="size-3" aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          )}
          <div className="flex items-center gap-2">
            <Input
              value={viewName}
              onChange={(e) => onViewName(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && onSaveView()}
              placeholder={t('viewNamePlaceholder')}
              aria-label={t('viewNamePlaceholder')}
              className="h-8 min-w-0 flex-1 text-13"
            />
            <Button variant="outline" size="sm" onClick={onSaveView} disabled={!viewName.trim()}>
              {t('saveView')}
            </Button>
          </div>
        </PopoverContent>
      </Popover>
    </div>
  )
}

function StatusPill({ status }: { status: string }) {
  const t = useT(alertsCopy)
  return status === 'resolved' ? <Pill tone="gray">{t('statusResolved')}</Pill> : <Pill tone="sev-medium">{t('statusProblem')}</Pill>
}

// memo：SSE 往前插时行对象引用不变，只有新行重渲染。
const AlertRow = memo(function AlertRow({
  alert, onOpen, count, expanded, onToggle, child, checked, onCheck,
}: {
  alert: RealtimeAlert
  onOpen: (a: RealtimeAlert) => void
  count?: number
  expanded?: boolean
  onToggle?: () => void
  child?: boolean
  checked: boolean
  onCheck: (id: string) => void
}) {
  const sev = alert.severity in SEV_TONE ? alert.severity : 'info'
  const isGroup = count !== undefined
  return (
    // 行本身不是按钮（里面有勾选框和展开钮，按钮套按钮读屏和键盘都会乱）：
    // 键盘 / 读屏走规则名那个真按钮，整行点击只是给鼠标的大靶子。
    <div
      data-testid="alert-row"
      data-status={alert.status}
      data-selected={checked || undefined}
      onClick={() => onOpen(alert)}
      className={cn(
        'flex cursor-pointer flex-wrap items-center gap-x-3 gap-y-1 rounded-lg px-3 py-2 [box-shadow:var(--shadow-ring-light)] transition-shadow hover:[box-shadow:var(--shadow-ring)] has-[button:focus-visible]:[box-shadow:var(--shadow-ring)]',
        child && 'ml-6 bg-accent',
        alert.status === 'resolved' && 'opacity-70',
      )}
    >
      <Checkbox
        checked={checked}
        onClick={(e) => e.stopPropagation()}
        onCheckedChange={() => onCheck(alert.alert_id)}
        aria-label={translate(alertsCopy, 'selectAlert')}
        className="shrink-0 cursor-pointer"
      />
      {isGroup && (
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation()
            onToggle?.()
          }}
          aria-label={translate(alertsCopy, expanded ? 'collapseGroup' : 'expandGroup')}
          aria-expanded={expanded}
          className="-ml-1 shrink-0 cursor-pointer rounded p-0.5 hover:bg-accent"
        >
          <HugeiconsIcon
            icon={ChevronRightIcon}
            strokeWidth={2}
            className={cn('size-4 text-muted-foreground transition-transform', expanded && 'rotate-90')}
            aria-hidden="true"
          />
        </button>
      )}
      <Pill tone={SEV_TONE[sev]}>{severityLabel(sev)}</Pill>
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation()
          onOpen(alert)
        }}
        className="min-w-0 shrink cursor-pointer truncate rounded text-left text-14 font-medium text-foreground focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring"
      >
        {alert.rule_name}
      </button>
      {alert.summary ? (
        <span className="min-w-0 flex-1 truncate text-12 text-muted-foreground" title={alert.summary}>
          {alert.summary}
        </span>
      ) : (
        <code className="min-w-0 flex-1 truncate font-mono text-12 text-fg-muted">{alert.host}</code>
      )}
      <span className="ml-auto flex shrink-0 items-center gap-2">
        {isGroup && <Pill tone="gray">×{count}</Pill>}
        {alert.acknowledged && <Pill tone="blue">{translate(alertsCopy, 'statusAcked')}</Pill>}
        <StatusPill status={alert.status} />
        <Pill tone="gray">{originLabel(alert.origin)}</Pill>
        <span className="font-mono text-11 text-muted-foreground">{formatTs(alert['@timestamp'])}</span>
      </span>
    </div>
  )
})

/* ---------------- 告警接入（轮询 + Zabbix Webhook 媒介） ---------------- */

function IngestBlock() {
  const t = useT(alertsCopy)
  const c = useT(commonCopy)
  // /api/alerts/ingest/media-type 要 config.manage；没有就不给下载按钮。
  const canConfig = useCan('config.manage')
  const [open, setOpen] = useState(false)
  const [status, setStatus] = useState<AlertIngestStatus | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [copied, setCopied] = useState(false)
  const pushUrl = `${window.location.origin}${INGEST_PATH}`
  // 药丸在折叠触发器（一个按钮）里，不能再塞问号按钮；说明挂到触发器的 aria-describedby 上，鼠标仍看 title。
  const pillHintId = useId()
  const pillHints = status
    ? [
        status.summary_skipped_recent > 0 ? t('pillSummarySkippedHint', { budget: status.summary_budget_s }) : null,
        (status.whitelist_dropped ?? 0) > 0 ? t('pillWhitelistDroppedHint') : null,
      ].filter((h): h is string => !!h)
    : []

  const load = useCallback(() => {
    setLoading(true)
    setErr(null)
    alertsApi
      .ingestStatus()
      .then(setStatus)
      .catch((e) => setErr((e as ApiError).message || translate(alertsCopy, 'errLoadIngest')))
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => {
    load()
  }, [load])

  async function copyUrl() {
    try {
      await navigator.clipboard.writeText(pushUrl)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      /* 非安全上下文里剪贴板不可用；地址本身就显示在旁边 */
    }
  }

  const kv: Array<[string, string]> = status
    ? [
        [t('pollInterval'), `${status.interval}s`],
        [t('pollGroups'), status.groups.length ? status.groups.join(', ') : t('pollGroupsAll')],
        [t('pollLastTick'), formatTs(status.last_tick_at)],
        [t('pollCursor'), status.cursor_eventid ?? '—'],
      ]
    : []

  return (
    <Frame dense spacing="sm" className="flex w-full min-w-0 flex-col [--frame-panel-header-py-adjust:2px]">
      <Collapsible open={open} onOpenChange={setOpen}>
        <FrameHeader>
          <CollapsibleTrigger
            aria-describedby={pillHints.length > 0 ? pillHintId : undefined}
            className="flex w-full items-center justify-between gap-3 rounded-md text-left focus-visible:outline-2 focus-visible:outline-ring"
          >
            <div className="flex flex-wrap items-center gap-2">
              <FrameTitle>{t('ingestTitle')}</FrameTitle>
              {status && <IngestPills status={status} />}
            </div>
            <HugeiconsIcon
              icon={ChevronDownIcon}
              strokeWidth={2}
              className={cn('size-4 shrink-0 text-muted-foreground transition-transform', open && 'rotate-180')}
              aria-hidden="true"
            />
          </CollapsibleTrigger>
          {pillHints.length > 0 && <span id={pillHintId} hidden>{pillHints.join(' ')}</span>}
        </FrameHeader>
        <CollapsibleContent>
          <FramePanel className="flex flex-col gap-5 bg-card shadow-none!">
            {err && <BlockError message={err} onRetry={load} />}
            {loading && !status && <BlockLoading className="py-6" />}

            <div className="space-y-2">
              <p className="text-13 font-medium text-foreground">{t('pollTitle')}</p>
              <p className="text-12 text-muted-foreground">{t('pollDesc')}</p>
              {status && (
                <dl className="grid grid-cols-[minmax(0,140px)_1fr] gap-x-4 gap-y-1.5">
                  {kv.map(([k, v]) => (
                    <div key={k} className="contents">
                      <dt className="text-12 text-muted-foreground">{k}</dt>
                      <dd className="break-all font-mono text-12 text-foreground">{v}</dd>
                    </div>
                  ))}
                  {(status.last_error || status.scope_error) && (
                    <div className="contents">
                      <dt className="text-12 text-muted-foreground">{t('pollLastError')}</dt>
                      <dd className="break-all text-12 text-destructive">{status.scope_error || status.last_error}</dd>
                    </div>
                  )}
                </dl>
              )}
              <p className="text-11 text-muted-foreground">{t('pollEnvHint')}</p>
            </div>

            <div className="space-y-2">
              <p className="text-13 font-medium text-foreground">{t('webhookTitle')}</p>
              <p className="text-12 text-muted-foreground">{t('webhookDesc')}</p>
              {status && !status.webhook_enabled && <p className="text-12 text-warning">{t('webhookOffHint')}</p>}
              <ol className="list-decimal space-y-1.5 pl-5 text-13 leading-[1.6] text-fg-muted">
                <li>{t('webhookStep1')}</li>
                <li>{t('webhookStep2')}</li>
                <li>{t('webhookStep3')}</li>
                <li>{t('webhookStep4')}</li>
              </ol>
              <div className="flex flex-wrap items-center gap-2 pt-1">
                <span className="text-12 text-muted-foreground">{t('webhookUrl')}</span>
                <code className="rounded-md bg-muted px-2 py-1 font-mono text-12 text-foreground">{pushUrl}</code>
                <Button variant="outline" size="sm" onClick={() => void copyUrl()}>
                  <HugeiconsIcon icon={copied ? CheckIcon : CopyIcon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
                  {copied ? c('copied') : c('copy')}
                </Button>
                {canConfig && (
                  <Button variant="outline" size="sm" render={<a href={MEDIA_TYPE_URL} download />}>
                    <HugeiconsIcon icon={Download01Icon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
                    {t('downloadMediaType')}
                  </Button>
                )}
              </div>
            </div>
          </FramePanel>
        </CollapsibleContent>
      </Collapsible>
    </Frame>
  )
}

function IngestPills({ status }: { status: AlertIngestStatus }) {
  const t = useT(alertsCopy)
  return (
    <span className="flex flex-wrap items-center gap-1.5">
      <Pill tone={status.enabled ? 'blue' : 'gray'}>
        {t('pillPoll')} {status.enabled ? t('pillPollOn') : t('pillPollOff')}
      </Pill>
      <Pill tone={status.webhook_enabled ? 'blue' : 'gray'}>
        {t('pillWebhook')} {status.webhook_enabled ? t('pillWebhookOn') : t('pillWebhookOff')}
      </Pill>
      {status.scope_error && (
        <Pill tone="sev-medium">
          <HugeiconsIcon icon={ShieldAlertIcon} strokeWidth={2} className="size-3" aria-hidden="true" />
          {t('pillScopeError')}
        </Pill>
      )}
      {status.summary_skipped_recent > 0 && (
        <Pill tone="sev-medium" title={t('pillSummarySkippedHint', { budget: status.summary_budget_s })}>
          {t('pillSummarySkipped', { n: status.summary_skipped_recent })}
        </Pill>
      )}
      {(status.whitelist_dropped ?? 0) > 0 && (
        <Pill tone="gray" title={t('pillWhitelistDroppedHint')} data-testid="whitelist-dropped">
          {t('pillWhitelistDropped', { n: status.whitelist_dropped ?? 0 })}
        </Pill>
      )}
    </span>
  )
}

/* ---------------- 告警详情（侧边抽屉：保留后面那条流的上下文） ---------------- */

const IFACE_TYPE: Record<string, string> = { '1': 'Agent', '2': 'SNMP', '3': 'IPMI', '4': 'JMX' }

function AlertDetailSheet({
  alert, onClose, onInvestigate, onSendToTriage, onAcknowledged,
}: {
  alert: RealtimeAlert
  onClose: () => void
  /** hostGroups = 告警主机所在的全部主机组；页面从中挑一个允许查询的。
   *  null = 主机上下文取失败，主机组未知（页面退到当前选中的组）。 */
  onInvestigate: (doc: Record<string, unknown>, hostGroups: string[] | null) => void
  onSendToTriage: (doc: Record<string, unknown>, note: string, hostGroups: string[] | null) => void
  onAcknowledged: (eventids: string[]) => void
}) {
  const t = useT(alertsCopy)
  const c = useT(commonCopy)
  const [detail, setDetail] = useState<AlertDetail>(() => alert)
  const [link, setLink] = useState<AlertZabbixLink | null>(null)
  const [enrichment, setEnrichment] = useState<AlertEnrichment | null>(null)
  const [enrichState, setEnrichState] = useState<'loading' | 'done' | 'error'>('loading')
  const [enrichErr, setEnrichErr] = useState('')
  const [showRaw, setShowRaw] = useState(false)
  const [copied, setCopied] = useState(false)
  const [acking, setAcking] = useState(false)

  useEffect(() => {
    const id = alert.alert_id
    setDetail(alert)
    setLink(null)
    setEnrichment(null)
    setEnrichState('loading')
    setEnrichErr('')
    let alive = true
    alertsApi.detail(id).then((d) => {
      if (!alive) return
      // 详情请求可能在确认之前发出。不要用那份旧响应把刚确认的标记盖掉，
      // 也不要把上一条告警的标记套到这一条上。
      setDetail((cur) => (
        cur.alert_id === id ? { ...d, acknowledged: Boolean(d.acknowledged || cur.acknowledged) } : cur
      ))
    }).catch(() => {})
    alertsApi.zabbixLink(id).then((l) => alive && setLink(l)).catch(() => {})
    alertsApi
      .enrichment(id)
      .then((r) => {
        if (!alive) return
        setEnrichment(r.enrichment)
        setEnrichState('done')
      })
      .catch((e) => {
        if (!alive) return
        setEnrichErr((e as ApiError).message || '')
        setEnrichState('error')
      })
    return () => {
      alive = false
    }
    // `alert` 的引用在确认后也会变。只在换一条告警时重拉，避免把刚确认的标记冲掉。
  }, [alert.alert_id]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (alert.acknowledged) setDetail((d) => (d.acknowledged ? d : { ...d, acknowledged: true }))
  }, [alert.acknowledged, alert.alert_id])

  const sev = detail.severity in SEV_TONE ? detail.severity : 'info'
  const summary = detail.summary && detail.summary !== detail.rule_name ? detail.summary : null
  const rows: Array<{ label: string; value: string | null | undefined; isTime?: boolean }> = [
    { label: t('rowSummary'), value: summary ?? (detail.summary_skipped ? t('rowSummarySkipped') : null) },
    { label: t('rowTrigger'), value: detail.rule_name },
    { label: t('rowTriggerId'), value: detail.triggerid },
    { label: t('rowEventId'), value: detail.eventid },
    { label: t('rowHost'), value: detail.host },
    { label: t('rowTime'), value: detail['@timestamp'], isTime: true },
    { label: t('rowStatus'), value: detail.status === 'resolved' ? t('statusResolved') : t('statusProblem') },
    { label: t('rowResolvedAt'), value: detail.resolved_at, isTime: true },
    { label: t('rowOrigin'), value: originLabel(detail.origin) },
    { label: t('rowIngestedAt'), value: detail.ingested_at, isTime: true },
  ]

  async function copyId() {
    try {
      await navigator.clipboard.writeText(detail.eventid)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      /* 剪贴板被拦（非安全上下文）*/
    }
  }

  const zabbixUrl = link?.event_url ?? link?.problems_url ?? null
  // 主机组：富化成功用它；失败为 null（未知）；还在取时禁用「调查」。
  const hostGroups = enrichState === 'done' ? (enrichment?.groups ?? []) : null

  return (
    <Sheet open onOpenChange={(v) => !v && onClose()}>
      <SheetContent side="right" variant="inset" className="flex flex-col gap-0 p-0">
        <SheetHeader className="flex-row items-start justify-between gap-4 border-b px-6 pt-5 pb-4 pr-14">
          <SheetTitle className="min-w-0 text-base font-semibold">{detail.rule_name || detail.alert_id}</SheetTitle>
          <span className="flex shrink-0 items-center gap-1.5">
            <StatusPill status={detail.status} />
            {detail.acknowledged && <Pill tone="blue">{t('statusAcked')}</Pill>}
            <Pill tone={SEV_TONE[sev]}>{severityLabel(sev)}</Pill>
          </span>
        </SheetHeader>
        <div className="flex min-h-0 flex-1 flex-col gap-5 overflow-auto px-6 py-5">
          <dl className="grid grid-cols-[minmax(0,120px)_1fr] gap-x-4 gap-y-2">
            {rows.map((r) => (
              <div key={r.label} className="contents">
                <dt className="text-12 text-muted-foreground">{r.label}</dt>
                <dd className="break-all text-13 text-foreground">{r.isTime ? formatTs(r.value) : r.value || '—'}</dd>
              </div>
            ))}
          </dl>

          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-12 font-medium text-fg-muted">{t('hostContext')}</span>
              {enrichment && (
                <Pill tone={enrichment.host.enabled ? 'blue' : 'gray'}>
                  {enrichment.host.enabled ? t('hostEnabled') : t('hostDisabled')}
                </Pill>
              )}
              {enrichment?.host.in_maintenance && <Pill tone="sev-medium">{t('hostMaintenance')}</Pill>}
            </div>
            {enrichState === 'loading' ? (
              <p className="text-12 text-muted-foreground">{t('resolving')}</p>
            ) : enrichState === 'error' ? (
              <BlockError message={enrichErr || c('failed')} />
            ) : !enrichment ? (
              <p className="text-12 text-muted-foreground">{t('noHostContext')}</p>
            ) : (
              <HostContext e={enrichment} />
            )}
          </div>

          {detail.raw && Object.keys(detail.raw).length > 0 && (
            <Collapsible open={showRaw} onOpenChange={setShowRaw} className="space-y-2">
              <CollapsibleTrigger className="flex items-center gap-1.5 rounded-md text-12 text-fg-muted hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">
                <HugeiconsIcon
                  icon={ChevronDownIcon}
                  strokeWidth={2}
                  className={cn('size-3.5 transition-transform', showRaw && 'rotate-180')}
                  aria-hidden="true"
                />
                {t('rawJson')}
              </CollapsibleTrigger>
              <CollapsibleContent
                className="max-h-[320px] overflow-auto rounded-lg bg-accent p-3 font-mono text-11 leading-[1.5] text-foreground [box-shadow:var(--shadow-ring-light)]"
                render={<pre />}
              >
                {JSON.stringify(detail.raw, null, 2)}
              </CollapsibleContent>
            </Collapsible>
          )}
        </div>
        <SheetFooter className="flex-row flex-wrap items-center gap-2">
          <div className="mr-auto flex min-w-0 flex-wrap items-center gap-2">
            <GatedButton
              gate="ai.use"
              variant="default"
              className="rounded-full"
              size="sm"
              disabled={enrichState === 'loading'}
              onClick={() => onInvestigate(alertToDoc(detail), hostGroups)}
              title={enrichState === 'loading' ? t('resolving') : t('investigateTitle')}
            >
              <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} className="size-3.5" aria-hidden="true" /> {t('investigate')}
            </GatedButton>
            <ThinkingToggle />
            <Button
              variant="outline"
              className="rounded-full"
              size="sm"
              onClick={() => onSendToTriage(alertToDoc(detail), t('triageSourceNote', { name: detail.rule_name || detail.alert_id }), hostGroups)}
              title={t('sendToTriageTitle')}
            >
              <HugeiconsIcon icon={ListChecksIcon} strokeWidth={2} className="size-3.5" aria-hidden="true" /> {t('sendToTriage')}
            </Button>
          </div>
          {detail.status === 'problem' && !detail.acknowledged && (
            <GatedButton gate="problem.ack"
              variant="outline"
              size="sm"
              disabled={acking}
              onClick={async () => {
                setAcking(true)
                const ids = await ackEvents([detail])
                setAcking(false)
                if (!ids?.includes(String(detail.eventid))) return
                setDetail((d) => ({ ...d, acknowledged: true }))
                onAcknowledged(ids)
              }}
            >
              <HugeiconsIcon icon={acking ? Loading03Icon : Tick02Icon} strokeWidth={2} className={cn('size-3.5', acking && 'animate-spin')} aria-hidden="true" /> {t('ackInZabbix')}
            </GatedButton>
          )}
          <Button
            variant="outline"
            size="sm"
            disabled={!zabbixUrl}
            onClick={() => zabbixUrl && window.open(zabbixUrl, '_blank', 'noopener,noreferrer')}
          >
            <HugeiconsIcon icon={ExternalLinkIcon} strokeWidth={2} className="size-3.5" aria-hidden="true" /> {t('openInZabbix')}
          </Button>
          {link?.event_url && (
            <Button variant="outline" size="sm" onClick={() => window.open(link.problems_url, '_blank', 'noopener,noreferrer')}>
              <HugeiconsIcon icon={ExternalLinkIcon} strokeWidth={2} className="size-3.5" aria-hidden="true" /> {t('openHostProblems')}
            </Button>
          )}
          <Button variant="outline" className="rounded-full" size="sm" onClick={() => void copyId()} disabled={!detail.eventid}>
            <HugeiconsIcon icon={copied ? CheckIcon : CopyIcon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
            {copied ? c('copied') : t('copyEventId')}
          </Button>
        </SheetFooter>
      </SheetContent>
    </Sheet>
  )
}

function HostContext({ e }: { e: AlertEnrichment }) {
  const t = useT(alertsCopy)
  const inv = Object.entries(e.inventory)
  const avail = (a?: string) => (a === '1' ? t('ifAvailable') : a === '2' ? t('ifUnavailable') : t('ifUnknown'))
  return (
    <div className="space-y-3 rounded-lg bg-accent p-3 [box-shadow:var(--shadow-ring-light)]">
      <dl className="grid grid-cols-[minmax(0,120px)_1fr] gap-x-4 gap-y-1.5">
        <dt className="text-12 text-muted-foreground">{t('rowHost')}</dt>
        <dd className="break-all font-mono text-12 text-foreground">{e.host.name || e.host.host}</dd>
        <dt className="text-12 text-muted-foreground">{t('hostGroups')}</dt>
        <dd className="break-all text-12 text-foreground">{e.groups.join(', ') || '—'}</dd>
        <dt className="text-12 text-muted-foreground">{t('hostInterfaces')}</dt>
        <dd className="space-y-0.5 text-12 text-foreground">
          {e.interfaces.length === 0
            ? '—'
            : e.interfaces.map((i, n) => (
                <div key={n} className={cn('font-mono', i.available === '2' && 'text-destructive')}>
                  {IFACE_TYPE[i.type] ?? i.type} {i.ip || i.dns}
                  {i.port ? `:${i.port}` : ''} · {avail(i.available)}
                  {i.error ? ` · ${i.error}` : ''}
                </div>
              ))}
        </dd>
      </dl>
      {inv.length > 0 && (
        <div className="space-y-1">
          <p className="text-12 font-medium text-fg-muted">{t('hostInventory')}</p>
          <dl className="grid grid-cols-[minmax(0,120px)_1fr] gap-x-4 gap-y-1">
            {inv.map(([k, v]) => (
              <div key={k} className="contents">
                <dt className="font-mono text-11 text-muted-foreground">{k}</dt>
                <dd className="break-all text-12 text-foreground">{v}</dd>
              </div>
            ))}
          </dl>
        </div>
      )}
      {e.recent_problems.length > 0 && (
        <div className="space-y-1">
          <p className="text-12 font-medium text-fg-muted">{t('hostRecentProblems')}</p>
          <ul className="space-y-1">
            {e.recent_problems.map((p) => (
              <li key={p.eventid} className="flex items-center gap-2 text-12">
                <Pill tone={SEV_TONE[p.severity_name] ?? 'sev-info'}>{severityLabel(p.severity_name)}</Pill>
                <span className="min-w-0 flex-1 truncate" title={p.name}>{p.name}</span>
                <span className="shrink-0 font-mono text-11 text-muted-foreground">
                  {formatTs(new Date(Number(p.clock) * 1000).toISOString())}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

export default RealtimeAlertsPage
