// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  AlertCircleIcon, CheckmarkCircle02Icon, CornerDownLeftIcon, Loading03Icon, SparklesIcon, StopCircleIcon,
  TriangleAlertIcon,
} from '@hugeicons/core-free-icons'

import { api } from '@/lib/api'
import {
  diagnoseUnsupported, recommendTemplates, streamItemKey, streamLld,
  type ItemKeyResult, type LldResult, type TemplateResult, type UnsupportedResult,
} from '@/lib/api/monitorAssist'
import { useT } from '@/lib/i18n'
import { confidenceTone } from '@/lib/rulesView'
import { cn } from '@/lib/utils'
import { detectionRuleCopy } from '@/locales/detectionRule'
import { IndexCombobox } from '@/components/IndexCombobox'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import {
  CodeBlock, CodeBlockContent, CodeBlockCopyButton, CodeBlockHeader, CodeBlockLanguage, CodeBlockTitle,
} from '@/components/reui/code-block/code-block'
import { Frame, FrameDescription, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Item } from '@/components/ui/item'
import { Label } from '@/components/ui/label'
import { Pill } from '@/components/ui/Pill'
import { ScrollArea, ScrollBar } from '@/components/ui/scroll-area'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'

/*
 * 监控配置助手的四个标签：NL → item key / OID、模板推荐、LLD 草稿、不支持监控项诊断。
 * 全部只读（不写 Zabbix），但走 POST —— 后端的只读角色闸会拦 viewer，所以 viewer 这里
 * 按钮禁用并说明原因，而不是让它点了报 403。
 */

/* ---------------- 共用 ---------------- */

interface StreamCb<T> {
  onChunk?: (d: string, full: string) => void
  onDone: (r: T) => void
  onError: (m: string) => void
}

function useAssist<T>() {
  const [busy, setBusy] = useState(false)
  const [chars, setChars] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<T | null>(null)
  const ctrl = useRef<AbortController | null>(null)
  const gen = useRef(0)
  useEffect(() => () => ctrl.current?.abort(), [])

  function begin() {
    setBusy(true)
    setChars(0)
    setError(null)
    setResult(null)
    return ++gen.current
  }
  function stream(go: (cb: StreamCb<T>) => AbortController) {
    const id = begin()
    const live = () => id === gen.current
    ctrl.current = go({
      onChunk: (_d, full) => live() && setChars(full.length),
      onDone: (r) => { if (live()) { setResult(r); setBusy(false) } },
      onError: (m) => { if (live()) { setError(m); setBusy(false) } },
    })
  }
  function call(p: () => Promise<T>) {
    const id = begin()
    p()
      .then((r) => { if (id === gen.current) setResult(r) })
      .catch((e) => { if (id === gen.current) setError(e instanceof Error ? e.message : String(e)) })
      .finally(() => { if (id === gen.current) setBusy(false) })
  }
  function stop() {
    gen.current++
    ctrl.current?.abort()
    setBusy(false)
  }
  return { busy, chars, error, result, setError, stream, call, stop }
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <div className="space-y-1.5">
      <Label className="text-xs text-muted-foreground">{label}</Label>
      {children}
      {hint && <p className="text-12 leading-[1.5] text-muted-foreground">{hint}</p>}
    </div>
  )
}

export function ErrorAlert({ message }: { message: string }) {
  return (
    <Alert variant="destructive">
      <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
      <AlertDescription className="break-words">{message}</AlertDescription>
    </Alert>
  )
}

export function StreamLine({ chars }: { chars: number }) {
  const t = useT(detectionRuleCopy)
  return (
    <div role="status" className="flex items-center gap-2 px-1 font-mono text-12 text-muted-foreground">
      <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} className="size-3.5 animate-pulse text-info" />
      {t('streaming', { n: chars })}
    </div>
  )
}

function RunBar({
  busy, disabled, label, onRun, onStop, reason,
}: { busy: boolean; disabled: boolean; label: string; onRun: () => void; onStop?: () => void; reason: string }) {
  const t = useT(detectionRuleCopy)
  return (
    <div className="flex flex-wrap items-center gap-3 pt-1">
      <Button onClick={onRun} disabled={busy || disabled} title={reason || undefined}>
        <HugeiconsIcon icon={busy ? Loading03Icon : SparklesIcon} strokeWidth={2} className={cn('size-4', busy && 'animate-spin')} />
        {busy ? t('generating') : label}
      </Button>
      {busy && onStop && (
        <Button variant="ghost" onClick={onStop}>
          <HugeiconsIcon icon={StopCircleIcon} strokeWidth={2} className="size-4" />
          {t('stop')}
        </Button>
      )}
      {reason && <span className="text-12 text-muted-foreground">{reason}</span>}
    </div>
  )
}

export function Code({ value, title, language = 'text' }: { value: string; title: string; language?: string }) {
  return (
    <CodeBlock code={value} language={language} className="w-full min-w-0">
      <CodeBlockHeader>
        <CodeBlockTitle>{title}</CodeBlockTitle>
        <CodeBlockLanguage>{language}</CodeBlockLanguage>
        <div className="ms-auto flex items-center gap-1">
          <CodeBlockCopyButton />
        </div>
      </CodeBlockHeader>
      <ScrollArea className="rounded-(--code-block-radius) **:data-[slot=scroll-area-viewport]:max-h-[calc(24*var(--code-block-line-height)+var(--code-block-padding))] [&>[data-slot=scroll-area-viewport]>div]:block!">
        <CodeBlockContent />
        <ScrollBar orientation="horizontal" />
      </ScrollArea>
    </CodeBlock>
  )
}

/** 主机组下的设备下拉。`allowAll` 时多一档「整个主机组」（值为空串的哨兵）。 */
const ALL_HOSTS = '__all__'
export function HostSelect({
  index, value, onChange, allowAll,
}: { index: string; value: string; onChange: (v: string) => void; allowAll?: boolean }) {
  const t = useT(detectionRuleCopy)
  const [hosts, setHosts] = useState<string[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    const idx = index.trim()
    if (!idx) {
       
      setHosts([])
      return
    }
    let alive = true
    setHosts(null)
    setErr(null)
    const timer = setTimeout(() => {
      api.hosts(idx)
        .then((r) => { if (alive) setHosts(r.hosts.map((h) => h.name)) })
        .catch((e) => { if (alive) { setHosts([]); setErr(e instanceof Error ? e.message : String(e)) } })
    }, 400)
    return () => { alive = false; clearTimeout(timer) }
  }, [index])

  const placeholder = hosts === null ? t('hostsLoading') : hosts.length === 0 ? t('hostsEmpty') : t('hostPlaceholder')
  return (
    <div className="space-y-1">
      <Select
        value={value || (allowAll ? ALL_HOSTS : null)}
        onValueChange={(v) => onChange(v === ALL_HOSTS || v == null ? '' : String(v))}
        disabled={!hosts || (hosts.length === 0 && !allowAll)}
      >
        <SelectTrigger className="w-full sm:w-80" aria-label={t('fieldHost')}>
          <SelectValue placeholder={placeholder}>{(v) => (v === ALL_HOSTS ? t('allHosts') : String(v ?? ''))}</SelectValue>
        </SelectTrigger>
        <SelectContent>
          {allowAll && <SelectItem value={ALL_HOSTS}>{t('allHosts')}</SelectItem>}
          {(hosts ?? []).map((h) => <SelectItem key={h} value={h}>{h}</SelectItem>)}
        </SelectContent>
      </Select>
      {err && <p className="text-12 text-destructive">{err}</p>}
    </div>
  )
}

function ResultFrame({ title, desc, badge, children }: { title: string; desc?: string; badge?: ReactNode; children: ReactNode }) {
  return (
    <Frame dense spacing="sm" className="flex w-full min-w-0 flex-col">
      <FrameHeader className="flex-row items-start justify-between gap-4">
        <div className="flex flex-col gap-px">
          <FrameTitle>{title}</FrameTitle>
          {desc && <FrameDescription className="text-xs text-pretty">{desc}</FrameDescription>}
        </div>
        {badge}
      </FrameHeader>
      <FramePanel className="flex flex-col gap-4 bg-card py-5 shadow-none!">{children}</FramePanel>
    </Frame>
  )
}

// 标签名已经说了这一块是什么，输入区不再重复标题和说明。
function InputFrame({ children }: { children: ReactNode }) {
  return (
    <Frame dense spacing="sm" className="flex w-full min-w-0 flex-col">
      <FramePanel className="space-y-4 bg-card py-5 shadow-none!">{children}</FramePanel>
    </Frame>
  )
}

function Meta({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <span className="font-mono text-xs text-muted-foreground">{label}</span>
      <span className="truncate text-right font-mono text-xs text-foreground">{value || '—'}</span>
    </div>
  )
}

function ConfidencePill({ level }: { level: string }) {
  const t = useT(detectionRuleCopy)
  return <Pill tone={confidenceTone(level)}>{t('confidence', { level })}</Pill>
}

interface TabProps {
  index: string
  onIndexChange: (v: string) => void
  /** 空串 = 可以写；否则是禁用原因（只读账号）。 */
  readOnlyReason: string
}

/* ---------------- NL → item key / OID ---------------- */

export function ItemKeyTab({ initialQuestion, readOnlyReason }: { initialQuestion?: string } & Pick<TabProps, 'readOnlyReason'>) {
  const t = useT(detectionRuleCopy)
  const [question, setQuestion] = useState(initialQuestion ?? '')
  const [vendor, setVendor] = useState('')
  const a = useAssist<ItemKeyResult>()
  const run = () => {
    if (!question.trim()) return
    a.stream((cb) => streamItemKey({ question: question.trim(), vendor: vendor.trim() || undefined }, cb))
  }
  const r = a.result
  return (
    <div className="flex flex-col gap-5">
      <InputFrame>
        <Field label={t('fieldQuestion')}>
          <Textarea value={question} onChange={(e) => setQuestion(e.target.value)} placeholder={t('itemKeyPlaceholder')} className="min-h-[88px]" />
          <div className="flex flex-wrap gap-1.5 pt-1">
            {(['itemKeyEx1', 'itemKeyEx2', 'itemKeyEx3'] as const).map((k) => (
              <Button key={k} variant="outline" size="xs" onClick={() => setQuestion(t(k))}>{t(k)}</Button>
            ))}
          </div>
        </Field>
        <Field label={t('fieldVendor')}>
          <Input value={vendor} onChange={(e) => setVendor(e.target.value)} placeholder={t('vendorPlaceholder')} className="sm:max-w-80" />
        </Field>
        <RunBar busy={a.busy} disabled={!question.trim() || !!readOnlyReason} label={t('itemKeyRun')} onRun={run} onStop={a.stop} reason={readOnlyReason} />
      </InputFrame>

      {a.error && <ErrorAlert message={a.error} />}
      {a.busy && <StreamLine chars={a.chars} />}
      {r && (
        <ResultFrame title={t('suggestionsTitle')} desc={r.explanation} badge={<ConfidencePill level={r.confidence} />}>
          {r.template_hint && (
            <Alert variant="info">
              <HugeiconsIcon icon={CheckmarkCircle02Icon} strokeWidth={2} className="size-4" />
              <AlertDescription>{t('templateHint', { name: r.template_hint })}</AlertDescription>
            </Alert>
          )}
          {r.suggestions.length === 0 && <p className="text-sm text-muted-foreground">{t('noSuggestions')}</p>}
          {r.suggestions.map((s, i) => (
            <Item key={`${s.key}-${i}`} variant="outline" className="flex-col items-stretch gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{s.name}</span>
                <Badge size="sm" variant="secondary" className="font-mono">{s.item_type}</Badge>
                {s.lld && <Badge size="sm" variant="info-light">{t('lldBadge')}</Badge>}
                <Badge size="sm" variant={s.kb_verified ? 'success-light' : 'warning-light'}>
                  {s.kb_verified ? t('kbVerified') : t('kbUnverified')}
                </Badge>
              </div>
              <Code value={s.key} title={t('colKey')} />
              {s.snmp_oid && <Code value={s.snmp_oid} title={t('colOid')} />}
              <div className="grid grid-cols-1 gap-x-6 gap-y-1.5 sm:grid-cols-3">
                <Meta label={t('colValueType')} value={s.value_type} />
                <Meta label={t('colUnits')} value={s.units} />
                <Meta label={t('colDelay')} value={s.delay} />
              </div>
              {s.preprocessing.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="font-mono text-xs text-muted-foreground">{t('colPreprocessing')}</span>
                  {s.preprocessing.map((p) => <Badge key={p} size="sm" variant="outline">{p}</Badge>)}
                </div>
              )}
              {s.reason && <p className="text-13 text-muted-foreground">{s.reason}</p>}
            </Item>
          ))}
        </ResultFrame>
      )}
    </div>
  )
}

/* ---------------- 模板推荐 ---------------- */

export function TemplateTab({ index, onIndexChange, readOnlyReason, initialHost }: TabProps & { initialHost?: string }) {
  const t = useT(detectionRuleCopy)
  const [host, setHost] = useState(initialHost ?? '')
  // 换了主机组，之前选的主机多半不在新组里（后端 404）：跟着清掉。从「没选组」到
  // 选上第一个组不清 —— 深链只带了 ?host= 时，人得先选组，主机不能跟着丢。
  const [hostIndex, setHostIndex] = useState(index)
  if (hostIndex !== index) {
    setHostIndex(index)
    if (hostIndex.trim()) setHost('')
  }
  const a = useAssist<TemplateResult>()
  const run = () => {
    if (!index.trim()) return a.setError(t('errIndexRequired'))
    if (!host) return a.setError(t('errHostRequired'))
    a.call(() => recommendTemplates({ index: index.trim(), host }))
  }
  const r = a.result
  return (
    <div className="flex flex-col gap-5">
      <InputFrame>
        <Field label={t('fieldIndex')}>
          <IndexCombobox value={index} onChange={onIndexChange} placeholder={t('fieldIndexPlaceholder')} />
        </Field>
        <Field label={t('fieldHost')}>
          <HostSelect index={index} value={host} onChange={setHost} />
        </Field>
        <RunBar busy={a.busy} disabled={!!readOnlyReason} label={t('templateRun')} onRun={run} reason={readOnlyReason} />
      </InputFrame>
      {a.error && <ErrorAlert message={a.error} />}
      {r && (
        <ResultFrame title={t('templateTitle')} desc={r.explanation}>
          {r.missing_info && (
            <Alert variant="warning">
              <HugeiconsIcon icon={TriangleAlertIcon} strokeWidth={2} className="size-4" />
              <AlertDescription>{t('missingInfo', { text: r.missing_info })}</AlertDescription>
            </Alert>
          )}
          {r.recommendations.length === 0 && <p className="text-sm text-muted-foreground">{t('noTemplates')}</p>}
          {r.recommendations.map((rec) => (
            <Item key={rec.templateid} variant="outline" className="flex-col items-stretch gap-1.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-medium">{rec.name}</span>
                <ConfidencePill level={rec.confidence} />
              </div>
              {rec.reason && <p className="text-13 text-muted-foreground">{rec.reason}</p>}
            </Item>
          ))}
        </ResultFrame>
      )}
    </div>
  )
}

/* ---------------- LLD 草稿 ---------------- */

export function LldTab({ initialQuestion, readOnlyReason }: { initialQuestion?: string } & Pick<TabProps, 'readOnlyReason'>) {
  const t = useT(detectionRuleCopy)
  const [question, setQuestion] = useState(initialQuestion ?? '')
  const [vendor, setVendor] = useState('')
  const a = useAssist<LldResult>()
  const run = () => {
    if (!question.trim()) return
    a.stream((cb) => streamLld({ question: question.trim(), vendor: vendor.trim() || undefined }, cb))
  }
  const r = a.result
  const rule = r?.rule
  return (
    <div className="flex flex-col gap-5">
      <InputFrame>
        <Field label={t('fieldQuestion')}>
          <Textarea value={question} onChange={(e) => setQuestion(e.target.value)} placeholder={t('lldPlaceholder')} className="min-h-[88px]" />
        </Field>
        <Field label={t('fieldVendor')}>
          <Input value={vendor} onChange={(e) => setVendor(e.target.value)} placeholder={t('vendorPlaceholder')} className="sm:max-w-80" />
        </Field>
        <RunBar busy={a.busy} disabled={!question.trim() || !!readOnlyReason} label={t('lldRun')} onRun={run} onStop={a.stop} reason={readOnlyReason} />
      </InputFrame>
      {a.error && <ErrorAlert message={a.error} />}
      {a.busy && <StreamLine chars={a.chars} />}
      {r && !rule && (
        <ResultFrame title={t('lldRefused')} badge={<ConfidencePill level={r.confidence} />}>
          {r.explanation && <p className="text-sm">{r.explanation}</p>}
        </ResultFrame>
      )}
      {r && rule && (
        <ResultFrame title={t('lldTitle')} desc={r.explanation} badge={<ConfidencePill level={r.confidence} />}>
          <Alert variant="info">
            <HugeiconsIcon icon={CornerDownLeftIcon} strokeWidth={2} className="size-4" />
            <AlertDescription>{t('lldDraftOnly')}</AlertDescription>
          </Alert>
          {r.warnings.map((w) => (
            <Alert key={w} variant="warning">
              <HugeiconsIcon icon={TriangleAlertIcon} strokeWidth={2} className="size-4" />
              <AlertDescription>{w}</AlertDescription>
            </Alert>
          ))}
          <div className="flex flex-col gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{rule.name}</span>
              <Badge size="sm" variant="secondary" className="font-mono">{rule.item_type}</Badge>
              <Badge size="sm" variant="outline" className="font-mono">{rule.delay}</Badge>
              <Badge size="sm" variant="outline">{t('lldLifetime', { v: rule.lifetime })}</Badge>
            </div>
            <Code value={rule.key} title={t('lldRule')} />
            {rule.snmp_oid && <Code value={rule.snmp_oid} title={t('colOid')} />}
          </div>
          {rule.filter.conditions.length > 0 && (
            <div className="flex flex-col gap-1.5">
              <span className="text-xs font-medium text-muted-foreground">{t('lldFilter', { op: rule.filter.evaltype.toUpperCase() })}</span>
              {rule.filter.conditions.map((c, i) => (
                <code key={i} className="font-mono text-12">{c.macro} {c.operator} {c.value}</code>
              ))}
            </div>
          )}
          {rule.item_prototypes.length > 0 && (
            <div className="flex flex-col gap-2">
              <span className="text-xs font-medium text-muted-foreground">{t('lldItemProtos', { n: rule.item_prototypes.length })}</span>
              {rule.item_prototypes.map((p, i) => (
                <Item key={`${p.key}-${i}`} variant="muted" size="sm" className="flex-col items-stretch gap-1">
                  <span className="text-13 font-medium">{p.name}</span>
                  <code className="break-all font-mono text-12">{p.key}</code>
                  {p.snmp_oid && <code className="break-all font-mono text-11 text-muted-foreground">{p.snmp_oid}</code>}
                  <span className="font-mono text-11 text-muted-foreground">
                    {[p.value_type, p.units, ...p.preprocessing].filter(Boolean).join(' · ')}
                  </span>
                </Item>
              ))}
            </div>
          )}
          {rule.trigger_prototypes.length > 0 && (
            <div className="flex flex-col gap-2">
              <span className="text-xs font-medium text-muted-foreground">{t('lldTriggerProtos', { n: rule.trigger_prototypes.length })}</span>
              {rule.trigger_prototypes.map((p, i) => (
                <Item key={`${p.name}-${i}`} variant="muted" size="sm" className="flex-col items-stretch gap-1">
                  <span className="flex items-center gap-2 text-13 font-medium">
                    {p.name}
                    <Badge size="sm" variant="outline" className="font-mono">{p.severity}</Badge>
                  </span>
                  <code className="break-all font-mono text-12">{p.expression}</code>
                </Item>
              ))}
            </div>
          )}
          <Code value={JSON.stringify(rule, null, 2)} title="JSON" language="json" />
        </ResultFrame>
      )}
    </div>
  )
}

/* ---------------- 不支持监控项诊断 ---------------- */

export function UnsupportedTab({ index, onIndexChange, readOnlyReason, initialHost }: TabProps & { initialHost?: string }) {
  const t = useT(detectionRuleCopy)
  const [host, setHost] = useState(initialHost ?? '')
  // 换了主机组，之前选的主机多半不在新组里（后端 404）：跟着清掉。从「没选组」到
  // 选上第一个组不清 —— 深链只带了 ?host= 时，人得先选组，主机不能跟着丢。
  const [hostIndex, setHostIndex] = useState(index)
  if (hostIndex !== index) {
    setHostIndex(index)
    if (hostIndex.trim()) setHost('')
  }
  const a = useAssist<UnsupportedResult>()
  const run = () => {
    if (!index.trim()) return a.setError(t('errIndexRequired'))
    a.call(() => diagnoseUnsupported({ index: index.trim(), host: host || undefined }))
  }
  const r = a.result
  return (
    <div className="flex flex-col gap-5">
      <InputFrame>
        <Field label={t('fieldIndex')}>
          <IndexCombobox value={index} onChange={onIndexChange} placeholder={t('fieldIndexPlaceholder')} />
        </Field>
        <Field label={t('hostOptional')}>
          <HostSelect index={index} value={host} onChange={setHost} allowAll />
        </Field>
        <RunBar busy={a.busy} disabled={!!readOnlyReason} label={t('unsupportedRun')} onRun={run} reason={readOnlyReason} />
      </InputFrame>
      {a.error && <ErrorAlert message={a.error} />}
      {r && (
        <ResultFrame title={t('unsupportedTitle', { n: r.items.length })} desc={r.summary}>
          {r.degraded && (
            <Alert variant="warning">
              <HugeiconsIcon icon={TriangleAlertIcon} strokeWidth={2} className="size-4" />
              <AlertDescription>{t('degradedHint')}</AlertDescription>
            </Alert>
          )}
          {r.items.length === 0 && (
            <p className="flex items-center gap-2 text-sm text-muted-foreground">
              <HugeiconsIcon icon={CheckmarkCircle02Icon} strokeWidth={2} className="size-4 text-success" />
              {t('unsupportedNone')}
            </p>
          )}
          {r.items.map((it) => (
            <Item key={it.itemid} variant="outline" className="flex-col items-stretch gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{it.name}</span>
                {it.host && <Badge size="sm" variant="outline" className="font-mono">{it.host}</Badge>}
                <Badge size="sm" variant="warning-light">{it.label}</Badge>
                {it.diagnosis && <ConfidencePill level={it.diagnosis.confidence} />}
              </div>
              <code className="break-all font-mono text-12">{it.key}</code>
              {it.error && (
                <p className="break-words text-12 text-destructive">
                  <span className="font-medium">{t('zabbixError')}</span> {it.error}
                </p>
              )}
              {it.diagnosis && (
                <div className="flex flex-col gap-1.5 rounded-md bg-muted/50 px-3 py-2">
                  {it.diagnosis.cause && <p className="text-13"><span className="font-medium">{t('cause')}</span> {it.diagnosis.cause}</p>}
                  {it.diagnosis.fix_steps.length > 0 && (
                    <ol className="list-decimal space-y-0.5 ps-5 text-13 text-muted-foreground">
                      {it.diagnosis.fix_steps.map((s) => <li key={s}>{s}</li>)}
                    </ol>
                  )}
                  {it.diagnosis.suggested_key && <Meta label={t('suggestedKey')} value={it.diagnosis.suggested_key} />}
                  {it.diagnosis.suggested_oid && <Meta label={t('suggestedOid')} value={it.diagnosis.suggested_oid} />}
                </div>
              )}
            </Item>
          ))}
        </ResultFrame>
      )}
    </div>
  )
}
