// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useSearch } from '@tanstack/react-router'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  CheckIcon, CheckmarkCircle02Icon, ChevronDownIcon, CopyIcon, CornerDownLeftIcon, Delete02Icon,
  Download01Icon, HistoryIcon, LinkSquare02Icon, Loading03Icon, PauseCircleIcon, SaveIcon, ShieldAlertIcon, SparklesIcon,
  MoreHorizontalIcon, StopCircleIcon, ZapIcon,
} from '@hugeicons/core-free-icons'
import { toast } from 'sonner'

import { api } from '@/lib/api'
import { streamTrigger, type TriggerResult } from '@/lib/api/monitorAssist'
import { useCan } from '@/lib/auth'
import { confirmDialog } from '@/lib/confirm'
import { takeHandoff } from '@/lib/handoff'
import { useT } from '@/lib/i18n'
import { confidenceTone, downloadJson, parseRulesSearch, safeFileName, type RulesSearch, type RulesTab } from '@/lib/rulesView'
import { cn } from '@/lib/utils'
import { commonCopy } from '@/locales/common'
import { detectionRuleCopy, type DetectionRuleKey } from '@/locales/detectionRule'
import { IndexCombobox } from '@/components/IndexCombobox'
import {
  Code, ErrorAlert, Field, ItemKeyTab, LldTab, StreamLine, TemplateTab, UnsupportedTab,
} from '@/components/monitor-assist/AssistTabs'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import { Frame, FrameFooter, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { PageHeader } from '@/components/shell/page-header'
import { Button } from '@/components/ui/button'
import { Item } from '@/components/ui/item'
import { Label } from '@/components/ui/label'
import { Pill } from '@/components/ui/Pill'
import {
  DropdownMenu, DropdownMenuCheckboxItem, DropdownMenuContent, DropdownMenuGroup, DropdownMenuItem, DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'

/*
 * 触发器与监控配置 —— 意图卡、示例、团队规则库、
 * 置信度/RAG 徽标、规则卡、部署步骤；生成的是 Zabbix 触发器：流式生成、在 Zabbix 里
 * 直接创建（强制 disabled），外加监控配置助手的四个标签（AssistTabs）。
 * 对话可以带参数跳进来：`/detection-rules?tab=item-key&q=...&index=...&host=...`，
 * 或旧的 handoff('detection-rule')。
 */

type RuleHint = 'auto' | 'threshold' | 'aggregate' | 'nodata'
const HINTS: RuleHint[] = ['auto', 'threshold', 'aggregate', 'nodata']
const hintKey = (h: RuleHint): DetectionRuleKey => (h === 'auto' ? 'ruleTypeAuto' : (`ruleType_${h}` as DetectionRuleKey))

const EXAMPLES: Array<{ text: DetectionRuleKey; q: DetectionRuleKey; tag: Exclude<RuleHint, 'auto'> }> = [
  { text: 'ex1', q: 'ex1q', tag: 'threshold' },
  { text: 'ex2', q: 'ex2q', tag: 'aggregate' },
  { text: 'ex3', q: 'ex3q', tag: 'nodata' },
]

const TAB_LABEL: Record<RulesTab, DetectionRuleKey> = {
  trigger: 'tabTrigger', 'item-key': 'tabItemKey', template: 'tabTemplate', lld: 'tabLld', unsupported: 'tabUnsupported',
}

interface SavedRule {
  id: string
  question: string
  index: string
  created_at: string
  result: TriggerResult
}

export function DetectionRulePage() {
  const search: RulesSearch = parseRulesSearch(useSearch({ strict: false }) as Record<string, unknown>)
  const t = useT(detectionRuleCopy)
  const c = useT(commonCopy)
  const canDeploy = useCan('trigger.create')
  const canSave = useCan('library.write')
  const readOnlyReason = useCan('ai.use') ? '' : c('noPermission')
  // 进页面时定一次：对话带来的 q 填进对应标签页的输入框。
  const [initial] = useState(() => {
    const h = takeHandoff('detection-rule')
    return {
      tab: search.tab ?? 'trigger',
      q: search.q ?? h?.question ?? '',
      index: search.index ?? h?.index ?? '',
      host: search.host ?? '',
      fromChat: !!(search.q || h),
    }
  })
  const [tab, setTab] = useState<RulesTab>(initial.tab)
  const [index, setIndex] = useState(initial.index)

  return (
    <div className="@container flex w-full flex-col gap-5">
      <PageHeader title={t('title')} />
      {initial.fromChat && (
        <Alert variant="info">
          <HugeiconsIcon icon={ShieldAlertIcon} strokeWidth={2} className="size-4" />
          <AlertDescription>{t('handoffNote')}</AlertDescription>
        </Alert>
      )}
      <Tabs value={tab} onValueChange={(v) => setTab(v as RulesTab)} className="flex flex-col gap-5">
        <TabsList className="max-w-full overflow-x-auto">
          {(Object.keys(TAB_LABEL) as RulesTab[]).map((k) => <TabsTrigger key={k} value={k}>{t(TAB_LABEL[k])}</TabsTrigger>)}
        </TabsList>
        <TabsContent value="trigger">
          <TriggerTab index={index} onIndexChange={setIndex} initialQuestion={initial.tab === 'trigger' ? initial.q : ''} canDeploy={canDeploy} canSave={canSave} />
        </TabsContent>
        <TabsContent value="item-key">
          <ItemKeyTab initialQuestion={initial.tab === 'item-key' ? initial.q : ''} readOnlyReason={readOnlyReason} />
        </TabsContent>
        <TabsContent value="template">
          <TemplateTab index={index} onIndexChange={setIndex} readOnlyReason={readOnlyReason} initialHost={initial.host} />
        </TabsContent>
        <TabsContent value="lld">
          <LldTab initialQuestion={initial.tab === 'lld' ? initial.q : ''} readOnlyReason={readOnlyReason} />
        </TabsContent>
        <TabsContent value="unsupported">
          <UnsupportedTab index={index} onIndexChange={setIndex} readOnlyReason={readOnlyReason} initialHost={initial.host} />
        </TabsContent>
      </Tabs>
    </div>
  )
}

/* ---------------- 触发器 ---------------- */

function TriggerTab({
  index, onIndexChange, initialQuestion, canDeploy, canSave,
}: { index: string; onIndexChange: (v: string) => void; initialQuestion: string; canDeploy: boolean; canSave: boolean }) {
  const t = useT(detectionRuleCopy)
  const [question, setQuestion] = useState(initialQuestion)
  const [hint, setHint] = useState<RuleHint>('auto')
  const [busy, setBusy] = useState(false)
  const [chars, setChars] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<TriggerResult | null>(null)
  const [resultIndex, setResultIndex] = useState('')
  const [savedTick, setSavedTick] = useState(0)
  const ctrl = useRef<AbortController | null>(null)
  useEffect(() => () => ctrl.current?.abort(), [])

  const canSubmit = !!index.trim() && !!question.trim() && !busy

  function onGenerate() {
    if (!canSubmit) return
    setBusy(true)
    setChars(0)
    setError(null)
    setResult(null)
    const idx = index.trim()
    ctrl.current = streamTrigger(
      { index: idx, question: question.trim(), rule_type_hint: hint === 'auto' ? undefined : hint },
      {
        onChunk: (_d, full) => setChars(full.length),
        onDone: (r) => { setResult(r); setResultIndex(idx); setBusy(false) },
        onError: (m) => { setError(m || t('errGenerate')); setBusy(false) },
      },
    )
  }

  function onStop() {
    ctrl.current?.abort()
    setBusy(false)
  }

  async function onSave() {
    if (!result?.rule) return
    const id = `${Date.now()}`
    try {
      await api.statePut('detection_rule', id, {
        id, question: question.trim(), index: resultIndex, created_at: new Date().toISOString(), result,
      } satisfies SavedRule)
      toast.success(t('okSaved'))
      setSavedTick((n) => n + 1)
    } catch (e) {
      toast.error(e instanceof Error && e.message ? `${t('errSave')}: ${e.message}` : t('errSave'))
    }
  }

  function onLoadSaved(rec: SavedRule) {
    onIndexChange(rec.index)
    setQuestion(rec.question)
    setResult(rec.result)
    setResultIndex(rec.index)
    setError(null)
  }

  return (
    <div className="flex flex-col gap-5">
      <section aria-label={t('secIntent')} className="flex flex-col gap-3">
        <Frame dense spacing="sm" className="flex w-full min-w-0 flex-col [--frame-panel-header-py-adjust:2px]">
          <FrameHeader>
            <FrameTitle>{t('cardIntentTitle')}</FrameTitle>
          </FrameHeader>
          <FramePanel className="space-y-4 bg-card py-5 shadow-none!">
            <Field label={t('fieldIndex')}>
              <IndexCombobox value={index} onChange={onIndexChange} placeholder={t('fieldIndexPlaceholder')} />
            </Field>
            <Field label={t('fieldIntent')}>
              <Textarea value={question} onChange={(e) => setQuestion(e.target.value)} placeholder={t('intentPlaceholder')} className="min-h-[120px]" />
              {!result && !busy && (
                <div className="space-y-2 pt-1.5">
                  <Label className="text-muted-foreground">{t('examples')}</Label>
                  <div className="grid gap-2 sm:grid-cols-3">
                    {EXAMPLES.map((ex) => (
                      <Item
                        key={ex.text}
                        variant="outline"
                        render={<button type="button" />}
                        onClick={() => setQuestion(t(ex.q))}
                        className="group/ex h-full flex-col items-start gap-2 text-start hover:bg-accent/50"
                      >
                        <span className="min-w-0 text-sm/5 text-foreground">{t(ex.text)}</span>
                        <span className="flex w-full items-center justify-between">
                          <Badge variant="secondary" size="xs">{t(hintKey(ex.tag))}</Badge>
                          <HugeiconsIcon icon={CornerDownLeftIcon} strokeWidth={2} className="size-4 shrink-0 opacity-40 transition-opacity group-hover/ex:opacity-100" aria-hidden="true" />
                        </span>
                      </Item>
                    ))}
                  </div>
                </div>
              )}
            </Field>
            <Field label={t('fieldRuleType')}>
              <ToggleGroup
                multiple={false}
                value={[hint]}
                onValueChange={(v) => v[0] && setHint(v[0] as RuleHint)}
                variant="outline"
                size="sm"
                spacing={0}
                aria-label={t('fieldRuleType')}
                data-testid="rule-type"
              >
                {HINTS.map((h) => <ToggleGroupItem key={h} value={h}>{t(hintKey(h))}</ToggleGroupItem>)}
              </ToggleGroup>
            </Field>
            <div className="flex items-center gap-3 pt-1">
              <Button onClick={onGenerate} disabled={!canSubmit}>
                <HugeiconsIcon icon={busy ? Loading03Icon : SparklesIcon} strokeWidth={2} className={cn('size-4', busy && 'animate-spin')} />
                {busy ? t('generating') : t('generate')}
              </Button>
              {busy && (
                <Button variant="ghost" onClick={onStop}>
                  <HugeiconsIcon icon={StopCircleIcon} strokeWidth={2} className="size-4" />
                  {t('stop')}
                </Button>
              )}
            </div>
          </FramePanel>
        </Frame>
        <SavedRules reloadKey={savedTick} canWrite={canSave} onLoad={onLoadSaved} />
      </section>

      {error && <ErrorAlert message={error} />}
      {busy && <StreamLine chars={chars} />}

      {result && (
        <section aria-label={t('secResult')}>
          {result.rule
            ? <RuleCard key={JSON.stringify(result.rule)} result={result} index={resultIndex} canDeploy={canDeploy} canSave={canSave} onSave={() => void onSave()} />
            : <RefusalCard result={result} />}
        </section>
      )}
    </div>
  )
}

function SavedRules({ reloadKey, canWrite, onLoad }: { reloadKey: number; canWrite: boolean; onLoad: (r: SavedRule) => void }) {
  const t = useT(detectionRuleCopy)
  const c = useT(commonCopy)
  const [open, setOpen] = useState(false)
  const [rules, setRules] = useState<Array<{ key: string; value: SavedRule }> | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function load() {
    setError(null)
    try {
      const { items } = await api.stateList<SavedRule>('detection_rule')
      setRules(items.filter((it) => it.value?.result).sort((a, b) => b.key.localeCompare(a.key)))
    } catch (e) {
      setError(e instanceof Error && e.message ? e.message : t('errLoadSaved'))
    }
  }

  // 只在服务端确认删除后才把行拿掉（失败时行还在，错误显示出来）。
  async function onDelete(key: string, name: string) {
    if (!(await confirmDialog({ message: t('confirmDelete', { name }), danger: true }))) return
    try {
      await api.stateDelete('detection_rule', key)
      setRules((rs) => rs?.filter((x) => x.key !== key) ?? rs)
    } catch (e) {
      setError(e instanceof Error && e.message ? e.message : t('errDeleteSaved'))
    }
  }

  useEffect(() => {
    if (reloadKey === 0) return
     
    setRules(null)
  }, [reloadKey])

  return (
    <div className="flex items-center gap-2">
      <Popover open={open} onOpenChange={(next) => { setOpen(next); if (next && rules === null) void load() }}>
        <PopoverTrigger render={<Button variant="outline" size="sm" />}>
          <HugeiconsIcon icon={HistoryIcon} strokeWidth={2} className="size-3.5" />
          {t('savedRules')}
        </PopoverTrigger>
        <PopoverContent align="start" sideOffset={6} className="max-h-[360px] w-[340px] gap-0 overflow-auto p-1.5">
          {error ? (
            <div className="px-3 py-4 text-center text-xs text-destructive">
              <div className="mb-2">{t('loadFailed', { err: error })}</div>
              <Button variant="link" size="sm" onClick={() => void load()}>{c('retry')}</Button>
            </div>
          ) : rules === null ? (
            <div className="px-3 py-4 text-center text-xs text-muted-foreground">{c('loading')}…</div>
          ) : rules.length === 0 ? (
            <div className="px-3 py-4 text-center text-xs text-muted-foreground">{t('noSavedRules')}</div>
          ) : (
            <>
              {rules.map((r) => {
                const name = String(r.value.result?.rule?.name || r.value.question || t('untitled'))
                return (
                  <div key={r.key} className="group flex items-center gap-1.5 rounded-md px-1 transition-colors hover:bg-accent focus-within:bg-accent">
                    <button
                      type="button"
                      onClick={() => { onLoad(r.value); setOpen(false) }}
                      className="min-w-0 flex-1 rounded-md px-1.5 py-2 text-left outline-none"
                    >
                      <div className="truncate text-13 text-foreground">{name}</div>
                      <div className="font-mono text-11 text-muted-foreground">
                        {(r.value.created_at || '').slice(0, 16).replace('T', ' ')} · {r.value.index} · {r.value.result?.rule_type ?? '—'}
                      </div>
                    </button>
                    {canWrite && (
                      <button
                        type="button"
                        aria-label={`${c('delete')} ${name}`}
                        onClick={() => void onDelete(r.key, name)}
                        className="shrink-0 rounded-md p-1.5 text-muted-foreground opacity-0 transition-opacity hover:text-destructive focus-visible:opacity-100 group-hover:opacity-100"
                      >
                        <HugeiconsIcon icon={Delete02Icon} strokeWidth={2} className="size-3.5" />
                      </button>
                    )}
                  </div>
                )
              })}
              <div className="border-t p-1.5">
                <Button
                  variant="ghost"
                  size="sm"
                  className="w-full"
                  onClick={() => downloadJson('trigger-library.json', rules.map((r) => r.value))}
                >
                  <HugeiconsIcon icon={Download01Icon} strokeWidth={2} className="size-3.5" />
                  {t('exportLibrary')}
                </Button>
              </div>
            </>
          )}
        </PopoverContent>
      </Popover>
    </div>
  )
}

type DeployState =
  | { phase: 'idle' }
  | { phase: 'loading' }
  | { phase: 'done'; triggerid: string | null; host: string; created_count: number; url: string }
  | { phase: 'error'; message: string }

function RuleCard({ result, index, canDeploy, canSave, onSave }: { result: TriggerResult; index: string; canDeploy: boolean; canSave: boolean; onSave: () => void }) {
  const t = useT(detectionRuleCopy)
  const c = useT(commonCopy)
  const rule = result.rule!
  const ruleType = String(result.rule_type ?? rule.type ?? '—')
  const fullJson = useMemo(() => JSON.stringify(rule, null, 2), [rule])
  const [showFull, setShowFull] = useState(false)
  const [showSteps, setShowSteps] = useState(false)
  const [deploy, setDeploy] = useState<DeployState>({ phase: 'idle' })
  const [armed, setArmed] = useState(false)
  const [hosts, setHosts] = useState<string[]>([])
  const [selected, setSelected] = useState<Set<string>>(new Set())

  useEffect(() => {
    if (!canDeploy || !index) return
    let alive = true
    api.hosts(index)
      .then((r) => {
        if (!alive) return
        const names = r.hosts.map((h) => h.name)
        setHosts(names)
        setSelected(new Set(names))
      })
      .catch(() => { /* 设备列表是可选的：拿不到时按主机组整体创建 */ })
    return () => { alive = false }
  }, [index, canDeploy])

  useEffect(() => {
    if (!armed) return
    const id = setTimeout(() => setArmed(false), 4000)
    return () => clearTimeout(id)
  }, [armed])

  async function create() {
    setDeploy({ phase: 'loading' })
    try {
      const chosen = [...selected]
      const r = await api.triggerCreate({ index, rule, hosts: chosen.length ? chosen : undefined })
      setDeploy({ phase: 'done', triggerid: r.triggerid, host: r.host, created_count: r.created_count, url: r.url })
    } catch (e) {
      setDeploy({ phase: 'error', message: e instanceof Error ? e.message : String(e) })
    }
  }

  function onCreateClick() {
    if (deploy.phase === 'loading' || deploy.phase === 'done') return
    if (!armed) return setArmed(true)
    setArmed(false)
    void create()
  }

  async function copyJson() {
    try {
      await navigator.clipboard.writeText(fullJson)
      toast.success(c('copied'))
    } catch { /* 剪贴板不可用（非 https）时静默 */ }
  }

  // 模型偶尔给出奇怪的形状：每个字段都兜一下，别让一个对象直接进 React 子节点。
  const tags = Array.isArray(rule.tags) ? (rule.tags as unknown[]).map(String) : []
  const expression = typeof rule.expression === 'string' ? rule.expression : ''
  const recovery = typeof rule.recovery_expression === 'string' ? rule.recovery_expression : ''
  const meta: Array<[string, unknown]> = [
    ['name', rule.name], ['severity', rule.severity], ['priority', rule.priority],
    ['recovery_mode', rule.recovery_mode], ['manual_close', rule.manual_close], ['type', ruleType],
  ]

  return (
    <Frame dense spacing="sm" className="flex w-full min-w-0 flex-col [--frame-panel-header-py-adjust:2px]">
      <FrameHeader className="flex-row items-center justify-between gap-4">
        <FrameTitle>{t('cardRuleTitle')}</FrameTitle>
        <div className="flex flex-wrap items-center gap-2">
          <Pill tone="blue">{ruleType}</Pill>
          <Pill tone={confidenceTone(result.confidence)}>{t('confidence', { level: result.confidence })}</Pill>
        </div>
      </FrameHeader>
      <FramePanel className="space-y-5 bg-card py-5 shadow-none!">
        {!!result.rag_chunks_used && <div className="font-mono text-11 text-muted-foreground">{t('ragUsed', { n: result.rag_chunks_used })}</div>}
        {result.explanation && <p className="text-sm leading-relaxed text-muted-foreground">{result.explanation}</p>}
        <div className="grid grid-cols-1 gap-x-6 gap-y-2.5 sm:grid-cols-2">
          {meta.map(([k, v]) => (
            <div key={k} className="flex items-baseline justify-between gap-3">
              <span className="font-mono text-xs text-muted-foreground">{k}</span>
              <span className="truncate text-right font-mono text-xs text-foreground" title={String(v ?? '—')}>{String(v ?? '—')}</span>
            </div>
          ))}
          <div className="flex items-baseline justify-between gap-3">
            <span className="font-mono text-xs text-muted-foreground">status</span>
            <span className="inline-flex items-center gap-1.5 font-mono text-xs text-foreground" title={t('disabledTitle')}>
              <HugeiconsIcon icon={PauseCircleIcon} strokeWidth={2} className="size-3.5 text-muted-foreground" aria-hidden="true" />
              {t('statusDisabled')}
            </span>
          </div>
        </div>
        {tags.length > 0 && (
          <div className="space-y-1.5">
            <Label className="text-muted-foreground">{t('labelTags')}</Label>
            <div className="flex flex-wrap gap-1.5">
              {tags.map((tag) => (
                <Pill key={tag} tone={tag.startsWith('rst-copilot') ? 'blue' : 'gray'}><code className="font-mono text-11">{tag}</code></Pill>
              ))}
            </div>
          </div>
        )}
        {expression && <Code value={expression} title={t('labelExpression')} />}
        {recovery && <Code value={recovery} title={t('labelRecovery')} />}
        <div className="space-y-1.5">
          <Button variant="ghost" size="sm" className="-ml-2" aria-expanded={showFull} onClick={() => setShowFull((v) => !v)}>
            <HugeiconsIcon icon={ChevronDownIcon} strokeWidth={2} className={cn('size-3.5 transition-transform duration-150', showFull && 'rotate-180')} />
            {t('showFullJson')}
          </Button>
          {showFull && <Code value={fullJson} title={t('showFullJson')} language="json" />}
        </div>
      </FramePanel>
      <FrameFooter className="gap-3">
        {canDeploy && hosts.length > 1 && deploy.phase !== 'done' && (
          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <Label className="text-xs text-muted-foreground">{t('hostsLabel', { n: selected.size, total: hosts.length })}</Label>
              <div className="flex items-center gap-1">
                <Button variant="link" size="xs" onClick={() => setSelected(new Set(hosts))}>{t('selectAll')}</Button>
                <Button variant="link" size="xs" onClick={() => setSelected(new Set())}>{t('selectNone')}</Button>
              </div>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {hosts.map((h) => {
                const on = selected.has(h)
                return (
                  <Button
                    key={h}
                    size="xs"
                    variant={on ? 'secondary' : 'outline'}
                    aria-pressed={on}
                    className="font-mono"
                    onClick={() => setSelected((s) => { const n = new Set(s); if (n.has(h)) n.delete(h); else n.add(h); return n })}
                  >
                    {on && <HugeiconsIcon icon={CheckIcon} strokeWidth={2} className="size-3" />}
                    {h}
                  </Button>
                )
              })}
            </div>
          </div>
        )}
        <div className="flex flex-wrap items-center gap-3">
          {canDeploy && (
            <Button
              size="sm"
              variant={armed ? 'destructive' : 'default'}
              onClick={onCreateClick}
              disabled={deploy.phase === 'loading' || deploy.phase === 'done' || (hosts.length > 1 && selected.size === 0)}
            >
              <HugeiconsIcon icon={deploy.phase === 'loading' ? Loading03Icon : ZapIcon} strokeWidth={2} className={cn('size-3.5', deploy.phase === 'loading' && 'animate-spin')} />
              {deploy.phase === 'done' ? t('created') : deploy.phase === 'loading' ? t('creating') : armed ? t('createConfirm') : t('create')}
            </Button>
          )}
          <DropdownMenu>
            <DropdownMenuTrigger
              render={<Button variant={canDeploy ? 'outline' : 'default'} size="sm" data-testid="rule-more" />}
            >
              <HugeiconsIcon icon={MoreHorizontalIcon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
              {t('moreActions')}
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start" className="min-w-48">
              <DropdownMenuGroup>
                {canSave && (
                  <DropdownMenuItem onClick={onSave}>
                    <HugeiconsIcon icon={SaveIcon} strokeWidth={2} aria-hidden="true" />
                    {t('saveRule')}
                  </DropdownMenuItem>
                )}
                <DropdownMenuItem onClick={() => void copyJson()}>
                  <HugeiconsIcon icon={CopyIcon} strokeWidth={2} aria-hidden="true" />
                  {t('copyJson')}
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => downloadJson(`${safeFileName(rule.name, 'trigger')}.json`, rule)}>
                  <HugeiconsIcon icon={Download01Icon} strokeWidth={2} aria-hidden="true" />
                  {t('exportJson')}
                </DropdownMenuItem>
                <DropdownMenuCheckboxItem checked={showSteps} onCheckedChange={setShowSteps}>
                  {t('showDeploySteps')}
                </DropdownMenuCheckboxItem>
              </DropdownMenuGroup>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
        {!canDeploy && <p className="text-xs text-muted-foreground">{t('readOnlyHint')}</p>}
        {deploy.phase === 'done' && (
          <Alert variant="success">
            <HugeiconsIcon icon={CheckmarkCircle02Icon} strokeWidth={2} className="size-4" />
            <AlertDescription className="flex flex-col gap-1">
              <span className="font-medium text-foreground">
                {deploy.created_count > 1 ? t('createdMany', { n: deploy.created_count }) : t('createdOne')}
                {deploy.created_count === 1 && deploy.triggerid && <code className="ms-2 font-mono text-12 opacity-80">id {deploy.triggerid}</code>}
              </span>
              <span>{t('createdBody')}</span>
              {deploy.url && (
                <a href={deploy.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1.5 font-medium text-info hover:underline">
                  <HugeiconsIcon icon={LinkSquare02Icon} strokeWidth={2} className="size-3.5" />
                  {t('openInZabbix')}
                </a>
              )}
            </AlertDescription>
          </Alert>
        )}
        {deploy.phase === 'error' && <ErrorAlert message={t('errCreate', { err: deploy.message })} />}
        {showSteps && <DeploySteps />}
      </FrameFooter>
    </Frame>
  )
}

function DeploySteps() {
  const t = useT(detectionRuleCopy)
  const steps: ReactNode[] = [
    t('step1'),
    t('step2'),
    <><strong className="font-medium text-foreground">{t('step3Strong')}</strong>{t('step3Rest')}</>,
    t('step4'),
  ]
  return (
    <div className="rounded-lg border bg-muted/50 p-4">
      <ol className="space-y-2 text-13 leading-relaxed text-foreground">
        {steps.map((s, i) => (
          <li key={i} className="flex items-start gap-2.5">
            <span className="mt-0.5 inline-flex size-5 shrink-0 items-center justify-center rounded-full border border-primary bg-card font-mono text-11 font-medium text-primary">{i + 1}</span>
            <span>{s}</span>
          </li>
        ))}
      </ol>
    </div>
  )
}

function RefusalCard({ result }: { result: TriggerResult }) {
  const t = useT(detectionRuleCopy)
  return (
    <Frame dense spacing="sm" className="flex w-full min-w-0 flex-col [--frame-panel-header-py-adjust:2px]">
      <FrameHeader className="flex-row items-center justify-between gap-4">
        <div className="flex items-center gap-2.5">
          <HugeiconsIcon icon={ShieldAlertIcon} strokeWidth={2} className="size-4 text-destructive" />
          <FrameTitle>{t('refusalTitle')}</FrameTitle>
        </div>
        <Pill tone="sev-medium">{t('confidence', { level: result.confidence })}</Pill>
      </FrameHeader>
      <FramePanel className="space-y-3 bg-card py-5 shadow-none!">
        {result.explanation && <p className="text-sm leading-relaxed text-foreground">{result.explanation}</p>}
        {result.confidence_reason && <p className="text-13 leading-relaxed text-muted-foreground">{result.confidence_reason}</p>}
        <div className="rounded-lg border bg-muted/50 px-3.5 py-2.5">
          <p className="text-13 leading-relaxed text-muted-foreground">
            <strong className="font-medium text-foreground">{t('suggestLabel')}</strong>
            {t('suggestBody')}
          </p>
        </div>
      </FramePanel>
    </Frame>
  )
}
