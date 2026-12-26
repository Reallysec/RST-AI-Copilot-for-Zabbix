// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useMemo, useRef, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  Analytics01Icon, Cancel01Icon, CopyIcon, Loading03Icon, Search01Icon, SendIcon,
  SparklesIcon, Table01Icon, TriangleAlertIcon,
} from '@hugeicons/core-free-icons'
import { toast } from 'sonner'
import { useTable, type ColumnDef, type PaginationState } from '@tanstack/react-table'

import { api, type ApiError } from '@/lib/api'
import { fetchFieldDict, type FieldDictField, type FieldDictResult } from '@/lib/api/fieldDict'
import {
  bucketOf, cardinalityPct, computeOverview, filterFields, formatSampleValue, suggestGroups, TYPE_BUCKETS,
  type TypeBucket,
} from '@/lib/fieldDict'
import { setPending } from '@/lib/history'
import { getPrefs } from '@/lib/prefs'
import { useT, translate, type Translate, uiLocale } from '@/lib/i18n'
import { fieldDictCopy, type FieldDictKey } from '@/locales/fieldDict'
import { cn } from '@/lib/utils'
import { IndexCombobox } from '@/components/IndexCombobox'
import { MixDonut, type DonutSlice } from '@/components/charts/mix-donut'
import { MetricGrid, type MetricCardData } from '@/components/metric-grid'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import {
  DataGrid, dataGridFeatures, type DataGridFeatures,
} from '@/components/reui/data-grid/data-grid'
import { DataGridColumnHeader } from '@/components/reui/data-grid/data-grid-column-header'
import { DataGridPagination } from '@/components/reui/data-grid/data-grid-pagination'
import { DataGridScrollArea } from '@/components/reui/data-grid/data-grid-scroll-area'
import { DataGridTable } from '@/components/reui/data-grid/data-grid-table'
import {
  Frame, FrameFooter, FrameHeader, FramePanel, FrameTitle,
} from '@/components/reui/frame'
import { PageHeader } from '@/components/shell/page-header'
import { Button } from '@/components/ui/button'
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
import {
  InputGroup, InputGroupAddon, InputGroupButton, InputGroupInput,
} from '@/components/ui/input-group'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Separator } from '@/components/ui/separator'
import { HintTip } from '@/components/hint-tip'

/*
 * 监控项字典 —— 扫一个主机组下的全部监控项 key，给出值类型、不同取值数和最新
 * 取值，让人在问问题之前先摸清有哪些指标可问。
 *
 * 版式：PageHeader（主机组选择 + 扫描按钮）、
 * 一排概览（MetricGrid + 值类型 MixDonut）、一张 Frame 卡装 data-grid + 分页。
 * 数据模型：index = 主机组，doc_count = 有监控项的主机数，字段 = 监控项
 * key，样本 = 各主机的 lastvalue。
 *
 * 大模板一个组几千个 key，后端会截断到前 N 个。所以过滤框
 * 除了本地筛，还会防抖地把关键词下推给后端（item.get search），截断之外的 key
 * 也能搜到。
 */

type Phase = 'idle' | 'loading' | 'ready' | 'error'

const PAGE_SIZE = 25


const BUCKET_KEY: Record<TypeBucket, FieldDictKey> = {
  all: 'typeAll',
  numeric: 'typeNumeric',
  character: 'typeCharacter',
  text: 'typeText',
  log: 'typeLog',
  other: 'typeOther',
}

const TYPE_FILTERS: TypeBucket[] = ['all', ...TYPE_BUCKETS]

/* 值类型的语义配色：数值能算能比阈值，字符/日志只能匹配。走 Badge 的语义 variant。 */
const TYPE_VARIANT: Record<TypeBucket, 'primary-light' | 'success-light' | 'warning-light' | 'secondary'> = {
  all: 'secondary',
  numeric: 'success-light',
  character: 'primary-light',
  log: 'warning-light',
  text: 'secondary',
  other: 'secondary',
}

export function FieldDictPage() {
  const t = useT(fieldDictCopy)
  const [index, setIndex] = useState(() => getPrefs().defaultIndex || '')
  // 示例只取这台实例上真有的主机组（取不到就不给示例）。
  const [sampleGroups, setSampleGroups] = useState<string[]>([])
  useEffect(() => {
    let live = true
    api.indices().then((r) => live && setSampleGroups(suggestGroups(r.indices))).catch(() => {})
    return () => { live = false }
  }, [])
  const [phase, setPhase] = useState<Phase>('idle')
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [data, setData] = useState<FieldDictResult | null>(null)
  const [filterText, setFilterText] = useState('')
  const [activeBucket, setActiveBucket] = useState<TypeBucket>('all')
  const [pagination, setPagination] = useState<PaginationState>({ pageIndex: 0, pageSize: PAGE_SIZE })
  // 代次守卫：扫描和过滤词下推各有一个计数，只认最新的响应。下推的结果在它发出后
  // 又扫了一次（可能换了组）或又下推了一次时作废；扫描只看扫描自己的计数。
  const scanGen = useRef(0)
  const refineGen = useRef(0)
  // 扫描进行中不下推过滤词：下推用的还是旧组，晚回来会盖掉新组的结果。
  const scanning = useRef(false)

  async function copyText(text: string) {
    try {
      await navigator.clipboard.writeText(text)
      toast.success(t('copied', { text }))
    } catch {
      toast.error(t('errCopy'))
    }
  }

  async function onScan() {
    const idx = index.trim()
    if (!idx) { setErrorMsg(t('errIndexRequired')); setPhase('error'); return }
    setPhase('loading'); setErrorMsg(null)
    const gen = ++scanGen.current
    scanning.current = true
    try {
      const r = await fetchFieldDict({ index: idx, q: filterText.trim() || undefined })
      if (gen !== scanGen.current) return
      setData(r); setPhase('ready')
      setPagination((p) => ({ ...p, pageIndex: 0 }))
    } catch (e) {
      if (gen !== scanGen.current) return
      setErrorMsg((e as ApiError).message || t('errScan')); setPhase('error')
    } finally {
      if (gen === scanGen.current) scanning.current = false
    }
  }

  function onInsertQuestion(field: FieldDictField) {
    setPending({
      question: t('aggQuestion', { field: field.name }),
      index: index.trim() || undefined,
    })
    toast.success(t('stagedToQuery'))
  }

  // 已经扫过一个组时，过滤词防抖下推给后端，让截断之外的 key 也能被搜到。
  // 静默替换 data，不进 loading 态；失败就留着当前结果（本地筛照样生效）。
  useEffect(() => {
    if (!data) return
    const idx = data.index
    const timer = setTimeout(() => {
      if (scanning.current) return
      const gen = ++refineGen.current
      const scan = scanGen.current
      fetchFieldDict({ index: idx, q: filterText.trim() || undefined })
        .then((r) => {
          if (gen === refineGen.current && scan === scanGen.current && !scanning.current) setData(r)
        })
        .catch(() => { /* keep current data on a failed refine */ })
    }, 400)
    return () => clearTimeout(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only the filter text should re-query
  }, [filterText])

  const filtered = useMemo<FieldDictField[]>(
    () => (data ? filterFields(data.fields, filterText, activeBucket) : []),
    [data, filterText, activeBucket],
  )

  const overview = useMemo(() => (data ? computeOverview(data.fields) : null), [data])
  const maxCardinality = overview?.maxCardinality ?? 0

  const slices = useMemo<DonutSlice[]>(() => {
    if (!overview) return []
    return TYPE_BUCKETS
      .map((b) => ({ key: b, name: t(BUCKET_KEY[b]), count: overview.byBucket[b] }))
      .filter((s) => s.count > 0)
  }, [overview, t])

  // 换筛选就回第一页，否则「第 8 页」会落在只剩 3 页的结果里，看起来像空表。
  useEffect(() => {
    setPagination((p) => (p.pageIndex === 0 ? p : { ...p, pageIndex: 0 }))
  }, [filterText, activeBucket])

  const columns = useMemo<ColumnDef<DataGridFeatures, FieldDictField>[]>(
    () =>
      fieldColumns({
        maxCardinality,
        onCopyName: (f) => void copyText(f.name),
        onCopyValue: (f, v) => void copyText(`${f.name}:"${formatSampleValue(v)}"`),
        onInsert: onInsertQuestion,
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- handlers are stable enough; the bar scale is the real input
    [maxCardinality, index],
  )

  const table = useTable({
    features: dataGridFeatures,
    columns,
    data: filtered,
    pageCount: Math.max(1, Math.ceil(filtered.length / pagination.pageSize)),
    getRowId: (row) => row.name,
    autoResetPageIndex: false,
    state: { pagination },
    onPaginationChange: setPagination,
  })

  const isLoading = phase === 'loading'
  const hasResult = phase === 'ready' && data !== null

  return (
    <div className="@container flex w-full flex-col gap-5">
      <PageHeader
        title={t('title')}
        actions={
          <div className="flex w-full items-center gap-2 sm:w-auto">
            <div className="w-full sm:w-[320px]">
              <IndexCombobox
                value={index}
                onChange={setIndex}
                placeholder={t('indexPlaceholder')}
                disabled={isLoading}
              />
            </div>
            <Button className="shrink-0" onClick={() => void onScan()} disabled={isLoading}>
              <HugeiconsIcon
                icon={isLoading ? Loading03Icon : Search01Icon}
                strokeWidth={2}
                className={cn('size-3.5', isLoading && 'animate-spin')}
              />
              {isLoading ? t('scanning') : t('scan')}
            </Button>
          </div>
        }
      />

      {errorMsg && phase === 'error' && (
        <Alert variant="destructive">
          <HugeiconsIcon icon={TriangleAlertIcon} strokeWidth={2} className="size-4" />
          <AlertDescription>{errorMsg}</AlertDescription>
        </Alert>
      )}

      {!hasResult && (
        <Empty>
          <EmptyHeader>
            <EmptyMedia variant="icon">
              <HugeiconsIcon
                icon={isLoading ? Loading03Icon : SparklesIcon}
                strokeWidth={2}
                className={cn(isLoading && 'animate-spin')}
              />
            </EmptyMedia>
            <EmptyTitle>{t('pickIndexTitle')}</EmptyTitle>
            {sampleGroups.length > 0 && <EmptyDescription>{t('pickIndexDesc')}</EmptyDescription>}
          </EmptyHeader>
          <div className="flex flex-wrap items-center justify-center gap-2">
            {sampleGroups.map((s) => (
              <Button
                key={s}
                variant="outline"
                size="sm"
                className="font-mono"
                disabled={isLoading}
                onClick={() => setIndex(s)}
              >
                {s}
              </Button>
            ))}
          </div>
        </Empty>
      )}

      {/* 四格排成 2×2，高度才和右边的环大致齐。 */}
      {hasResult && data && overview && (
        <section
          aria-label={t('secOverview')}
          className="grid auto-rows-fr items-stretch gap-5 @4xl:grid-cols-3"
        >
          <div className="min-w-0 @4xl:col-span-2">
            <MetricGrid cards={overviewCards(t, data, overview.empty, overview.top)} />
          </div>
          <div className="min-w-0">
            <MixDonut
              title={t('typeMix')}
              centerLabel={t('unitFields')}
              slices={slices}
              emptyText={t('noUsableFields')}
            />
          </div>
        </section>
      )}

      {hasResult && data && (
        <section aria-label={t('secTable')}>
          <DataGrid
            table={table}
            recordCount={filtered.length}
            emptyMessage={t('gridEmpty')}
            tableLayout={{
              dense: true,
              rowBorder: true,
              columnsPinnable: true,
              columnsResizable: false,
              columnsMovable: false,
              columnsVisibility: true,
            }}
            tableClassNames={{
              edgeCell: 'first:ps-(--frame-panel-header-px) last:pe-(--frame-panel-header-px)',
            }}
          >
            <Frame dense spacing="sm" className="flex w-full min-w-0 flex-col [--frame-panel-header-py-adjust:2px]">
              <FrameHeader className="flex-row items-center justify-between gap-3">
                <FrameTitle className="flex items-center gap-1.5">
                  {t('cardTitle')}
                  <HintTip text={t('cardDesc')} />
                </FrameTitle>
              </FrameHeader>

              <FramePanel className="min-h-0 flex-1 bg-card p-0! shadow-none!">
                <div className="flex flex-wrap items-center gap-2 px-3 py-3">
                  <InputGroup className="w-full min-w-48 sm:w-64">
                    <InputGroupAddon align="inline-start">
                      <HugeiconsIcon icon={Search01Icon} strokeWidth={2} aria-hidden="true" />
                    </InputGroupAddon>
                    <InputGroupInput
                      placeholder={t('filterByName')}
                      aria-label={t('filterByName')}
                      value={filterText}
                      onChange={(e) => setFilterText(e.target.value)}
                      className="font-mono text-xs"
                    />
                    {filterText.length > 0 && (
                      <InputGroupAddon align="inline-end">
                        <InputGroupButton aria-label={t('clearFilter')} size="icon-xs" onClick={() => setFilterText('')}>
                          <HugeiconsIcon icon={Cancel01Icon} strokeWidth={2} aria-hidden="true" />
                        </InputGroupButton>
                      </InputGroupAddon>
                    )}
                  </InputGroup>

                  <Select value={activeBucket} onValueChange={(v) => setActiveBucket(v as TypeBucket)}>
                    <SelectTrigger className="w-[170px]" aria-label={t('filterByType')}>
                      <SelectValue>
                        {(v) => t(BUCKET_KEY[(v as TypeBucket) ?? 'all'] ?? 'typeAll')}
                      </SelectValue>
                    </SelectTrigger>
                    <SelectContent>
                      {TYPE_FILTERS.map((b) => (
                        <SelectItem key={b} value={b}>
                          {t(BUCKET_KEY[b])}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>

                  {/* 没筛选时分页那行已经给了总数；只有筛掉了一部分才说「x / 全部」。 */}
                  {filtered.length !== data.fields.length && (
                    <span className="ml-auto font-mono text-xs tabular-nums text-muted-foreground">
                      {t('countFields', {
                        shown: filtered.length.toLocaleString(uiLocale()),
                        total: data.fields.length.toLocaleString(uiLocale()),
                      })}
                    </span>
                  )}
                </div>
                <Separator />
                <DataGridScrollArea>
                  <DataGridTable />
                </DataGridScrollArea>
              </FramePanel>

              <FrameFooter>
                <DataGridPagination sizes={[25, 50, 100]} info={t('paginationInfo')} className="py-0" />
              </FrameFooter>
            </Frame>
          </DataGrid>
        </section>
      )}
    </div>
  )
}

/* ---------------- Overview ---------------- */

/** 主机组说明：一个就写名字，多个只写数量 —— 卡片顶上那行放不下一串组名。 */
function indexLabel(t: Translate<FieldDictKey>, index: string): string {
  const parts = index.split(',').map((x) => x.trim()).filter(Boolean)
  if (parts.length <= 1) return index
  return t('indexCount', { n: parts.length })
}

function overviewCards(
  t: Translate<FieldDictKey>,
  data: FieldDictResult, emptyFields: number, top: FieldDictField | null,
): MetricCardData[] {
  const scanned = data.fields.length
  return [
    {
      detail: indexLabel(t, data.index),
      title: t('kpiDocs'),
      value: data.doc_count.toLocaleString(uiLocale()),
      icon: <HugeiconsIcon icon={Table01Icon} strokeWidth={2} aria-hidden="true" />,
    },
    {
      detail: t('kpiScannedLabel', { n: data.total_fields_in_mapping.toLocaleString(uiLocale()) }),
      title: t('kpiScanned'),
      value: scanned.toLocaleString(uiLocale()),
      // 截断过就是黄的：这个数比组内 key 数小是有原因的，颜色得说出来。
      hint: data.truncated ? t('kpiTruncated') : undefined,
      tone: data.truncated ? 'warning' : undefined,
      icon: <HugeiconsIcon icon={Analytics01Icon} strokeWidth={2} aria-hidden="true" />,
    },
    {
      // 组里有这个 key，却没有一台主机报过值 —— 多半是监控项不支持或采集失败。
      detail: t('kpiEmptyLabel', { n: scanned.toLocaleString(uiLocale()) }),
      title: t('kpiEmpty'),
      value: emptyFields.toLocaleString(uiLocale()),
      tone: emptyFields > 0 ? 'warning' : undefined,
      icon: <HugeiconsIcon icon={TriangleAlertIcon} strokeWidth={2} aria-hidden="true" />,
    },
    {
      detail: top?.name ?? t('kpiTopNone'),
      title: t('kpiTop'),
      value: top?.cardinality_approx?.toLocaleString(uiLocale()) ?? '—',
      icon: <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} aria-hidden="true" />,
    },
  ]
}

/* ---------------- Columns ---------------- */

function fieldColumns({
  maxCardinality, onCopyName, onCopyValue, onInsert,
}: {
  maxCardinality: number
  onCopyName: (f: FieldDictField) => void
  onCopyValue: (f: FieldDictField, v: unknown) => void
  onInsert: (f: FieldDictField) => void
}): ColumnDef<DataGridFeatures, FieldDictField>[] {
  return [
    {
      id: 'name',
      accessorKey: 'name',
      header: ({ column }) => <DataGridColumnHeader title={translate(fieldDictCopy, 'colField')} column={column} />,
      size: 300,
      meta: { cellClassName: 'max-w-[22rem]' },
      cell: ({ row }) => (
        <div className="flex min-w-0 flex-col gap-1.5">
          <span className="font-mono text-xs break-all">{row.original.name}</span>
          {row.original.item_name ? (
            <span className="text-xs text-muted-foreground">
              {row.original.item_name}
              {row.original.units ? ` (${row.original.units})` : ''}
            </span>
          ) : null}
          <Badge size="sm" variant={TYPE_VARIANT[bucketOf(row.original.type)]} className="w-fit font-mono">
            {row.original.type}
          </Badge>
        </div>
      ),
    },
    {
      id: 'cardinality',
      accessorKey: 'cardinality_approx',
      header: ({ column }) => <DataGridColumnHeader title={translate(fieldDictCopy, 'colCardinality')} column={column} />,
      size: 160,
      cell: ({ row }) => <CardinalityCell value={row.original.cardinality_approx} max={maxCardinality} />,
    },
    {
      id: 'samples',
      header: ({ column }) => <DataGridColumnHeader title={translate(fieldDictCopy, 'colSamples')} column={column} />,
      size: 420,
      enableSorting: false,
      meta: { cellClassName: 'max-w-[34rem]' },
      cell: ({ row }) => <SamplesCell field={row.original} onCopy={onCopyValue} />,
    },
    {
      id: 'actions',
      header: '',
      size: 88,
      enableSorting: false,
      meta: { cellClassName: 'text-right' },
      cell: ({ row }) => (
        <div className="flex items-center justify-end gap-1">
          <Button
            variant="ghost"
            size="icon-sm"
            title={translate(fieldDictCopy, 'copyFieldName')}
            aria-label={translate(fieldDictCopy, 'copyFieldName')}
            onClick={() => onCopyName(row.original)}
          >
            <HugeiconsIcon icon={CopyIcon} strokeWidth={2} className="size-3.5" />
          </Button>
          <Button
            variant="ghost"
            size="icon-sm"
            title={translate(fieldDictCopy, 'insertIntoQuery')}
            aria-label={translate(fieldDictCopy, 'insertIntoQuery')}
            onClick={() => onInsert(row.original)}
          >
            <HugeiconsIcon icon={SendIcon} strokeWidth={2} className="size-3.5" />
          </Button>
        </div>
      ),
    },
  ]
}

function CardinalityCell({ value, max }: { value: number | null; max: number }) {
  if (value === null || value === undefined) {
    return <span className="font-mono text-xs text-muted-foreground">—</span>
  }
  const pct = cardinalityPct(value, max)
  return (
    <div className="flex flex-col gap-1.5">
      <span className="font-mono text-xs tabular-nums">{value.toLocaleString(uiLocale())}</span>
      <div className="h-1 w-full max-w-[160px] overflow-hidden rounded-full bg-muted">
        <div className="h-full rounded-full bg-primary/60" style={{ width: `${pct}%` }} />
      </div>
    </div>
  )
}

function SamplesCell({ field, onCopy }: { field: FieldDictField; onCopy: (f: FieldDictField, v: unknown) => void }) {
  const samples = field.samples ?? []
  if (samples.length === 0) return <span className="font-mono text-xs text-muted-foreground">—</span>
  const visible = samples.slice(0, 5)
  const overflow = samples.length - visible.length
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {visible.map((s, i) => {
        const text = formatSampleValue(s.value)
        const display = text.length > 48 ? text.slice(0, 48) + '…' : text
        return (
          <button
            key={`${text}-${i}`}
            type="button"
            onClick={() => onCopy(field, s.value)}
            title={translate(fieldDictCopy, 'copySample', { text: `${field.name}:"${text}"` })}
            className="inline-flex items-center gap-1.5 rounded-full border border-border py-0.5 pl-2 pr-1 font-mono text-xs transition-colors hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
          >
            <span className="break-all">{display}</span>
            <span className="inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-muted px-1 font-mono text-10 tabular-nums text-muted-foreground">
              {s.count}
            </span>
          </button>
        )
      })}
      {overflow > 0 && (
        <Badge size="sm" variant="secondary" className="font-mono">+{overflow}</Badge>
      )}
    </div>
  )
}
