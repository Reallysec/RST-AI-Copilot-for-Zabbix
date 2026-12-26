// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useState, type ReactNode } from 'react'
import { AlertCircle, Loader2, Sparkles, ArrowRight } from 'lucide-react'
import { api, type ApiError } from '@/lib/api'
import { Dialog, DialogContent, DialogHeader, DialogBody, DialogFooter } from '@/components/legacy/Dialog'
import { Button } from '@/components/legacy/Button'
import { LabelMono, Pill } from '@/components/legacy/Pill'
import { translate, useT } from '@/lib/i18n'
import { cn, clipText } from '@/lib/utils'
import { aiDialogsCopy } from '@/locales/aiDialogs'

/*
 * ExplainLogDialog — DEVELOP workflow color (blue). Explains one result row
 * (a problem / event / item) with AI.
 * Calls /api/explain-log when opened, then renders the structured response
 * (backend/explain.py `_normalize`; `log_type` is a legacy key name for the
 * one-line classification). The endpoint returns a generic record; we cast &
 * narrow with helpers below.
 */

type Severity = 'info' | 'low' | 'medium' | 'high' | 'critical'
type Confidence = 'low' | 'medium' | 'high'

interface KeyField {
  name?: string
  value?: unknown
  why?: string
}

interface ExplainLogResponse {
  summary?: string
  log_type?: string
  key_fields?: KeyField[]
  indicators?: string[]
  investigation?: string[]
  severity?: Severity
  confidence?: Confidence
}

export interface ExplainLogDialogProps {
  open: boolean
  onOpenChange: (v: boolean) => void
  doc: Record<string, unknown> | null
  index?: string
  onUpgradeToInvestigate?: () => void
}

export function ExplainLogDialog({
  open,
  onOpenChange,
  doc,
  index,
  onUpgradeToInvestigate,
}: ExplainLogDialogProps) {
  const t = useT(aiDialogsCopy)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [data, setData] = useState<ExplainLogResponse | null>(null)
  const [reqKey, setReqKey] = useState(0)

  // Re-fetch each time the dialog is opened with a doc.
  useEffect(() => {
    if (!open || !doc) return
    let cancelled = false
    setLoading(true)
    setError(null)
    setData(null)
    api
      .explainLog({ doc, index })
      .then((r) => {
        if (cancelled) return
        setData(r as ExplainLogResponse)
      })
      .catch((e) => {
        if (cancelled) return
        const err = e as ApiError
        setError(err.message || translate(aiDialogsCopy, 'expFailed'))
      })
      .finally(() => {
        if (cancelled) return
        setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [open, doc, index, reqKey])

  const sev = data?.severity
  const conf = data?.confidence

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent width={720} title={t('expTitle')}>
        <DialogHeader
          eyebrow={t('expTitle')}
          title={data?.log_type ?? t('expFallbackTitle')}
          meta={
            <>
              {sev && <Pill tone={sevTone(sev)}>{sev.toUpperCase()}</Pill>}
              {conf && (
                <Pill tone={confTone(conf)}>
                  <span className="label-mono mr-1 opacity-70">CONFIDENCE</span>
                  {conf}
                </Pill>
              )}
            </>
          }
        />

        <DialogBody>
          {loading && <LoadingBlock />}
          {error && (
            <ErrorBlock
              message={error}
              onRetry={() => {
                setError(null)
                setReqKey((n) => n + 1)
              }}
            />
          )}
          {!loading && !error && data && <Content data={data} />}
        </DialogBody>

        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            {t('close')}
          </Button>
          {onUpgradeToInvestigate && (
            <Button
              variant="pill"
              onClick={() => {
                onUpgradeToInvestigate()
              }}
            >
              {t('openInInvestigation')}
              <ArrowRight className="size-3.5" />
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function Content({ data }: { data: ExplainLogResponse }) {
  const t = useT(aiDialogsCopy)
  return (
    <div className="space-y-5">
      {data.summary && (
        <p
          className="font-medium text-15 text-foreground"
          style={{ lineHeight: 1.55 }}
        >
          {data.summary}
        </p>
      )}

      {Array.isArray(data.key_fields) && data.key_fields.length > 0 && (
        <Section title={t('secKeyFields')}>
          <div className="space-y-2">
            {data.key_fields.map((f, i) => (
              <div
                key={`${f.name ?? 'field'}-${i}`}
                className={cn(
                  'rounded-lg bg-card px-3 py-2.5',
                  '[box-shadow:var(--shadow-ring-light)]',
                )}
              >
                <div className="flex items-baseline justify-between gap-3">
                  <code className="font-mono text-12 text-foreground">
                    {f.name ?? '—'}
                  </code>
                  <code className="truncate font-mono text-12 text-[var(--t-fg-muted)]">
                    {clipText(formatValue(f.value), 200)}
                  </code>
                </div>
                {f.why && (
                  <p className="mt-1 text-13 leading-[1.5] text-muted-foreground">{f.why}</p>
                )}
              </div>
            ))}
          </div>
        </Section>
      )}

      {Array.isArray(data.indicators) && data.indicators.length > 0 && (
        <Section title={t('secIndicators')}>
          <ul className="space-y-1.5">
            {data.indicators.map((s, i) => (
              <li key={i} className="flex items-start gap-2 text-14 leading-[1.55] text-foreground">
                <span className="mt-[7px] block size-1.5 shrink-0 rounded-full bg-destructive" />
                <span>{s}</span>
              </li>
            ))}
          </ul>
        </Section>
      )}

      {Array.isArray(data.investigation) && data.investigation.length > 0 && (
        <Section title={t('secNextChecks')}>
          <ol className="space-y-1.5">
            {data.investigation.map((s, i) => (
              <li
                key={i}
                className="flex items-start gap-3 text-14 leading-[1.55] text-foreground"
              >
                <span className="mt-[1px] inline-flex size-5 shrink-0 items-center justify-center rounded-full bg-secondary font-mono text-11 text-[var(--t-fg-muted)]">
                  {i + 1}
                </span>
                <span>{s}</span>
              </li>
            ))}
          </ol>
        </Section>
      )}
    </div>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-2">
      <LabelMono>{title}</LabelMono>
      {children}
    </section>
  )
}

function LoadingBlock() {
  const t = useT(aiDialogsCopy)
  return (
    <div className="flex items-center gap-3 px-1 py-6 text-14 text-[var(--t-fg-muted)]">
      <Loader2 className="size-4 animate-spin text-info" />
      <Sparkles className="size-3.5 text-info" />
      <span>{t('expLoading')}</span>
    </div>
  )
}

function ErrorBlock({ message, onRetry }: { message: string; onRetry: () => void }) {
  const t = useT(aiDialogsCopy)
  return (
    <div
      className={cn(
        'flex items-start gap-3 rounded-xl bg-[var(--t-err-bg)] px-4 py-3',
        '[box-shadow:0_0_0_1px_rgba(255,91,79,0.3)]',
      )}
    >
      <AlertCircle className="mt-0.5 size-4 shrink-0 text-destructive" />
      <div className="flex-1 text-13 leading-[1.5] text-destructive-foreground">
        <div>{message}</div>
        <button
          onClick={onRetry}
          className="mt-2 inline-flex items-center gap-1 rounded-md bg-card px-2 py-1 text-12 font-medium text-foreground [box-shadow:var(--shadow-ring-light)] hover:[box-shadow:var(--shadow-ring)]"
        >
          {t('retry')}
        </button>
      </div>
    </div>
  )
}

function formatValue(v: unknown): string {
  if (v == null) return ''
  if (typeof v === 'string') return v
  if (typeof v === 'number' || typeof v === 'boolean') return String(v)
  try {
    return JSON.stringify(v)
  } catch {
    return String(v)
  }
}

function sevTone(s: Severity) {
  return (`sev-${s}` as const)
}

function confTone(c: Confidence) {
  if (c === 'high') return 'sev-info' as const
  if (c === 'medium') return 'gray' as const
  return 'sev-medium' as const
}
