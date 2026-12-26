// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Columns3,
  Loader2,
  ShieldAlert,
  Sparkles,
  X,
} from 'lucide-react'
import type { ExecuteResponse } from '@/lib/api'
import { useT, uiLocale } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { componentsCopy } from '@/locales/components'

// Zabbix problem / event / item objects lead with these — surface them first.
const PREFERRED_COLUMNS = [
  'name',
  'severity',
  'priority',
  'clock',
  'lastvalue',
  'units',
  'key_',
  'hosts',
  'tags',
  'lastclock',
  'eventid',
  'status',
]

const PAGE_SIZE = 25

type SortDir = 'asc' | 'desc'

// Zabbix severity (problem/event) — numeric string → label key + severity pill class.
const ZBX_SEVERITY: Record<string, { label: 'sev0' | 'sev1' | 'sev2' | 'sev3' | 'sev4' | 'sev5'; cls: string }> = {
  '0': { label: 'sev0', cls: 'sev-low' },
  '1': { label: 'sev1', cls: 'sev-info' },
  '2': { label: 'sev2', cls: 'sev-medium' },
  '3': { label: 'sev3', cls: 'sev-medium' },
  '4': { label: 'sev4', cls: 'sev-high' },
  '5': { label: 'sev5', cls: 'sev-critical' },
}

// Columns that carry a Unix epoch (seconds) we should render as a local time.
const TIME_COLUMNS = new Set(['clock', 'lastclock', 'ns', 'r_clock', 'p_clock'])

function isEpochLike(v: unknown): boolean {
  const n = typeof v === 'number' ? v : Number(v)
  // 10-digit second epochs from ~2001 onward.
  return Number.isFinite(n) && n >= 1_000_000_000 && n < 10_000_000_000
}

function formatEpoch(v: unknown): string {
  const n = typeof v === 'number' ? v : Number(v)
  if (!Number.isFinite(n)) return formatCell(v)
  const d = new Date(n * 1000)
  const pad = (x: number) => String(x).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

function getNested(obj: Record<string, unknown>, path: string): unknown {
  const parts = path.split('.')
  let cur: unknown = obj
  for (const p of parts) {
    if (cur && typeof cur === 'object' && p in (cur as object)) {
      cur = (cur as Record<string, unknown>)[p]
    } else {
      return undefined
    }
  }
  return cur
}

function formatCell(v: unknown): string {
  if (v == null) return ''
  if (typeof v === 'string') return v
  if (typeof v === 'number' || typeof v === 'boolean') return String(v)
  if (Array.isArray(v)) return v.map(formatCell).join(', ')
  return JSON.stringify(v)
}

/** Compare two cell values — numeric when both parse as numbers, else lexical. */
function compareCells(a: unknown, b: unknown): number {
  const an = typeof a === 'number' ? a : Number(a)
  const bn = typeof b === 'number' ? b : Number(b)
  const aNum = a !== '' && a != null && !Number.isNaN(an)
  const bNum = b !== '' && b != null && !Number.isNaN(bn)
  if (aNum && bNum) return an - bn
  return formatCell(a).localeCompare(formatCell(b))
}

/** eventid of an actionable (open) problem row, or null. Recovery events
 * (value=0) and rows without an eventid aren't acknowledgeable. */
function actionableEventId(src: Record<string, unknown>): string | null {
  const eventid = src.eventid
  if (eventid == null || eventid === '') return null
  if (src.value !== undefined && String(src.value) === '0') return null
  return String(eventid)
}

interface ResultTableProps {
  response: ExecuteResponse
  onExplain?: (doc: Record<string, unknown>) => void
  onInvestigate?: (doc: Record<string, unknown>) => void
  /** Acknowledge/close a problem event. Resolves true on success. */
  onAck?: (eventid: string, close: boolean) => Promise<boolean>
  /** Acknowledge/close many events at once. Resolves true on success. */
  onAckBatch?: (eventids: string[], close: boolean) => Promise<boolean>
}

export function ResultTable({ response, onExplain, onInvestigate, onAck, onAckBatch }: ResultTableProps) {
  const t = useT(componentsCopy)
  const hits = response.hits?.hits ?? []
  const aggs = response.aggregations
  const showActions = !!(onExplain || onInvestigate || onAck)
  const showSelect = !!onAckBatch
  const [acked, setAcked] = useState<Record<string, 'ack' | 'closed'>>({})
  const [ackingId, setAckingId] = useState<string | null>(null)
  const [armedCloseId, setArmedCloseId] = useState<string | null>(null)
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [bulkBusy, setBulkBusy] = useState(false)

  function onCloseClick(id: string) {
    if (armedCloseId === id) {
      setArmedCloseId(null)
      void doAck(id, true)
    } else {
      setArmedCloseId(id)
      setTimeout(() => setArmedCloseId((c) => (c === id ? null : c)), 4000)
    }
  }

  async function doAck(eventid: string, close: boolean) {
    if (!onAck || ackingId) return
    setAckingId(eventid)
    try {
      const ok = await onAck(eventid, close)
      if (ok) setAcked((a) => ({ ...a, [eventid]: close ? 'closed' : 'ack' }))
    } finally {
      setAckingId(null)
    }
  }

  function toggleSelect(id: string) {
    setSelected((s) => {
      const next = new Set(s)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  async function doBulkAck(close: boolean) {
    if (!onAckBatch || bulkBusy) return
    const ids = [...selected].filter((id) => !acked[id])
    if (ids.length === 0) return
    setBulkBusy(true)
    try {
      const ok = await onAckBatch(ids, close)
      if (ok) {
        setAcked((a) => {
          const next = { ...a }
          for (const id of ids) next[id] = close ? 'closed' : 'ack'
          return next
        })
        setSelected(new Set())
      }
    } finally {
      setBulkBusy(false)
    }
  }

  // Every field seen across all hits (not capped — feeds the column picker).
  const allColumns = useMemo(() => {
    if (hits.length === 0) return []
    const seen = new Set<string>()
    const all: string[] = []
    for (const h of hits) walkKeys(h._source ?? {}, '', seen, all)
    const preferred = PREFERRED_COLUMNS.filter((c) => seen.has(c))
    const rest = all.filter((c) => !preferred.includes(c))
    return [...preferred, ...rest]
  }, [hits])

  // Default visible set = preferred + first others, capped at 12.
  const defaultVisible = useMemo(() => allColumns.slice(0, 12), [allColumns])
  const [visible, setVisible] = useState<string[]>(defaultVisible)
  const [sort, setSort] = useState<{ col: string; dir: SortDir } | null>(null)
  const [page, setPage] = useState(0)

  // When a fresh response arrives, reset visible columns / sort / page.
  useEffect(() => {
    setVisible(defaultVisible)
    setSort(null)
    setPage(0)
    setAcked({})
    setSelected(new Set())
  }, [defaultVisible])

  const sortedHits = useMemo(() => {
    if (!sort) return hits
    const dir = sort.dir === 'asc' ? 1 : -1
    return [...hits].sort(
      (h1, h2) =>
        dir *
        compareCells(
          getNested(h1._source ?? {}, sort.col),
          getNested(h2._source ?? {}, sort.col),
        ),
    )
  }, [hits, sort])

  const pageCount = Math.max(1, Math.ceil(sortedHits.length / PAGE_SIZE))
  const safePage = Math.min(page, pageCount - 1)
  const pageHits = sortedHits.slice(safePage * PAGE_SIZE, safePage * PAGE_SIZE + PAGE_SIZE)

  if (hits.length === 0 && aggs) return <AggregationView aggs={aggs} />
  if (hits.length === 0) {
    return (
      <div className="px-5 py-12 text-center text-14 text-[var(--t-fg-faint)]">
        {t('noRows')}
      </div>
    )
  }

  function toggleSort(col: string) {
    setSort((cur) => {
      if (!cur || cur.col !== col) return { col, dir: 'asc' }
      if (cur.dir === 'asc') return { col, dir: 'desc' }
      return null // third click clears
    })
  }

  // Selectable (open, not-yet-acked) eventids on the current page → drives the
  // header select-all checkbox.
  const pageSelectableIds = showSelect
    ? pageHits
        .map((h) => actionableEventId((h._source ?? {}) as Record<string, unknown>))
        .filter((x): x is string => !!x && !acked[x])
    : []
  const allPageSelected =
    pageSelectableIds.length > 0 && pageSelectableIds.every((id) => selected.has(id))

  function toggleSelectPage() {
    setSelected((s) => {
      const next = new Set(s)
      if (allPageSelected) pageSelectableIds.forEach((id) => next.delete(id))
      else pageSelectableIds.forEach((id) => next.add(id))
      return next
    })
  }

  return (
    <div>
      {response.truncated && (
        <div className="flex items-start gap-2 bg-[var(--t-warn-bg)] px-4 py-2 text-12 leading-[1.5] text-warning">
          <ShieldAlert className="mt-0.5 size-3.5 shrink-0" />
          <span>
            {t('truncated', { n: (response._max_rows ?? hits.length).toLocaleString(uiLocale()) })}
          </span>
        </div>
      )}
      {response._time_range_ignored && (
        <div className="flex items-start gap-2 bg-[var(--t-warn-bg)] px-4 py-2 text-12 leading-[1.5] text-warning">
          <ShieldAlert className="mt-0.5 size-3.5 shrink-0" />
          <span>{t('timeRangeIgnored')}</span>
        </div>
      )}
      {response._dropped_item_keys && response._dropped_item_keys.length > 0 && (
        <div className="flex items-start gap-2 bg-[var(--t-warn-bg)] px-4 py-2 text-12 leading-[1.5] text-warning">
          <ShieldAlert className="mt-0.5 size-3.5 shrink-0" />
          <span>
            {t('droppedKeys')}
            <code className="font-mono">{response._dropped_item_keys.join(t('listSep'))}</code>
            {t('droppedKeysAfter')}
          </span>
        </div>
      )}
      {showSelect && selected.size > 0 && (
        <div className="flex items-center justify-between gap-3 bg-secondary px-4 py-2 [box-shadow:0_-1px_0_var(--color-line)_inset]">
          <span className="text-12 font-medium text-foreground">
            {t('selectedProblems', { n: selected.size })}
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => doBulkAck(false)}
              disabled={bulkBusy}
              className={cn(
                'inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-12 font-medium',
                'bg-card text-foreground [box-shadow:var(--shadow-ring-light)]',
                'transition-colors hover:bg-[var(--t-ok-bg)] hover:text-success-foreground disabled:opacity-50',
              )}
            >
              {bulkBusy ? <Loader2 className="size-3.5 animate-spin" /> : <Check className="size-3.5" />}
              {t('ackSelected')}
            </button>
            <button
              type="button"
              onClick={() => doBulkAck(true)}
              disabled={bulkBusy}
              className={cn(
                'inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-12 font-medium',
                'bg-card text-foreground [box-shadow:var(--shadow-ring-light)]',
                'transition-colors hover:bg-[var(--t-err-bg)] hover:text-destructive-foreground disabled:opacity-50',
              )}
            >
              <X className="size-3.5" />
              {t('ackCloseSelected')}
            </button>
            <button
              type="button"
              onClick={() => setSelected(new Set())}
              className="rounded-md px-2 py-1 text-12 text-muted-foreground transition-colors hover:text-foreground"
            >
              {t('cancel')}
            </button>
          </div>
        </div>
      )}
      {/* Toolbar */}
      <div className="flex items-center justify-between gap-3 px-4 py-2.5 [box-shadow:0_-1px_0_var(--color-line)_inset]">
        <ColumnPicker all={allColumns} visible={visible} onChange={setVisible} />
        {sortedHits.length > PAGE_SIZE && (
          <Pager
            page={safePage}
            pageCount={pageCount}
            total={sortedHits.length}
            pageSize={PAGE_SIZE}
            onPrev={() => setPage((p) => Math.max(0, p - 1))}
            onNext={() => setPage((p) => Math.min(pageCount - 1, p + 1))}
          />
        )}
      </div>

      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-13">
          <thead>
            <tr className="[box-shadow:0_-1px_0_var(--color-line)_inset]">
              {showSelect && (
                <th className="w-9 px-4 py-2 text-left">
                  <input
                    type="checkbox"
                    aria-label={t('selectAllOnPage')}
                    className="size-3.5 cursor-pointer align-middle accent-info"
                    checked={allPageSelected}
                    disabled={pageSelectableIds.length === 0}
                    onChange={toggleSelectPage}
                  />
                </th>
              )}
              {visible.map((c) => {
                const active = sort?.col === c
                return (
                  <th
                    key={c}
                    onClick={() => toggleSort(c)}
                    className={cn(
                      'cursor-pointer select-none px-4 py-2 text-left',
                      'font-mono text-11 font-medium uppercase tracking-wide',
                      'transition-colors hover:text-foreground',
                      active ? 'text-foreground' : 'text-[#666]',
                    )}
                    title={t('clickToSort')}
                  >
                    <span className="inline-flex items-center gap-1">
                      {c}
                      {active && (
                        <span className="text-info">
                          {sort.dir === 'asc' ? '↑' : '↓'}
                        </span>
                      )}
                    </span>
                  </th>
                )
              })}
              {showActions && (
                <th className="px-4 py-2 text-right font-mono text-11 font-medium uppercase tracking-wide text-[#666]">
                  {t('colActions')}
                </th>
              )}
            </tr>
          </thead>
          <tbody>
            {pageHits.map((h, i) => (
              <tr
                key={h._id ?? `${safePage}-${i}`}
                className={cn(
                  'group',
                  '[box-shadow:0_-1px_0_var(--color-line)_inset]',
                  'transition-colors hover:bg-accent',
                )}
              >
                {showSelect && (() => {
                  const id = actionableEventId((h._source ?? {}) as Record<string, unknown>)
                  return (
                    <td className="w-9 px-4 py-2 align-top">
                      {id && !acked[id] && (
                        <input
                          type="checkbox"
                          aria-label={t('selectRow')}
                          className="size-3.5 cursor-pointer align-middle accent-info"
                          checked={selected.has(id)}
                          onChange={() => toggleSelect(id)}
                        />
                      )}
                    </td>
                  )
                })()}
                {visible.map((c) => (
                  <td
                    key={c}
                    className="px-4 py-2 align-top text-13 leading-[1.5] text-foreground"
                  >
                    <CellValue column={c} value={getNested(h._source ?? {}, c)} />
                  </td>
                ))}
                {showActions && (
                  <td className="px-4 py-2 text-right whitespace-nowrap">
                    <div className="inline-flex items-center gap-1">
                      {onAck && (() => {
                        const src = (h._source ?? {}) as Record<string, unknown>
                        const eventid = src.eventid
                        if (eventid == null || eventid === '') return null
                        // Recovery events (value=0) aren't actionable problems.
                        if (src.value !== undefined && String(src.value) === '0') return null
                        const id = String(eventid)
                        const state = acked[id]
                        // Already acknowledged server-side → show the resolved badge.
                        if (!state && String(src.acknowledged ?? '') === '1') {
                          return (
                            <span className="inline-flex items-center gap-1 rounded-md bg-[var(--t-ok-bg)] px-1.5 py-1 text-12 font-medium text-success-foreground">
                              <Check className="size-3.5" />
                              {t('acked')}
                            </span>
                          )
                        }
                        if (state) {
                          return (
                            <span className="inline-flex items-center gap-1 rounded-md bg-[var(--t-ok-bg)] px-1.5 py-1 text-12 font-medium text-success-foreground">
                              <Check className="size-3.5" />
                              {state === 'closed' ? t('closed') : t('acked')}
                            </span>
                          )
                        }
                        const busy = ackingId === id
                        return (
                          <>
                            <button
                              onClick={() => doAck(id, false)}
                              disabled={busy}
                              className={cn(
                                'inline-flex items-center gap-1 rounded-md px-1.5 py-1',
                                'text-12 font-medium text-muted-foreground',
                                '[box-shadow:var(--shadow-ring-light)] transition-colors',
                                'hover:bg-[var(--t-ok-bg)] hover:text-success-foreground disabled:opacity-50',
                              )}
                              title={t('ackTitle')}
                            >
                              {busy ? <Loader2 className="size-3.5 animate-spin" /> : <Check className="size-3.5" />}
                              <span className="hidden group-hover:inline">{t('ack')}</span>
                            </button>
                            <button
                              onClick={() => onCloseClick(id)}
                              disabled={busy}
                              className={cn(
                                'inline-flex items-center gap-1 rounded-md px-1.5 py-1',
                                'text-12 font-medium transition-colors disabled:opacity-50',
                                armedCloseId === id
                                  ? 'bg-[var(--t-err-bg)] text-destructive-foreground'
                                  : 'text-muted-foreground [box-shadow:var(--shadow-ring-light)] hover:bg-[var(--t-err-bg)] hover:text-destructive-foreground',
                              )}
                              title={t('closeTitle')}
                            >
                              <X className="size-3.5" />
                              <span className={cn(armedCloseId === id ? 'inline' : 'hidden group-hover:inline')}>
                                {armedCloseId === id ? t('closeArmed') : t('close')}
                              </span>
                            </button>
                          </>
                        )
                      })()}
                      {onExplain && (
                        <button
                          onClick={() => onExplain(h._source ?? {})}
                          className={cn(
                            'inline-flex items-center gap-1 rounded-md px-1.5 py-1',
                            'text-12 font-medium text-muted-foreground',
                            '[box-shadow:var(--shadow-ring-light)]',
                            'transition-colors',
                            'hover:bg-info/10 hover:text-info',
                          )}
                          title={t('explainTitle')}
                        >
                          <Sparkles className="size-3.5" />
                          <span className="hidden group-hover:inline">{t('explain')}</span>
                        </button>
                      )}
                      {onInvestigate && (
                        <button
                          onClick={() => onInvestigate(h._source ?? {})}
                          className={cn(
                            'inline-flex items-center gap-1 rounded-md px-1.5 py-1',
                            'text-12 font-medium text-muted-foreground',
                            '[box-shadow:var(--shadow-ring-light)]',
                            'transition-colors',
                            'hover:bg-destructive/10 hover:text-destructive',
                          )}
                          title={t('investigateTitle')}
                        >
                          <ShieldAlert className="size-3.5" />
                          <span className="hidden group-hover:inline">{t('investigate')}</span>
                        </button>
                      )}
                    </div>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function ColumnPicker({
  all,
  visible,
  onChange,
}: {
  all: string[]
  visible: string[]
  onChange: (next: string[]) => void
}) {
  const t = useT(componentsCopy)
  const [open, setOpen] = useState(false)
  const [filter, setFilter] = useState('')
  const wrapRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    function onDoc(e: MouseEvent) {
      if (!wrapRef.current?.contains(e.target as Node)) setOpen(false)
    }
    function onEsc(e: KeyboardEvent) {
      if (e.key === 'Escape') setOpen(false)
    }
    window.addEventListener('mousedown', onDoc)
    window.addEventListener('keydown', onEsc)
    return () => {
      window.removeEventListener('mousedown', onDoc)
      window.removeEventListener('keydown', onEsc)
    }
  }, [open])

  const shown = all.filter((c) => c.toLowerCase().includes(filter.trim().toLowerCase()))

  function toggle(col: string) {
    if (visible.includes(col)) {
      // keep at least one column
      if (visible.length > 1) onChange(visible.filter((c) => c !== col))
    } else {
      // preserve canonical (all) order
      onChange(all.filter((c) => c === col || visible.includes(c)))
    }
  }

  return (
    <div ref={wrapRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className={cn(
          'inline-flex items-center gap-1.5 rounded-md bg-card px-2.5 py-1',
          'text-12 font-medium text-foreground',
          '[box-shadow:var(--shadow-ring-light)]',
          'transition-shadow hover:[box-shadow:var(--shadow-ring)]',
        )}
      >
        <Columns3 className="size-3.5 text-muted-foreground" />
        {t('columnsCount', { shown: visible.length, total: all.length })}
        <ChevronDown className="size-3 text-muted-foreground" />
      </button>

      {open && (
        <div
          className={cn(
            'absolute left-0 top-full z-30 mt-1.5 w-[280px]',
            'overflow-hidden rounded-lg bg-card',
            '[box-shadow:var(--shadow-pop)]',
          )}
        >
          <div className="px-3 py-2 [box-shadow:0_1px_0_var(--color-line)_inset]">
            <input
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              placeholder={t('filterFields')}
              className="w-full bg-transparent text-12 text-foreground outline-none placeholder:text-[var(--t-fg-faint)]"
              autoFocus
            />
          </div>
          <div className="max-h-[300px] overflow-y-auto p-1.5">
            {shown.length === 0 ? (
              <div className="px-2.5 py-4 text-center text-12 text-[var(--t-fg-faint)]">
                {t('noMatchingField')}
              </div>
            ) : (
              shown.map((c) => {
                const on = visible.includes(c)
                return (
                  <button
                    key={c}
                    type="button"
                    onClick={() => toggle(c)}
                    className="flex w-full items-center gap-2.5 rounded-md px-2.5 py-1.5 text-left transition-colors hover:bg-accent"
                  >
                    <span
                      className={cn(
                        'inline-flex size-3.5 shrink-0 items-center justify-center rounded',
                        on
                          ? 'bg-foreground text-primary-foreground'
                          : 'bg-card [box-shadow:var(--shadow-ring-light)]',
                      )}
                    >
                      {on && <span className="text-[9px] leading-none">✓</span>}
                    </span>
                    <code className="truncate font-mono text-12 text-foreground">{c}</code>
                  </button>
                )
              })
            )}
          </div>
          <div className="flex items-center justify-between gap-2 px-3 py-2 [box-shadow:0_-1px_0_var(--color-line)_inset]">
            <button
              type="button"
              onClick={() => onChange(all)}
              className="text-11 text-info hover:underline"
            >
              {t('selectAll')}
            </button>
            <button
              type="button"
              onClick={() => onChange(all.slice(0, 12))}
              className="text-11 text-muted-foreground hover:underline"
            >
              {t('restoreDefault')}
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

function Pager({
  page,
  pageCount,
  total,
  pageSize,
  onPrev,
  onNext,
}: {
  page: number
  pageCount: number
  total: number
  pageSize: number
  onPrev: () => void
  onNext: () => void
}) {
  const t = useT(componentsCopy)
  const from = page * pageSize + 1
  const to = Math.min(total, (page + 1) * pageSize)
  return (
    <div className="flex items-center gap-2 font-mono text-11 text-muted-foreground">
      <span className="tabular-nums">
        {from}–{to} / {total}
      </span>
      <button
        type="button"
        onClick={onPrev}
        disabled={page === 0}
        className={cn(
          'inline-flex size-6 items-center justify-center rounded-md',
          '[box-shadow:var(--shadow-ring-light)] transition-colors',
          page === 0
            ? 'cursor-not-allowed opacity-40'
            : 'hover:bg-accent hover:text-foreground',
        )}
        aria-label={t('prevPage')}
      >
        <ChevronLeft className="size-3.5" />
      </button>
      <button
        type="button"
        onClick={onNext}
        disabled={page >= pageCount - 1}
        className={cn(
          'inline-flex size-6 items-center justify-center rounded-md',
          '[box-shadow:var(--shadow-ring-light)] transition-colors',
          page >= pageCount - 1
            ? 'cursor-not-allowed opacity-40'
            : 'hover:bg-accent hover:text-foreground',
        )}
        aria-label={t('nextPage')}
      >
        <ChevronRight className="size-3.5" />
      </button>
    </div>
  )
}

function walkKeys(
  obj: Record<string, unknown>,
  prefix: string,
  seen: Set<string>,
  out: string[],
  depth = 0,
) {
  if (depth > 3) return
  for (const [k, v] of Object.entries(obj)) {
    const path = prefix ? `${prefix}.${k}` : k
    if (v && typeof v === 'object' && !Array.isArray(v)) {
      walkKeys(v as Record<string, unknown>, path, seen, out, depth + 1)
    } else {
      if (!seen.has(path)) {
        seen.add(path)
        out.push(path)
      }
    }
  }
}

function CellValue({ column, value }: { column: string; value: unknown }) {
  const t = useT(componentsCopy)
  // Zabbix severity / priority → colored pill.
  if ((column === 'severity' || column === 'priority') && value != null && value !== '') {
    const key = String(value)
    const sev = ZBX_SEVERITY[key]
    if (sev) {
      return <span className={cn('pill', sev.cls)}>{t(sev.label)}</span>
    }
  }

  // Host group / host list → name chips.
  if (column === 'hosts' && Array.isArray(value)) {
    const names = value
      .map((h) => (h && typeof h === 'object' ? (h as Record<string, unknown>).name : h))
      .filter((n) => n != null && n !== '')
      .map(String)
    if (names.length === 0) return <span className="text-[#bbb]">—</span>
    return <ChipRow items={names} />
  }

  // Zabbix tags → `tag: value` chips.
  if (column === 'tags' && Array.isArray(value)) {
    const tags = value
      .filter((t) => t && typeof t === 'object')
      .map((t) => {
        const o = t as Record<string, unknown>
        const tag = String(o.tag ?? '')
        const val = o.value != null && o.value !== '' ? `: ${o.value}` : ''
        return `${tag}${val}`
      })
      .filter((s) => s.trim())
    if (tags.length === 0) return <span className="text-[#bbb]">—</span>
    return <ChipRow items={tags} />
  }

  // Epoch timestamps → readable local time.
  if (TIME_COLUMNS.has(column) && isEpochLike(value)) {
    return <span className="font-mono text-12 tabular-nums">{formatEpoch(value)}</span>
  }

  const text = formatCell(value)
  if (!text) return <span className="text-[#bbb]">—</span>
  if (text.length > 80) return <ExpandableCell text={text} />
  return <span>{text}</span>
}

function ChipRow({ items }: { items: string[] }) {
  return (
    <div className="flex flex-wrap gap-1">
      {items.map((s, i) => (
        <span
          key={`${s}-${i}`}
          className="inline-flex items-center rounded-full bg-secondary px-2 py-0.5 font-mono text-11 text-[var(--t-fg-muted)]"
        >
          {s}
        </span>
      ))}
    </div>
  )
}

function ExpandableCell({ text }: { text: string }) {
  const t = useT(componentsCopy)
  const [open, setOpen] = useState(false)
  if (!open) {
    return (
      <button
        className="text-left text-foreground hover:underline"
        onClick={() => setOpen(true)}
      >
        {text.slice(0, 80)}…
      </button>
    )
  }
  return (
    <div className="space-y-1">
      <div className="font-mono text-12 leading-[1.5] break-all">{text}</div>
      <button
        className="text-11 text-[#0072f5] hover:underline"
        onClick={() => setOpen(false)}
      >
        {t('collapse')}
      </button>
    </div>
  )
}

function AggregationView({ aggs }: { aggs: Record<string, unknown> }) {
  return (
    <div className="px-5 py-5">
      <div className="label-mono mb-2">AGGREGATIONS</div>
      <pre
        className={cn(
          'overflow-x-auto rounded-lg bg-accent p-4',
          'font-mono text-12 leading-[1.5] text-foreground',
          '[box-shadow:var(--shadow-ring-light)]',
        )}
      >
        {JSON.stringify(aggs, null, 2)}
      </pre>
    </div>
  )
}
