// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useMemo, useState } from 'react'
import { Link, useNavigate } from '@tanstack/react-router'
import { HugeiconsIcon } from '@hugeicons/react'
import { Cancel01Icon, Search01Icon } from '@hugeicons/core-free-icons'
import { useTable, type ColumnDef } from '@tanstack/react-table'

import type { RealtimeAlert } from '@/lib/api/alerts'
import { SeverityBadge } from '@/components/severity-badge'
import { useT, uiLocale } from '@/lib/i18n'
import { postureCopy } from '@/locales/posture'
import { DataGrid, dataGridFeatures, type DataGridFeatures } from '@/components/reui/data-grid/data-grid'
import { DataGridColumnHeader } from '@/components/reui/data-grid/data-grid-column-header'
import { DataGridScrollArea } from '@/components/reui/data-grid/data-grid-scroll-area'
import { DataGridTable } from '@/components/reui/data-grid/data-grid-table'
import { Frame, FrameDescription, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupInput } from '@/components/ui/input-group'

/*
 * 「最新告警」：Frame 卡头带搜索框，面板里一张
 * 紧凑 DataGrid，整行可点直达实时告警页的这一条。数据就是态势页已经拉的那几条，
 * 客户端搜索，不分页。
 */

export function RecentAlertsGrid({
  alerts,
  emptyText,
}: {
  alerts: RealtimeAlert[]
  emptyText: string
}) {
  const t = useT(postureCopy)
  const navigate = useNavigate()
  const [query, setQuery] = useState('')

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return alerts
    return alerts.filter((a) => `${a.rule_name} ${a.host}`.toLowerCase().includes(q))
  }, [alerts, query])

  const columns = useMemo<ColumnDef<DataGridFeatures, RealtimeAlert>[]>(() => [
    {
      accessorKey: 'severity',
      id: 'severity',
      header: ({ column }) => <DataGridColumnHeader title={t('colSeverity')} column={column} />,
      cell: ({ row }) => <SeverityBadge severity={row.original.severity} />,
      size: 88,
      enableSorting: false,
      meta: { headerTitle: t('colSeverity') },
    },
    {
      accessorKey: 'rule_name',
      id: 'trigger',
      header: ({ column }) => <DataGridColumnHeader title={t('colTrigger')} column={column} />,
      // 触发器名是真链接：整行点击只认鼠标，键盘和读屏要靠它进详情。
      cell: ({ row }) => (
        <Link
          to="/alerts"
          search={{ alert: row.original.alert_id }}
          onClick={(e) => e.stopPropagation()}
          className="block truncate font-medium hover:underline focus-visible:underline focus-visible:outline-none"
          title={row.original.rule_name}
        >
          {row.original.rule_name}
        </Link>
      ),
      minSize: 160,
      enableSorting: false,
      meta: { headerTitle: t('colTrigger'), autoSize: true },
    },
    {
      accessorKey: 'host',
      id: 'host',
      header: ({ column }) => <DataGridColumnHeader title={t('colHost')} column={column} />,
      cell: ({ row }) => (
        <span className="block truncate font-mono text-xs text-muted-foreground">{row.original.host || '—'}</span>
      ),
      size: 120,
      enableSorting: false,
      meta: { headerTitle: t('colHost') },
    },
    {
      accessorKey: '@timestamp',
      id: 'time',
      header: ({ column }) => <DataGridColumnHeader title={t('colTime')} column={column} />,
      cell: ({ row }) => (
        <span className="whitespace-nowrap font-mono text-xs tabular-nums text-muted-foreground">
          {new Date(row.original['@timestamp']).toLocaleString(uiLocale(), {
            month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
          })}
        </span>
      ),
      size: 112,
      enableSorting: false,
      meta: { headerTitle: t('colTime') },
    },
  ], [t])

  const table = useTable({
    features: dataGridFeatures,
    columns,
    data: rows,
    getRowId: (r) => r.alert_id,
  })

  return (
    <DataGrid
      table={table}
      recordCount={rows.length}
      emptyMessage={emptyText}
      onRowClick={(r) => void navigate({ to: '/alerts', search: { alert: r.alert_id } })}
      tableLayout={{ dense: true, rowBorder: true, headerSticky: false, columnsVisibility: false, columnsResizable: false, columnsMovable: false }}
      tableClassNames={{
        bodyRow: '[&>td]:h-11',
        edgeCell: 'first:ps-(--frame-panel-header-px) last:pe-(--frame-panel-header-px)',
      }}
    >
      <Frame dense className="flex h-full min-w-0 flex-col">
        <FrameHeader className="flex-col gap-2 @md:flex-row @md:items-center @md:justify-between">
          <div className="flex flex-col gap-px">
            <FrameTitle>{t('recentTitle')}</FrameTitle>
            {query.trim() && rows.length !== alerts.length && (
              <FrameDescription className="text-xs">{rows.length} / {alerts.length}</FrameDescription>
            )}
          </div>
          <InputGroup className="w-full @md:w-56">
            <InputGroupAddon>
              <HugeiconsIcon icon={Search01Icon} strokeWidth={2} aria-hidden="true" />
            </InputGroupAddon>
            <InputGroupInput
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t('recentSearch')}
              aria-label={t('recentSearch')}
            />
            {query.length > 0 && (
              <InputGroupAddon align="inline-end">
                <InputGroupButton size="icon-xs" aria-label={t('clearSearch')} onClick={() => setQuery('')}>
                  <HugeiconsIcon icon={Cancel01Icon} strokeWidth={2} aria-hidden="true" />
                </InputGroupButton>
              </InputGroupAddon>
            )}
          </InputGroup>
        </FrameHeader>
        <FramePanel className="min-h-0 flex-1 p-0!">
          <DataGridScrollArea>
            <DataGridTable />
          </DataGridScrollArea>
        </FramePanel>
      </Frame>
    </DataGrid>
  )
}
