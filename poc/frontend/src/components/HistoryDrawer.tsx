// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useState } from 'react'
import { useNavigate } from '@tanstack/react-router'
import { RotateCcw, Trash2, X } from 'lucide-react'
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogHeader,
} from '@/components/legacy/Dialog'
import { Button } from '@/components/legacy/Button'
import {
  clearHistory,
  deleteHistory,
  loadHistory,
  setPending,
  type HistoryEntry,
} from '@/lib/history'
import { useT } from '@/lib/i18n'
import { timeAgo } from '@/lib/timeAgo'
import { cn } from '@/lib/utils'
import { componentsCopy } from '@/locales/components'

/** Fired by the sidebar's history button (components/shell/history-button). */
export const OPEN_HISTORY_EVENT = 'rst-open-history'

/*
 * History drawer — opened from the sidebar history button via OPEN_HISTORY_EVENT. Stores up to 30 entries
 * (HISTORY_MAX). Replay sets pending question/index in localStorage and
 * navigates to the QueryPage which picks them up on mount.
 */

export function HistoryDrawer() {
  const t = useT(componentsCopy)
  const [open, setOpen] = useState(false)
  const [entries, setEntries] = useState<HistoryEntry[]>([])
  const navigate = useNavigate()

  useEffect(() => {
    const refresh = () => setEntries(loadHistory())
    refresh()
    window.addEventListener('rst-history-changed', refresh)
    window.addEventListener('storage', refresh)
    const openIt = () => setOpen(true)
    window.addEventListener(OPEN_HISTORY_EVENT, openIt)
    return () => {
      window.removeEventListener(OPEN_HISTORY_EVENT, openIt)
      window.removeEventListener('rst-history-changed', refresh)
      window.removeEventListener('storage', refresh)
    }
  }, [])

  function onReplay(e: HistoryEntry) {
    // Pass the cached DSL through so QueryPage can skip the LLM call.
    setPending({
      question: e.question,
      index: e.index,
      dsl: e.dsl ?? null,
      confidence: e.confidence ?? null,
      prompt_version: e.prompt_version ?? null,
    })
    setOpen(false)
    void navigate({ to: '/' })
  }

  return (
    <>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent width={520} maxHeight="92vh" hideClose>
          <DialogHeader
            title={t('queryHistory')}
            eyebrow={t('recentLocal', { n: entries.length })}
            meta={
              <>
                {entries.length > 0 && (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => {
                      if (window.confirm(t('confirmClearHistory'))) clearHistory()
                    }}
                  >
                    <Trash2 className="size-3.5" />
                    {t('clearHistory')}
                  </Button>
                )}
                <DialogClose
                    className={cn(
                      'inline-flex size-7 items-center justify-center rounded-md',
                      'text-[var(--t-fg-muted)] transition-colors hover:bg-[var(--t-s3)] hover:text-foreground',
                    )}
                    aria-label={t('close')}
                  >
                    <X className="size-4" />
                </DialogClose>
              </>
            }
          />
          <div className="max-h-[calc(92vh-90px)] overflow-auto">
            {entries.length === 0 ? (
              <div className="flex flex-col items-center gap-3 py-16 text-center">
                <span className="label-mono">{t('historyEmptyLabel')}</span>
                <p className="max-w-[280px] text-14 leading-[1.55] text-muted-foreground">
                  {t('historyEmpty')}
                </p>
              </div>
            ) : (
              <ul className="divide-y divide-[var(--color-line)]">
                {entries.map((e) => (
                  <Row key={e.id} entry={e} onReplay={() => onReplay(e)} />
                ))}
              </ul>
            )}
          </div>
        </DialogContent>
      </Dialog>
    </>
  )
}

function Row({
  entry,
  onReplay,
}: {
  entry: HistoryEntry
  onReplay: () => void
}) {
  const t = useT(componentsCopy)
  return (
    <li className="group flex items-start gap-3 px-5 py-3 transition-colors hover:bg-accent">
      <div className="flex-1 min-w-0 space-y-1">
        <div className="flex items-baseline gap-2">
          <code className="font-mono text-11 text-muted-foreground truncate">
            {entry.index}
          </code>
          <span className="label-mono shrink-0">{timeAgo(entry.ts)}</span>
          {entry.confidence && (
            <span className="label-mono shrink-0 text-[var(--t-fg-faint)]">{entry.confidence}</span>
          )}
        </div>
        <p className="line-clamp-2 text-13 leading-[1.5] text-foreground">
          {entry.question}
        </p>
      </div>
      <div className="flex shrink-0 items-center gap-1 opacity-0 transition-opacity group-hover:opacity-100">
        <button
          onClick={onReplay}
          className={cn(
            'inline-flex items-center gap-1 rounded-md px-2 py-1',
            'bg-card text-12 font-medium text-foreground',
            '[box-shadow:var(--shadow-ring-light)]',
            'transition-shadow hover:[box-shadow:var(--shadow-ring)]',
          )}
          title={t('replayTitle')}
        >
          <RotateCcw className="size-3" />
          {t('replay')}
        </button>
        <button
          onClick={() => deleteHistory(entry.id)}
          className={cn(
            'inline-flex size-6 items-center justify-center rounded-md',
            'text-muted-foreground hover:bg-[var(--t-err-bg)] hover:text-destructive',
          )}
          title={t('deleteEntry')}
        >
          <Trash2 className="size-3.5" />
        </button>
      </div>
    </li>
  )
}
