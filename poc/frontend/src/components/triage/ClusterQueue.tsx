// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useId, useMemo, useState, type ComponentProps, type ReactNode } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  Cancel01Icon, Clock01Icon, CopyIcon, HierarchyIcon, LayoutThreeColumnIcon, SparklesIcon, Tick02Icon,
} from '@hugeicons/core-free-icons'
import { useTable, type ColumnDef, type RowSelectionState } from '@tanstack/react-table'

import { cn } from '@/lib/utils'
import { useT } from '@/lib/i18n'
import { SeverityBadge } from '@/components/severity-badge'
import { STATUS_ORDER, statusLabel, type TriageStatus } from '@/lib/triageStatus'
import { fmtTime, normalizeSev } from '@/lib/triageView'
import type { TriageCluster } from '@/lib/api/triage'
import { commonCopy } from '@/locales/common'
import { triageCopy } from '@/locales/triage'
import { Badge, type BadgeProps } from '@/components/reui/badge'
import { DataGrid, dataGridFeatures, type DataGridFeatures } from '@/components/reui/data-grid/data-grid'
import { DataGridColumnHeader } from '@/components/reui/data-grid/data-grid-column-header'
import { DataGridScrollArea } from '@/components/reui/data-grid/data-grid-scroll-area'
import {
  DataGridTable, DataGridTableRowSelect, DataGridTableRowSelectAll,
} from '@/components/reui/data-grid/data-grid-table'
import { Frame, FrameDescription, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Separator } from '@/components/ui/separator'
import {
  Sheet, SheetClose, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle,
} from '@/components/ui/sheet'

/*
 * 处置队列：
 * 分档队列表 + 勾选后出现的批量处置条 + 点行打开的详情 Sheet。
 * 风暴根因分组带「根因 · 下游 N 台」徽标，抽屉里说清楚它收了多少。
 * 只读账号（viewer）看得到状态，改不了：没有勾选列，处置下拉禁用。
 */

const STATUS_VARIANT: Record<TriageStatus, BadgeProps['variant']> = {
  open: 'outline',
  handled: 'success-light',
  fp: 'secondary',
  escalated: 'destructive-light',
}

/**
 * 「调查」按钮：`reason` 非空时点不动并说明原因（没有 ai.use / 定不出主机组）。
 * 和 GatedButton 一样用 aria-disabled，保持可聚焦、原因读得到。
 */
export function InvestigateButton({ reason, className, onClick, ...props }: ComponentProps<typeof Button> & { reason?: string }) {
  const hintId = useId()
  if (!reason) return <Button className={className} onClick={onClick} {...props} />
  return (
    <>
      <Button
        {...props}
        aria-disabled="true"
        aria-describedby={hintId}
        title={reason}
        className={cn('aria-disabled:cursor-not-allowed aria-disabled:opacity-50', className)}
        onClick={(e) => { e.preventDefault(); e.stopPropagation() }}
      />
      <span id={hintId} className="sr-only">{reason}</span>
    </>
  )
}

export function ClusterQueue({
  clusters, statuses, compareIds, readOnly, active, onActiveChange,
  onChangeStatus, onToggleCompare, onInvestigate, investigateBlock, emptyText,
}: {
  clusters: TriageCluster[]
  statuses: Record<string, TriageStatus>
  compareIds: string[]
  readOnly: boolean
  active: TriageCluster | null
  onActiveChange: (c: TriageCluster | null) => void
  /** Resolves false when the user cancelled the confirmation. */
  onChangeStatus: (cs: TriageCluster[], next: TriageStatus) => Promise<boolean> | void
  onToggleCompare: (id: string) => void
  onInvestigate: (c: TriageCluster) => void
  /** 非空 = 这一组不能调查的原因。 */
  investigateBlock: (c: TriageCluster) => string
  emptyText: string
}) {
  const t = useT(triageCopy)
  const [rowSelection, setRowSelection] = useState<RowSelectionState>({})

  const columns = useMemo<ColumnDef<DataGridFeatures, TriageCluster>[]>(() => {
    const cols: ColumnDef<DataGridFeatures, TriageCluster>[] = [
      {
        accessorKey: 'priority_rank',
        id: 'rank',
        header: ({ column }) => <DataGridColumnHeader title="#" column={column} />,
        cell: ({ row }) => <span className="font-semibold tabular-nums">#{row.original.priority_rank}</span>,
        size: 56,
        enableSorting: true,
        meta: { headerTitle: '#' },
      },
      {
        accessorKey: 'severity',
        id: 'severity',
        header: ({ column }) => <DataGridColumnHeader title={t('colSeverity')} column={column} />,
        cell: ({ row }) => <SeverityBadge severity={normalizeSev(row.original.severity)} />,
        size: 96,
        enableSorting: true,
        meta: { headerTitle: t('colSeverity') },
      },
      {
        accessorKey: 'attack_intent',
        id: 'intent',
        header: ({ column }) => <DataGridColumnHeader title={t('colIntent')} column={column} />,
        cell: ({ row }) => {
          const c = row.original
          return (
            <div className="flex min-w-0 flex-col gap-0.5">
              <span className="flex min-w-0 items-center gap-1.5">
                {/* 意图名是打开抽屉的按钮：整行点击只认鼠标，键盘和读屏靠它。 */}
                <button
                  type="button"
                  className="truncate text-left font-medium hover:underline focus-visible:underline focus-visible:outline-none"
                  onClick={(e) => { e.stopPropagation(); onActiveChange(c) }}
                >
                  {c.attack_intent || c.rule_id}
                </button>
                {c.is_root_cause && <RootBadge n={c.symptom_hosts ?? 0} />}
              </span>
              <code className="truncate font-mono text-11 text-muted-foreground">{c.subject_value}</code>
            </div>
          )
        },
        minSize: 240,
        enableSorting: false,
        meta: { headerTitle: t('colIntent'), autoSize: true },
      },
      {
        accessorKey: 'count',
        id: 'count',
        header: ({ column }) => <DataGridColumnHeader title={t('colCount')} column={column} />,
        cell: ({ row }) => <span className="tabular-nums">{row.original.count}</span>,
        size: 80,
        enableSorting: true,
        meta: { headerTitle: t('colCount') },
      },
      {
        accessorKey: 'last_seen',
        id: 'span',
        header: ({ column }) => <DataGridColumnHeader title={t('colSpan')} column={column} />,
        cell: ({ row }) => (
          <span className="inline-flex items-center gap-1 whitespace-nowrap font-mono text-11 text-muted-foreground">
            <HugeiconsIcon icon={Clock01Icon} strokeWidth={2} className="size-3" aria-hidden="true" />
            {fmtTime(row.original.first_seen)} → {fmtTime(row.original.last_seen)}
          </span>
        ),
        size: 200,
        enableSorting: true,
        meta: { headerTitle: t('colSpan') },
      },
      {
        id: 'status',
        header: ({ column }) => <DataGridColumnHeader title={t('dispositionLabel')} column={column} />,
        cell: ({ row }) => {
          const c = row.original
          const st = statuses[c.cluster_id] ?? 'open'
          return (
            <div onClick={(e) => e.stopPropagation()} onPointerDown={(e) => e.stopPropagation()}>
              <Select value={st} disabled={readOnly} onValueChange={(v) => onChangeStatus([c], (v ?? st) as TriageStatus)}>
                <SelectTrigger size="sm" className="h-7! w-28" aria-label={t('dispositionLabel')}>
                  <SelectValue>
                    {(v) => <Badge size="sm" variant={STATUS_VARIANT[String(v) as TriageStatus]}>{statusLabel(String(v) as TriageStatus)}</Badge>}
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  {STATUS_ORDER.map((s) => <SelectItem key={s} value={s}>{statusLabel(s)}</SelectItem>)}
                </SelectContent>
              </Select>
            </div>
          )
        },
        size: 130,
        enableSorting: false,
        meta: { headerTitle: t('dispositionLabel') },
      },
      {
        id: 'actions',
        header: () => <span className="sr-only">{t('colActions')}</span>,
        cell: ({ row }) => {
          const c = row.original
          const inCompare = compareIds.includes(c.cluster_id)
          return (
            <div className="flex items-center justify-end gap-1" onClick={(e) => e.stopPropagation()} onPointerDown={(e) => e.stopPropagation()}>
              <Button
                variant={inCompare ? 'secondary' : 'ghost'}
                size="icon-sm"
                aria-pressed={inCompare}
                aria-label={t('compare')}
                title={t('addToCompareTitle')}
                onClick={() => onToggleCompare(c.cluster_id)}
              >
                <HugeiconsIcon icon={LayoutThreeColumnIcon} strokeWidth={2} className="size-3.5" />
              </Button>
              <InvestigateButton variant="ghost" size="sm" onClick={() => onInvestigate(c)} title={t('investigateTitle')} reason={investigateBlock(c)}>
                <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} className="size-3.5" />
                {t('investigate')}
              </InvestigateButton>
            </div>
          )
        },
        size: 130,
        enableSorting: false,
        enableResizing: false,
      },
    ]
    if (!readOnly) {
      cols.unshift({
        id: 'select',
        header: () => <DataGridTableRowSelectAll />,
        cell: ({ row }) => <DataGridTableRowSelect row={row} />,
        enableSorting: false,
        enableResizing: false,
        size: 40,
        meta: { cellClassName: '', headerClassName: '' },
      })
    }
    return cols
  }, [t, statuses, compareIds, readOnly, onChangeStatus, onToggleCompare, onInvestigate, investigateBlock, onActiveChange])

  const table = useTable({
    features: dataGridFeatures,
    columns,
    data: clusters,
    getRowId: (r) => r.cluster_id,
    state: { rowSelection },
    enableRowSelection: !readOnly,
    onRowSelectionChange: setRowSelection,
  })
  const selected = table.getSelectedRowModel().rows.map((r) => r.original)

  const bulk = async (next: TriageStatus) => {
    // 取消了「升级」确认就留着勾选，不用重新勾。
    if ((await onChangeStatus(selected, next)) === false) return
    setRowSelection({})
  }

  return (
    <>
      <DataGrid
        table={table}
        recordCount={clusters.length}
        emptyMessage={emptyText}
        onRowClick={(c) => onActiveChange(c)}
        tableLayout={{ dense: true, rowBorder: true, headerSticky: true, columnsResizable: false, columnsMovable: false }}
        tableClassNames={{
          bodyRow: '[&>td]:h-14',
          edgeCell: 'first:ps-(--frame-panel-header-px) last:pe-(--frame-panel-header-px)',
        }}
      >
        <Frame dense spacing="sm" className="w-full min-w-0">
          <FrameHeader className="flex-row items-center justify-between gap-3">
            <div className="flex flex-col gap-px">
              <FrameTitle className="text-balance">{t('queueTitle')}</FrameTitle>
              <FrameDescription className="text-xs text-pretty">{t('queueDesc', { n: clusters.length })}</FrameDescription>
            </div>
          </FrameHeader>
          <FramePanel className="p-0! shadow-none!">
            {selected.length > 0 && (
              <>
                <div className="flex flex-col gap-3 bg-muted/25 px-(--frame-panel-header-px) py-3 lg:flex-row lg:items-center lg:justify-between">
                  <div className="flex min-w-0 flex-col gap-0.5">
                    <span className="text-sm font-medium">{t('bulkSelected', { n: selected.length })}</span>
                    <span className="text-xs text-muted-foreground">{t('bulkHint')}</span>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Button size="sm" onClick={() => void bulk('handled')}>
                      <HugeiconsIcon icon={Tick02Icon} strokeWidth={2} className="size-3.5" />
                      {statusLabel('handled')}
                    </Button>
                    <Button size="sm" variant="outline" onClick={() => void bulk('fp')}>{statusLabel('fp')}</Button>
                    <Button size="sm" variant="outline" onClick={() => void bulk('escalated')}>{statusLabel('escalated')}</Button>
                    <Button size="sm" variant="outline" onClick={() => void bulk('open')}>{statusLabel('open')}</Button>
                    <Button size="sm" variant="ghost" onClick={() => setRowSelection({})}>
                      <HugeiconsIcon icon={Cancel01Icon} strokeWidth={2} className="size-3.5" />
                      {t('clearSelection')}
                    </Button>
                  </div>
                </div>
                <Separator />
              </>
            )}
            <DataGridScrollArea>
              <DataGridTable />
            </DataGridScrollArea>
          </FramePanel>
        </Frame>
      </DataGrid>

      <ClusterDetailSheet
        cluster={active}
        status={active ? statuses[active.cluster_id] ?? 'open' : 'open'}
        readOnly={readOnly}
        onOpenChange={(v) => !v && onActiveChange(null)}
        onChangeStatus={onChangeStatus}
        onInvestigate={onInvestigate}
        investigateBlock={investigateBlock}
      />
    </>
  )
}

export function RootBadge({ n }: { n: number }) {
  const t = useT(triageCopy)
  return (
    <Badge size="sm" variant="destructive-light" className="shrink-0">
      <HugeiconsIcon icon={HierarchyIcon} strokeWidth={2} aria-hidden="true" />
      {n > 0 ? t('rootCauseOf', { n }) : t('rootCause')}
    </Badge>
  )
}

/* ---------------- 详情抽屉 ---------------- */

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <span className="text-11 font-medium uppercase tracking-wide text-muted-foreground">{label}</span>
      <div className="text-sm leading-relaxed">{children}</div>
    </div>
  )
}

function ClusterDetailSheet({
  cluster, status, readOnly, onOpenChange, onChangeStatus, onInvestigate, investigateBlock,
}: {
  cluster: TriageCluster | null
  status: TriageStatus
  readOnly: boolean
  onOpenChange: (v: boolean) => void
  /** Resolves false when the user cancelled the confirmation. */
  onChangeStatus: (cs: TriageCluster[], next: TriageStatus) => Promise<boolean> | void
  onInvestigate: (c: TriageCluster) => void
  investigateBlock: (c: TriageCluster) => string
}) {
  const t = useT(triageCopy)
  const cc = useT(commonCopy)
  const [copied, setCopied] = useState(false)
  const sev = cluster ? normalizeSev(cluster.severity) : 'info'

  return (
    <Sheet open={cluster !== null} onOpenChange={onOpenChange}>
      <SheetContent side="right" variant="inset" showCloseButton={false} className="flex flex-col gap-0 p-0">
        {cluster && (
          <>
            <SheetHeader className="shrink-0 gap-2 border-b px-5 pt-5 pb-4">
              <div className="flex items-start justify-between gap-3">
                <div className="flex min-w-0 flex-col gap-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-lg font-semibold tabular-nums">#{cluster.priority_rank}</span>
                    <SeverityBadge severity={sev} />
                    <Badge size="sm" variant={STATUS_VARIANT[status]}>{statusLabel(status)}</Badge>
                    {cluster.is_root_cause && <RootBadge n={cluster.symptom_hosts ?? 0} />}
                    {cluster.is_likely_fp && <Badge size="sm" variant="secondary">{t('likelyFp')}</Badge>}
                  </div>
                  <SheetTitle className="text-base">{cluster.attack_intent || cluster.rule_id}</SheetTitle>
                  <SheetDescription className="font-mono text-xs">
                    {t('problems', { n: cluster.count })} · {fmtTime(cluster.first_seen)} → {fmtTime(cluster.last_seen)}
                  </SheetDescription>
                </div>
                <SheetClose render={<Button variant="ghost" size="icon-sm" aria-label={cc('close')} className="-me-1.5 -mt-1.5" />}>
                  <HugeiconsIcon icon={Cancel01Icon} strokeWidth={2} className="size-4" />
                </SheetClose>
              </div>
            </SheetHeader>

            <div className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto px-5 py-4">
              <Row label={t('colSubject')}>
                <div className="flex items-center justify-between gap-3 rounded-md bg-accent px-3 py-2 [box-shadow:var(--shadow-ring-light)]">
                  <code className="break-all font-mono text-12">{cluster.subject_value}</code>
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    aria-label={cc('copy')}
                    onClick={() => {
                      void navigator.clipboard?.writeText(cluster.subject_value)
                      setCopied(true)
                      window.setTimeout(() => setCopied(false), 1200)
                    }}
                  >
                    <HugeiconsIcon icon={copied ? Tick02Icon : CopyIcon} strokeWidth={2} className={cn('size-3.5', copied && 'text-success')} />
                  </Button>
                </div>
              </Row>
              <Row label={t('recommendation')}>
                <p className="text-fg-strong">{cluster.recommendation || '—'}</p>
              </Row>
              {cluster.is_likely_fp && cluster.fp_reason && (
                <Row label={t('likelyFp')}>
                  <p className="text-muted-foreground">{cluster.fp_reason}</p>
                </Row>
              )}
              <Row label={t('dispositionLabel')}>
                <div className="flex flex-wrap gap-1.5">
                  {STATUS_ORDER.map((s) => (
                    <Button
                      key={s}
                      size="sm"
                      disabled={readOnly}
                      variant={status === s ? 'default' : 'outline'}
                      aria-pressed={status === s}
                      onClick={() => onChangeStatus([cluster], s)}
                    >
                      {statusLabel(s)}
                    </Button>
                  ))}
                </div>
                {readOnly && <p className="mt-1.5 text-xs text-muted-foreground">{t('readOnlyHint')}</p>}
              </Row>
              <Row label={t('alertIdsLabel', { n: cluster.alert_ids.length })}>
                <div className="flex flex-wrap gap-1.5">
                  {cluster.alert_ids.slice(0, 40).map((id) => (
                    <code key={id} className="rounded-full bg-accent px-2 py-0.5 font-mono text-11 [box-shadow:var(--shadow-ring-light)]">{id}</code>
                  ))}
                  {cluster.alert_ids.length > 40 && (
                    <span className="font-mono text-11 text-muted-foreground">+{cluster.alert_ids.length - 40}</span>
                  )}
                </div>
              </Row>
            </div>

            <SheetFooter className="shrink-0 flex-row justify-end gap-2 border-t px-5 py-3">
              <InvestigateButton onClick={() => onInvestigate(cluster)} reason={investigateBlock(cluster)}>
                <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} className="size-3.5" />
                {t('investigate')}
              </InvestigateButton>
            </SheetFooter>
          </>
        )}
      </SheetContent>
    </Sheet>
  )
}
