// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useState, type ReactNode } from 'react'
import { AlertCircle, Loader2, Lock, ShieldAlert, Download } from 'lucide-react'
import { api, type ApiError, type InvestigateResponse } from '@/lib/api'
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogBody,
  DialogFooter,
} from '@/components/legacy/Dialog'
import { Button } from '@/components/legacy/Button'
import { LabelMono, Pill } from '@/components/legacy/Pill'
import { EnterpriseNotice } from '@/components/license/enterprise-notice'
import { openUpgrade, useEntitlements } from '@/lib/entitlements'
import { classifyError } from '@/lib/errorHelp'
import { translate, useT } from '@/lib/i18n'
import { cn, formatBytes } from '@/lib/utils'
import { aiDialogsCopy } from '@/locales/aiDialogs'

/*
 * InvestigationDialog — DEVELOP workflow color (blue), wider 840px frame.
 * Owns the investigate fetch and the optional problem-report export.
 *
 * Shows what backend/investigate.py returns for a network problem.
 * `attack_chain` is a legacy field name: the prompt fills it with the
 * cause → impact → recovery chain, so it renders as the impact chain.
 */

type Severity = 'info' | 'low' | 'medium' | 'high' | 'critical'
type Confidence = 'low' | 'medium' | 'high'
type ReportPhase = 'idle' | 'pending' | 'done' | 'error'

export interface InvestigationDialogProps {
  open: boolean
  onOpenChange: (v: boolean) => void
  alert: Record<string, unknown> | null
  index: string
  windowMinutes?: number
}

export function InvestigationDialog({
  open,
  onOpenChange,
  alert: alertDoc,
  index,
  windowMinutes,
}: InvestigationDialogProps) {
  const t = useT(aiDialogsCopy)
  const { can } = useEntitlements()
  const canReport = can('incident_report')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [data, setData] = useState<InvestigateResponse | null>(null)
  const [reqKey, setReqKey] = useState(0)
  const [reportPhase, setReportPhase] = useState<ReportPhase>('idle')
  const [reportSize, setReportSize] = useState<number>(0)
  const [reportError, setReportError] = useState<string | null>(null)

  useEffect(() => {
    if (!open || !alertDoc) return
    // eslint-disable-next-line react-hooks/set-state-in-effect -- reset when the dialog opens / target changes
    setLoading(true); setError(null); setData(null)
    setReportPhase('idle'); setReportSize(0); setReportError(null)
    // 不送空主机组：后端 _check_index('') 在白名单下会 403。
    if (!index.trim()) {
      setLoading(false)
      setError(translate(aiDialogsCopy, 'invNoGroup'))
      return
    }
    // Non-streaming: the agentic tool-use loop can't stream tokens meaningfully,
    // so we take the full structured result (agentic or single-step) in one call.
    let cancelled = false
    api
      .investigate({ index, alert: alertDoc, window_minutes: windowMinutes })
      .then((r) => { if (!cancelled) setData(r) })
      .catch((e) => {
        if (cancelled) return
        const err = e as ApiError
        setError(err.message || translate(aiDialogsCopy, 'invFailed'))
      })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [open, alertDoc, index, windowMinutes, reqKey])

  async function onExportReport() {
    if (!data || !alertDoc || !index.trim()) return
    setReportPhase('pending'); setReportError(null)
    try {
      const r = await api.reportIncident({
        index,
        alert: alertDoc,
        investigation: data as unknown as Record<string, unknown>,
        include_evidence: true,
      })
      const md = r.markdown ?? ''
      const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      const ts = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19)
      const safeType = (data.alert_type || 'incident').replace(/[^a-zA-Z0-9-_]+/g, '-')
      a.href = url
      a.download = `incident-report-${safeType}-${ts}.md`
      document.body.appendChild(a); a.click(); document.body.removeChild(a)
      URL.revokeObjectURL(url)
      setReportSize(blob.size); setReportPhase('done')
    } catch (e) {
      const err = e as ApiError
      setReportError(err.message || t('exportFailed'))
      setReportPhase('error')
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent width={840} title={t('invTitle')}>
        <DialogHeader
          eyebrow={t('invTitle')}
          title={data?.alert_type ?? t('invTitle')}
          meta={
            <>
              {data?.severity && <Pill tone={sevTone(data.severity)}>{data.severity.toUpperCase()}</Pill>}
              {data?.is_likely_false_positive && <Pill tone="sev-high">{t('likelyFalsePositive')}</Pill>}
              {data?.confidence && (
                <Pill tone={confTone(data.confidence)}>
                  <span className="label-mono mr-1 opacity-70">{t('labelConfidence')}</span>
                  {data.confidence}
                </Pill>
              )}
              {data?.agentic && (
                <Pill tone="sev-info">
                  <span className="label-mono mr-1 opacity-70">{t('labelAgentic')}</span>
                  {t('agenticRounds', { n: data.agentic_steps ?? 0 })}
                </Pill>
              )}
              {typeof data?.context_count === 'number' && (
                <span className="font-mono text-11 text-muted-foreground">{t('contextCount', { n: data.context_count })}</span>
              )}
            </>
          }
        />
        <DialogBody>
          {loading && <LoadingBlock />}
          {error && (
            <ErrorBlock
              message={error}
              onRetry={() => { setError(null); setReqKey((n) => n + 1) }}
            />
          )}
          {!loading && !error && data && (
            <div className="space-y-6">
              <Content data={data} />
              {!data.agentic && !can('agentic_investigation') && (
                <EnterpriseNotice feature="agentic_investigation">{t('invBasicOnly')}</EnterpriseNotice>
              )}
            </div>
          )}
        </DialogBody>
        <DialogFooter>
          {reportPhase === 'pending' && (
            <span className="mr-auto text-12 text-[var(--t-fg-muted)]">{t('reportPending')}</span>
          )}
          {reportPhase === 'done' && (
            <span className="mr-auto text-12 text-success-foreground">{t('reportDone', { size: formatBytes(reportSize) })}</span>
          )}
          {reportPhase === 'error' && reportError && (
            <span className="mr-auto truncate text-12 text-destructive">{reportError}</span>
          )}
          <Button variant="ghost" onClick={() => onOpenChange(false)}>{t('close')}</Button>
          <Button variant="pill" onClick={canReport ? onExportReport : () => openUpgrade('incident_report')} disabled={!data || !index.trim() || reportPhase === 'pending'}>
            {reportPhase === 'pending' ? (
              <><Loader2 className="size-3.5 animate-spin" />{t('exporting')}</>
            ) : (
              <>{canReport ? <Download className="size-3.5" /> : <Lock className="size-3.5" aria-hidden="true" />}{t('exportReport')}</>
            )}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

// Reused by the analysis-records history page to render a saved investigation.
export { Content as InvestigationContent }

function Content({ data }: { data: InvestigateResponse }) {
  const t = useT(aiDialogsCopy)
  return (
    <div className="space-y-6">
      {data.degraded && <DegradedBanner />}

      {data.summary && (
        <p className="text-16 text-foreground" style={{ lineHeight: 1.6 }}>{data.summary}</p>
      )}

      {data.is_likely_false_positive && data.false_positive_reason && (
        <Section title={t('secFalsePositive')}>
          <div className={cn('rounded-lg bg-accent px-4 py-3', '[box-shadow:var(--shadow-ring-light)]')}>
            <div className="mb-1 flex items-center gap-1.5">
              <ShieldAlert className="size-3.5 text-muted-foreground" />
              <span className="label-mono">{t('labelFalsePositive')}</span>
            </div>
            <p className="text-14 leading-[1.55] text-[var(--t-fg-strong)]">{data.false_positive_reason}</p>
          </div>
        </Section>
      )}

      {data.timeline?.length > 0 && (
        <Section title={t('secTimeline')}>
          <ol className="space-y-3 pl-3 [box-shadow:1px_0_0_var(--color-line)_inset]">
            {data.timeline.map((t, i) => (
              <li key={i} className="pl-4">
                <div className="font-mono text-12 text-muted-foreground">{t.time}</div>
                <div className="text-14 leading-[1.55] text-foreground">{t.event}</div>
              </li>
            ))}
          </ol>
        </Section>
      )}

      {data.attack_chain?.length > 0 && (
        <Section title={t('secImpactChain')}>
          <ul className="space-y-2">
            {data.attack_chain.map((step, i) => (
              <li key={i} className="flex items-start gap-2 text-14 leading-[1.55]">
                <span className="mt-[7px] block size-1.5 shrink-0 rounded-full bg-info" />
                <span>
                  <span className="font-medium text-develop">{step.phase}</span>
                  {step.evidence && <><span className="text-[var(--t-fg-faint)]"> · </span><span className="text-[var(--t-fg-strong)]">{step.evidence}</span></>}
                </span>
              </li>
            ))}
          </ul>
        </Section>
      )}

      {data.affected_assets?.length > 0 && (
        <Section title={t('secAffected')}>
          <div className="flex flex-wrap gap-1.5">
            {data.affected_assets.map((a, i) => (
              <Pill key={`${a.type}-${a.id}-${i}`} tone="gray">
                <code className="font-mono text-11">{a.type}:{a.id}</code>
              </Pill>
            ))}
          </div>
        </Section>
      )}

      {data.recommended_actions?.length > 0 && (
        <Section title={t('secActions')}>
          <ol className="space-y-1.5">
            {data.recommended_actions.map((s, i) => (
              <li key={i} className="flex items-start gap-3 text-14 leading-[1.55] text-foreground">
                <span className="mt-[1px] inline-flex size-5 shrink-0 items-center justify-center rounded-full bg-secondary font-mono text-11 text-[var(--t-fg-muted)]">{i + 1}</span>
                <span>{s}</span>
              </li>
            ))}
          </ol>
        </Section>
      )}

      {data.agentic && data.tool_trace && data.tool_trace.length > 0 && (
        <TraceSection trace={data.tool_trace} />
      )}
    </div>
  )
}

function TraceSection({
  trace,
}: {
  trace: NonNullable<InvestigateResponse['tool_trace']>
}) {
  const t = useT(aiDialogsCopy)
  return (
    <Section title={t('secTrace')}>
      <ol className="space-y-1.5">
        {trace.map((step, i) => {
          const method = parseTraceMethod(step.args)
          return (
            <li
              key={i}
              className={cn(
                'flex items-start gap-3 rounded-lg bg-accent px-3 py-2 text-13',
                '[box-shadow:var(--shadow-ring-light)]',
              )}
            >
              <span className="mt-[1px] inline-flex size-5 shrink-0 items-center justify-center rounded-full bg-secondary font-mono text-11 text-[var(--t-fg-muted)]">
                {i + 1}
              </span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <code className="font-mono text-12 text-[var(--t-fg-strong)]">
                    {step.tool}
                  </code>
                  {method && (
                    <span className="font-mono text-11 text-muted-foreground">
                      {method}
                    </span>
                  )}
                  {step.error ? (
                    <Pill tone="sev-high">{t('traceFailed')}</Pill>
                  ) : (
                    <span className="font-mono text-11 text-muted-foreground">
                      {t('traceHits', { n: step.hit_count })}
                    </span>
                  )}
                </div>
                {step.error && (
                  <div className="mt-1 font-mono text-11 leading-[1.5] text-destructive">
                    {step.error}
                  </div>
                )}
              </div>
            </li>
          )
        })}
      </ol>
    </Section>
  )
}

/** Best-effort pull of the `method` out of the tool-call args JSON for display. */
function parseTraceMethod(args: string): string | null {
  try {
    const o = JSON.parse(args) as { method?: unknown }
    return typeof o.method === 'string' ? o.method : null
  } catch {
    return null
  }
}

function DegradedBanner() {
  const t = useT(aiDialogsCopy)
  return (
    <div
      role="status"
      className={cn(
        'flex items-start gap-3 rounded-xl bg-accent px-4 py-3',
        '[box-shadow:var(--shadow-ring-light)]',
      )}
    >
      <AlertCircle className="mt-0.5 size-4 shrink-0 text-destructive" />
      <div className="flex-1 text-13 leading-[1.5] text-[var(--t-fg-muted)]">
        <div className="mb-0.5 font-medium text-foreground">{t('degradedTitle')}</div>
        {t('degradedBody')}
      </div>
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
    <div className="flex items-center gap-3 px-1 py-8 text-14 text-[var(--t-fg-muted)]">
      <Loader2 className="size-4 animate-spin text-info" />
      <span>{t('invLoading')}</span>
    </div>
  )
}

function ErrorBlock({ message, onRetry }: { message: string; onRetry: () => void }) {
  const t = useT(aiDialogsCopy)
  const hint = classifyError(message).hint
  return (
    <div className={cn('flex items-start gap-3 rounded-xl bg-[var(--t-err-bg)] px-4 py-3', '[box-shadow:0_0_0_1px_rgba(255,91,79,0.3)]')}>
      <AlertCircle className="mt-0.5 size-4 shrink-0 text-destructive" />
      <div className="flex-1 text-13 leading-[1.5] text-destructive-foreground">
        <div>{message}</div>
        {hint && <div className="mt-1 text-12 text-muted-foreground">💡 {hint}</div>}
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

function sevTone(s: Severity) { return (`sev-${s}` as const) }
function confTone(c: Confidence) {
  if (c === 'high') return 'sev-info' as const
  if (c === 'medium') return 'gray' as const
  return 'sev-medium' as const
}
