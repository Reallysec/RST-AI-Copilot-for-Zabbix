// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useRef, useState } from 'react'
import { ChevronsUpDown, Database, Loader2, RefreshCw, Search } from 'lucide-react'
import { api } from '@/lib/api'
import { useT, uiLocale } from '@/lib/i18n'
import { componentsCopy } from '@/locales/components'
import { cn } from '@/lib/utils'

/*
 * Combobox-style index picker. Reads from /api/indices, lets users type a
 * filter, refresh from Zabbix, or just type a free index name (wildcards allowed).
 *
 * Designed to drop in wherever a plain index `<Input>` would live. Keeps the
 * shadow-as-border + Geist Mono aesthetic.
 *
 * Props mirror Input: `value` + `onChange`. Free-text is always allowed.
 *
 * Usage:
 *   <IndexCombobox value={index} onChange={setIndex} />
 */

interface IndexEntry {
  name: string
  kind: 'index' | 'alias' | 'data_stream'
  attributes: string[]
  doc_count: number
  store_size: string
  health: string
}

interface Props {
  value: string
  onChange: (v: string) => void
  /** Visible width override (Tailwind class). Defaults to full width of parent. */
  className?: string
  placeholder?: string
  disabled?: boolean
  /** Auto-fetch the index list when component mounts. Default true. */
  autoload?: boolean
  /** Compact pill-style trigger (used inside SearchHero). */
  compact?: boolean
}

export function IndexCombobox({
  value,
  onChange,
  className,
  placeholder: placeholderProp,
  disabled,
  autoload = true,
  compact = false,
}: Props) {
  const t = useT(componentsCopy)
  const placeholder = placeholderProp ?? t('hgPlaceholder')
  const [open, setOpen] = useState(false)
  const [indices, setIndices] = useState<IndexEntry[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [filter, setFilter] = useState('')

  const wrapRef = useRef<HTMLDivElement>(null)
  const filterRef = useRef<HTMLInputElement>(null)

  async function refresh() {
    setLoading(true)
    setError(null)
    try {
      const r = await api.indices()
      setIndices(r.indices)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    if (autoload) refresh()
  }, [autoload])

  // Close on outside click + Esc
  useEffect(() => {
    if (!open) return
    function onDoc(e: MouseEvent) {
      if (!wrapRef.current?.contains(e.target as Node)) setOpen(false)
    }
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') setOpen(false)
    }
    window.addEventListener('mousedown', onDoc)
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('mousedown', onDoc)
      window.removeEventListener('keydown', onKey)
    }
  }, [open])

  useEffect(() => {
    if (open) {
      setTimeout(() => filterRef.current?.focus(), 50)
    }
  }, [open])

  const filtered = indices.filter((i) => {
    if (!filter.trim()) return true
    return i.name.toLowerCase().includes(filter.trim().toLowerCase())
  })

  // Currently-selected index's stats (for the inline doc_count hint).
  const selected = indices.find((i) => i.name === value) || null

  const listboxId = `idx-listbox-${Math.abs((value || placeholder).split('').reduce((a, c) => a * 31 + c.charCodeAt(0), 7)) % 1_000_000}`

  return (
    <div ref={wrapRef} className={cn('relative', compact ? 'w-fit' : 'w-full', className)}>
      {/* Trigger */}
      <button
        type="button"
        role="combobox"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listboxId}
        aria-label={placeholder}
        onClick={() => !disabled && setOpen((v) => !v)}
        disabled={disabled}
        className={cn(
          'inline-flex items-center gap-2 rounded-md bg-card text-left',
          'transition-shadow duration-100',
          'focus-visible:outline-none focus-visible:[box-shadow:var(--shadow-focus)]',
          'disabled:bg-accent disabled:cursor-not-allowed',
          compact
            ? cn(
                'px-2 py-0.5 font-mono text-12 text-foreground',
                'bg-secondary hover:bg-border',
                '[box-shadow:none]',
              )
            : cn(
                'flex h-9 w-full px-3 py-2 font-mono text-13 text-foreground',
                '[box-shadow:var(--shadow-ring-light)] hover:[box-shadow:var(--shadow-ring)]',
              ),
        )}
      >
        {!compact && <Database className="size-3.5 shrink-0 text-muted-foreground" />}
        <span className={cn('flex-1 truncate', !value && 'text-[var(--t-fg-faint)] font-sans')}>
          {value || placeholder}
        </span>
        {compact && selected && (
          <span className="font-mono text-10 text-muted-foreground tabular-nums">
            {selected.doc_count.toLocaleString(uiLocale())}
          </span>
        )}
        <ChevronsUpDown className={cn('shrink-0 text-muted-foreground', compact ? 'size-3' : 'size-3.5')} />
      </button>

      {open && (
        <div
          id={listboxId}
          role="listbox"
          aria-label={placeholder}
          className={cn(
            'absolute left-0 top-full z-30 mt-1.5',
            'overflow-hidden rounded-lg bg-card',
            '[box-shadow:var(--shadow-pop)]',
            compact ? 'w-[420px]' : 'right-0',
          )}
        >
          {/* Filter row + actions */}
          <div className="flex items-center gap-2 px-3 py-2 [box-shadow:0_1px_0_var(--color-line)_inset]">
            <Search className="size-3.5 shrink-0 text-[var(--t-fg-faint)]" />
            <input
              ref={filterRef}
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              placeholder={t('filterPlaceholder')}
              className="flex-1 bg-transparent text-13 text-foreground placeholder:text-[var(--t-fg-faint)] outline-none"
            />
            <button
              type="button"
              onClick={refresh}
              disabled={loading}
              className={cn(
                'inline-flex size-6 items-center justify-center rounded-md',
                'text-muted-foreground transition-colors',
                'hover:bg-[var(--t-s3)] hover:text-foreground',
                'disabled:opacity-50',
              )}
              title={t('hgRefresh')}
            >
              {loading ? <Loader2 className="size-3.5 animate-spin" /> : <RefreshCw className="size-3.5" />}
            </button>
          </div>

          {/* List */}
          <div className="max-h-[280px] overflow-y-auto">
            {error && (
              <div className="px-3 py-3 text-12 text-destructive">
                {error}
              </div>
            )}

            {!error && loading && indices.length === 0 && (
              <div className="flex items-center justify-center gap-2 py-6 text-12 text-muted-foreground">
                <Loader2 className="size-3.5 animate-spin" />
                {t('hgLoading')}
              </div>
            )}

            {!error && !loading && filtered.length === 0 && indices.length === 0 && (
              <div className="px-3 py-6 text-center text-12 text-muted-foreground">
                {t('hgNone')}
              </div>
            )}

            {!error && filtered.length === 0 && indices.length > 0 && (
              <div className="px-3 py-6 text-center text-12 text-muted-foreground">
                {t('hgNoMatch', { q: filter })}
              </div>
            )}

            {/* Free-text option when filter doesn't match an existing entry */}
            {filter.trim() && !filtered.some((i) => i.name === filter.trim()) && (
              <button
                type="button"
                role="option"
                aria-selected={false}
                onClick={() => {
                  onChange(filter.trim())
                  setOpen(false)
                }}
                className={cn(
                  'flex w-full items-center gap-2 px-3 py-2 text-left',
                  'text-13 text-foreground',
                  'hover:bg-accent',
                )}
              >
                <span className="label-mono">USE</span>
                <code className="flex-1 truncate font-mono">{filter.trim()}</code>
                <span className="text-11 text-muted-foreground">{t('asWildcard')}</span>
              </button>
            )}

            {filtered.map((i) => {
              const active = i.name === value
              const empty = i.doc_count === 0
              return (
                <button
                  key={i.name}
                  type="button"
                  role="option"
                  aria-selected={active}
                  onClick={() => {
                    onChange(i.name)
                    setOpen(false)
                  }}
                  className={cn(
                    'flex w-full items-center gap-3 px-3 py-2 text-left',
                    'transition-colors',
                    active ? 'bg-[var(--t-s3)]' : 'hover:bg-accent',
                  )}
                  title={empty ? t('hgEmptyTitle') : undefined}
                >
                  <KindBadge kind={i.kind} />
                  <div className="flex-1 min-w-0">
                    <code
                      className={cn(
                        'block truncate font-mono text-13',
                        empty ? 'text-[var(--t-fg-faint)]' : 'text-foreground',
                      )}
                    >
                      {i.name}
                    </code>
                  </div>
                  {empty ? (
                    <span className="font-mono text-11 text-[var(--t-fg-faint)]">{t('hgEmptyShort')}</span>
                  ) : (
                    <span className="font-mono text-11 tabular-nums text-muted-foreground">
                      {t('hgHosts', { n: i.doc_count.toLocaleString(uiLocale()) })}
                    </span>
                  )}
                </button>
              )
            })}
          </div>

          <div className="flex items-center justify-between gap-2 px-3 py-2 [box-shadow:0_-1px_0_var(--color-line)_inset]">
            <span className="font-mono text-11 text-muted-foreground">
              {t('nTargets', { n: indices.length })}
            </span>
          </div>
        </div>
      )}
    </div>
  )
}

function KindBadge({ kind }: { kind: IndexEntry['kind'] }) {
  const t = useT(componentsCopy)
  const tone =
    kind === 'data_stream'
      ? 'bg-[var(--t-info-bg)] text-info-foreground'
      : kind === 'alias'
        ? 'bg-[var(--t-warn-bg)] text-warning'
        : 'bg-secondary text-[var(--t-fg-muted)]'
  const label =
    kind === 'data_stream' ? 'DS' : kind === 'alias' ? 'ALIAS' : t('hgKind')
  return (
    <span
      className={cn(
        'inline-flex shrink-0 items-center justify-center rounded-md',
        'px-1.5 py-0.5 font-mono text-[9px] font-semibold tracking-wider',
        tone,
      )}
      style={{ minWidth: 32 }}
    >
      {label}
    </span>
  )
}
