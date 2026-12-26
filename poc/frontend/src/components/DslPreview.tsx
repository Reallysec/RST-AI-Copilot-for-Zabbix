// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useState } from 'react'
import { AlertCircle, Check, Copy, Pencil, X } from 'lucide-react'
import { useT } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { componentsCopy } from '@/locales/components'

interface Props {
  /** Parsed DSL (rendered as pretty JSON). Required when not streaming. */
  value?: Record<string, unknown> | null
  /** Called when the user saves a hand-edit. If omitted, the edit button is hidden. */
  onChange?: (next: Record<string, unknown>) => void
  /** Notified the first time the value differs from the original LLM output. */
  onEdited?: () => void
  /**
   * If set, the component renders raw streaming text in mono with a blinking
   * caret, ignoring `value`. Switch this off (and set `value`) once the
   * stream's `done` event lands — the structured JSON view takes over.
   */
  streamingText?: string | null
}

export function DslPreview({ value, onChange, onEdited, streamingText }: Props) {
  const t = useT(componentsCopy)
  const [copied, setCopied] = useState(false)
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState('')
  const [error, setError] = useState<string | null>(null)

  const isStreaming = streamingText !== null && streamingText !== undefined
  const json = !isStreaming && value ? JSON.stringify(value, null, 2) : ''

  async function onCopy() {
    try {
      await navigator.clipboard.writeText(json)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      // ignore
    }
  }

  function startEdit() {
    setDraft(json)
    setError(null)
    setEditing(true)
  }

  function cancelEdit() {
    setEditing(false)
    setError(null)
  }

  function saveEdit() {
    let parsed: unknown
    try {
      parsed = JSON.parse(draft)
    } catch (e) {
      setError(e instanceof Error ? t('errJsonParseDetail', { msg: e.message }) : t('errJsonParse'))
      return
    }
    if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
      setError(t('errNotObject'))
      return
    }
    onChange?.(parsed as Record<string, unknown>)
    onEdited?.()
    setEditing(false)
    setError(null)
  }

  if (isStreaming) {
    return (
      <div
        className={cn(
          'relative overflow-hidden rounded-lg bg-accent',
          '[box-shadow:var(--shadow-ring-light)]',
        )}
      >
        <div className="absolute right-2 top-2 z-10 flex items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-card px-2 py-0.5 text-11 font-medium text-info [box-shadow:var(--shadow-ring-light)]">
            <span className="block size-1.5 rounded-full bg-info animate-pulse" />
            {t('dslStreamingLabel')}
          </span>
        </div>
        <pre
          className={cn(
            'm-0 overflow-x-auto px-4 py-3 pr-32 min-h-[120px]',
            'font-mono text-13 leading-[1.55] text-foreground whitespace-pre-wrap break-words',
          )}
        >
          <code>{streamingText}</code>
          <span className="inline-block w-[7px] h-[14px] -mb-[2px] ml-[1px] bg-info animate-pulse align-middle" />
        </pre>
      </div>
    )
  }

  if (!value) return null

  return (
    <div
      className={cn(
        'relative overflow-hidden rounded-lg bg-accent',
        '[box-shadow:var(--shadow-ring-light)]',
      )}
    >
      {/* Toolbar */}
      <div className="absolute right-2 top-2 z-10 flex items-center gap-1">
        {!editing && onChange && (
          <button
            onClick={startEdit}
            className={cn(
              'inline-flex items-center gap-1 rounded-md',
              'bg-card px-2 py-1 text-12 font-medium text-[var(--t-fg-muted)]',
              '[box-shadow:var(--shadow-ring-light)]',
              'hover:text-foreground hover:[box-shadow:var(--shadow-ring)]',
              'transition-shadow duration-100',
            )}
            title={t('editCallTitle')}
          >
            <Pencil className="size-3.5" />
            {t('edit')}
          </button>
        )}
        {!editing && (
          <button
            onClick={onCopy}
            className={cn(
              'inline-flex items-center gap-1 rounded-md',
              'bg-card px-2 py-1 text-12 font-medium text-[var(--t-fg-muted)]',
              '[box-shadow:var(--shadow-ring-light)]',
              'hover:text-foreground hover:[box-shadow:var(--shadow-ring)]',
              'transition-shadow duration-100',
            )}
          >
            {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
            {copied ? t('copied') : t('copy')}
          </button>
        )}
        {editing && (
          <>
            <button
              onClick={cancelEdit}
              className={cn(
                'inline-flex items-center gap-1 rounded-md',
                'bg-card px-2 py-1 text-12 font-medium text-[var(--t-fg-muted)]',
                '[box-shadow:var(--shadow-ring-light)]',
                'hover:text-foreground',
              )}
            >
              <X className="size-3.5" />
              {t('cancel')}
            </button>
            <button
              onClick={saveEdit}
              className={cn(
                'inline-flex items-center gap-1 rounded-md',
                'bg-foreground px-2 py-1 text-12 font-medium text-primary-foreground',
                'hover:opacity-90 active:scale-[0.97] transition-transform',
              )}
            >
              <Check className="size-3.5" />
              {t('save')}
            </button>
          </>
        )}
      </div>

      {!editing ? (
        <pre
          className={cn(
            'm-0 overflow-x-auto px-4 py-3 pr-32',
            'font-mono text-13 leading-[1.55] text-foreground',
          )}
        >
          <code>{json}</code>
        </pre>
      ) : (
        <div className="space-y-2 px-4 py-3 pr-32">
          <textarea
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            spellCheck={false}
            className={cn(
              'min-h-[260px] w-full resize-y rounded-md bg-card px-3 py-2',
              'font-mono text-13 leading-[1.55] text-foreground',
              '[box-shadow:var(--shadow-ring-light)]',
              'focus-visible:outline-none focus-visible:[box-shadow:var(--shadow-focus)]',
            )}
          />
          {error && (
            <div
              className={cn(
                'flex items-start gap-2 rounded-md bg-[var(--t-err-bg)] px-2.5 py-1.5',
                '[box-shadow:0_0_0_1px_rgba(255,91,79,0.3)]',
              )}
            >
              <AlertCircle className="mt-0.5 size-3.5 shrink-0 text-destructive" />
              <span className="text-12 text-destructive-foreground">{error}</span>
            </div>
          )}
          <p className="text-11 text-muted-foreground">
            {t('saveHint')}
          </p>
        </div>
      )}
    </div>
  )
}
