// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  AlertCircleIcon, CalendarSetting01Icon, CheckmarkCircle02Icon, Loading03Icon, RefreshIcon, SparklesIcon,
  TriangleAlertIcon,
} from '@hugeicons/core-free-icons'
import { toast } from 'sonner'

import {
  applyMaintenance, cancelMaintenance, draftMaintenance, listMaintenances, type MaintenanceDraft, type MaintenanceItem,
} from '@/lib/api/maintenance'
import { useGate } from '@/hooks/useGate'
import type { ApiError } from '@/lib/api'
import { useT } from '@/lib/i18n'
import { fmtDuration, fmtWhen, secondsLeft, tagText } from '@/lib/maintenanceView'
import { cn } from '@/lib/utils'
import { maintenanceCopy, type MaintenanceKey } from '@/locales/maintenance'
import { IndexCombobox } from '@/components/IndexCombobox'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import { Frame, FrameDescription, FrameFooter, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { PageHeader } from '@/components/shell/page-header'
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Textarea } from '@/components/ui/textarea'

/*
 * 维护窗口助手：自然语言 → /draft（只预览，不写 Zabbix）→ 人工确认 → /apply（带一次性
 * 确认令牌，后端用的是它存下的参数，不是前端回传的）→ 列表刷新。
 * 创建需要 admin/analyst：viewer 只能看列表（后端 /draft 也会被只读闸拦）。
 */

const EXAMPLES: MaintenanceKey[] = ['ex1', 'ex2', 'ex3']

export function MaintenancePage() {
  const t = useT(maintenanceCopy)
  const gate = useGate('maintenance.apply')
  const [index, setIndex] = useState('')
  const [request, setRequest] = useState('')
  const [drafting, setDrafting] = useState(false)
  const [draftError, setDraftError] = useState<string | null>(null)
  const [draft, setDraft] = useState<MaintenanceDraft | null>(null)
  const [listKey, setListKey] = useState(0)

  async function onDraft() {
    if (!index.trim()) return setDraftError(t('errIndexRequired'))
    if (!request.trim()) return setDraftError(t('errRequestRequired'))
    setDrafting(true)
    setDraftError(null)
    setDraft(null)
    try {
      setDraft(await draftMaintenance({ index: index.trim(), question: request.trim() }))
    } catch (e) {
      setDraftError(e instanceof Error ? e.message : String(e))
    } finally {
      setDrafting(false)
    }
  }

  return (
    <div className="@container flex w-full flex-col gap-5">
      <PageHeader
        title={t('title')}
        actions={
          <Button variant="outline" size="sm" onClick={() => setListKey((n) => n + 1)}>
            <HugeiconsIcon icon={RefreshIcon} strokeWidth={2} className="size-3.5" />
            {t('refresh')}
          </Button>
        }
      />

      <section aria-label={t('secDraft')}>
        <Frame dense spacing="sm" className="flex w-full min-w-0 flex-col [--frame-panel-header-py-adjust:2px]">
          <FrameHeader>
            <FrameTitle>{t('cardDraftTitle')}</FrameTitle>
          </FrameHeader>
          <FramePanel className="space-y-4 bg-card py-5 shadow-none!">
            <Field label={t('fieldIndex')}>
              <IndexCombobox value={index} onChange={setIndex} placeholder={t('fieldIndexPlaceholder')} />
            </Field>
            <Field label={t('fieldRequest')}>
              <Textarea
                value={request}
                onChange={(e) => setRequest(e.target.value)}
                placeholder={t('requestPlaceholder')}
                className="min-h-[96px]"
                disabled={!gate.allowed}
              />
              {gate.allowed && (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {EXAMPLES.map((k) => (
                    <Button key={k} variant="outline" size="xs" className="h-auto min-h-6 whitespace-normal text-start" onClick={() => setRequest(t(k))}>
                      {t(k)}
                    </Button>
                  ))}
                </div>
              )}
            </Field>
            <div className="flex flex-wrap items-center gap-3 pt-1">
              <Button onClick={() => void onDraft()} disabled={drafting || !gate.allowed}>
                <HugeiconsIcon icon={drafting ? Loading03Icon : SparklesIcon} strokeWidth={2} className={cn('size-4', drafting && 'animate-spin')} />
                {drafting ? t('drafting') : t('draft')}
              </Button>
              {!gate.allowed && <span className="text-12 text-muted-foreground">{t('operatorOnly')}</span>}
            </div>
          </FramePanel>
        </Frame>
      </section>

      {draftError && <ErrorAlert message={draftError} />}

      {draft && (
        <DraftPreview
          draft={draft}
          onDiscard={() => setDraft(null)}
          onApplied={() => { setDraft(null); setListKey((n) => n + 1) }}
        />
      )}

      <MaintenanceList index={index} reloadKey={listKey} canCancel={gate.allowed} />
    </div>
  )
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="space-y-1.5">
      <Label className="text-xs text-muted-foreground">{label}</Label>
      {children}
    </div>
  )
}

function ErrorAlert({ message, action }: { message: string; action?: ReactNode }) {
  return (
    <Alert variant="destructive">
      <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
      <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
        <span className="break-words">{message}</span>
        {action}
      </AlertDescription>
    </Alert>
  )
}

function Chips({ items, empty, mono }: { items: string[]; empty: string; mono?: boolean }) {
  if (items.length === 0) return <span className="text-13 text-muted-foreground">{empty}</span>
  return (
    <div className="flex flex-wrap gap-1.5">
      {items.map((x) => <Badge key={x} size="sm" variant="outline" className={cn(mono && 'font-mono')}>{x}</Badge>)}
    </div>
  )
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid gap-1 sm:grid-cols-[140px_1fr] sm:items-baseline sm:gap-4">
      <span className="text-xs text-muted-foreground">{label}</span>
      <div className="min-w-0 text-sm">{children}</div>
    </div>
  )
}

function DraftPreview({ draft, onDiscard, onApplied }: { draft: MaintenanceDraft; onDiscard: () => void; onApplied: () => void }) {
  const t = useT(maintenanceCopy)
  const p = draft.preview
  const [left, setLeft] = useState(() => secondsLeft(draft.expires_at))
  const [applying, setApplying] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!draft.confirm_token) return
    const id = setInterval(() => setLeft(secondsLeft(draft.expires_at)), 1000)
    return () => clearInterval(id)
  }, [draft])

  const confirmable = !!draft.confirm_token && left > 0

  async function apply() {
    if (!draft.confirm_token) return
    setApplying(true)
    setError(null)
    try {
      await applyMaintenance(draft.confirm_token)
      toast.success(t('okApplied'))
      onApplied()
    } catch (e) {
      setError(e instanceof Error && e.message ? e.message : t('errApply'))
    } finally {
      setApplying(false)
    }
  }

  const recurrence = t(`rec_${p.recurrence}` as MaintenanceKey)
  return (
    <section aria-label={t('secPreview')}>
      <Frame dense spacing="sm" className="flex w-full min-w-0 flex-col">
        <FrameHeader>
          <FrameTitle>{t('previewTitle')}</FrameTitle>
        </FrameHeader>
        <FramePanel className="flex flex-col gap-4 bg-card py-5 shadow-none!">
          <div className="flex items-center gap-2">
            <HugeiconsIcon icon={CalendarSetting01Icon} strokeWidth={2} className="size-4 text-muted-foreground" aria-hidden="true" />
            <span className="font-medium">{p.name}</span>
          </div>
          {draft.explanation && <p className="text-sm text-muted-foreground">{draft.explanation}</p>}
          {draft.warnings.map((w) => (
            <Alert key={w} variant="warning">
              <HugeiconsIcon icon={TriangleAlertIcon} strokeWidth={2} className="size-4" />
              <AlertDescription>{w}</AlertDescription>
            </Alert>
          ))}
          <div className="flex flex-col gap-3">
            <Row label={t('pvWindow')}><span className="font-mono text-13">{fmtWhen(p.start)} → {fmtWhen(p.end)}</span></Row>
            <Row label={t('pvDuration')}><span className="font-mono text-13">{fmtDuration(p.duration_minutes)}</span></Row>
            <Row label={t('pvRecurrence')}>
              {recurrence}
              {p.every && p.every > 1 ? ` · ${t('everyN', { n: p.every })}` : ''}
            </Row>
            {p.recurrence !== 'once' && <Row label={t('pvUntil')}><span className="font-mono text-13">{fmtWhen(p.active_till)}</span></Row>}
            <Row label={t('pvCollect')}>
              <span data-state={p.data_collection ? 'on' : 'off'}>{p.data_collection ? t('collectYes') : t('collectNo')}</span>
            </Row>
            <Row label={t('pvHosts', { n: p.hosts.length })}><Chips items={p.hosts} empty={t('none')} mono /></Row>
            <Row label={t('pvGroups', { n: p.groups.length })}><Chips items={p.groups} empty={t('none')} /></Row>
            {p.tags.length > 0 && <Row label={t('pvTags')}><Chips items={p.tags} empty={t('none')} mono /></Row>}
          </div>
          {!draft.confirm_token && <ErrorAlert message={t('notConfirmable')} />}
          {error && <ErrorAlert message={error} />}
        </FramePanel>
        {/* 预览本身就是确认步骤：按钮直接写入，不再弹第二个确认框；不采集数据的后果就放在按钮旁边。 */}
        <FrameFooter className="flex-row flex-wrap items-center gap-3">
          {!p.data_collection && (
            <p role="note" className="flex basis-full items-center gap-1.5 text-13 text-warning-foreground dark:text-warning">
              <HugeiconsIcon icon={TriangleAlertIcon} strokeWidth={2} className="size-4 shrink-0" aria-hidden="true" />
              {t('confirmNoData')}
            </p>
          )}
          <Button onClick={() => void apply()} disabled={!confirmable || applying}>
            <HugeiconsIcon icon={applying ? Loading03Icon : CheckmarkCircle02Icon} strokeWidth={2} className={cn('size-4', applying && 'animate-spin')} />
            {applying ? t('applying') : t('apply')}
          </Button>
          <Button variant="ghost" onClick={onDiscard}>{t('discard')}</Button>
          {draft.confirm_token && (
            <span className={cn('font-mono text-12', left > 0 ? 'text-muted-foreground' : 'text-destructive')} role="status">
              {left > 0 ? t('expiresIn', { s: left }) : t('expired')}
            </span>
          )}
        </FrameFooter>
      </Frame>
    </section>
  )
}

function MaintenanceList({ index, reloadKey, canCancel }: { index: string; reloadKey: number; canCancel: boolean }) {
  const t = useT(maintenanceCopy)
  const [items, setItems] = useState<MaintenanceItem[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  // 启用了主机组白名单时后端不列全部组（group_required_by_whitelist）：那不是错误，
  // 是「先选一个主机组」，按空态说。
  const [needGroup, setNeedGroup] = useState(false)
  const [tick, setTick] = useState(0)
  const [cancelling, setCancelling] = useState<MaintenanceItem | null>(null)
  const [busy, setBusy] = useState(false)

  async function cancel() {
    if (!cancelling) return
    setBusy(true)
    try {
      await cancelMaintenance(cancelling.maintenanceid)
      toast.success(t('okCancelled'))
      setCancelling(null)
      setTick((n) => n + 1)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e))
      setCancelling(null)
    } finally {
      setBusy(false)
    }
  }
  const scope = index.trim()

  const load = useCallback(async (signal: { alive: boolean }) => {
    setError(null)
    setNeedGroup(false)
    try {
      const r = await listMaintenances(scope || undefined)
      if (signal.alive) setItems(r.maintenances)
    } catch (e) {
      if (!signal.alive) return
      setItems([])
      const code = ((e as ApiError).body as { code?: unknown } | undefined)?.code
      if (!scope && code === 'group_required_by_whitelist') setNeedGroup(true)
      else setError(e instanceof Error ? e.message : String(e))
    }
  }, [scope])

  useEffect(() => {
    const signal = { alive: true }
     
    setItems(null)
    const id = setTimeout(() => void load(signal), 400) // 主机组是边打边改的，等停手再拉
    return () => { signal.alive = false; clearTimeout(id) }
  }, [load, reloadKey, tick])

  return (
    <section aria-label={t('secList')}>
      <Frame dense spacing="sm" className="w-full min-w-0">
        <FrameHeader>
          <FrameTitle>{t('listTitle')}</FrameTitle>
          <FrameDescription className="text-xs">
            {items && !needGroup ? t('listDesc', { n: items.length }) : ' '}
            {scope ? ` · ${t('listScopeHint')}` : ''}
          </FrameDescription>
        </FrameHeader>
        <FramePanel className="bg-card p-0! shadow-none!">
          {needGroup ? (
            <Empty>
              <EmptyHeader>
                <EmptyMedia variant="icon"><HugeiconsIcon icon={CalendarSetting01Icon} strokeWidth={2} /></EmptyMedia>
                <EmptyTitle>{t('listPickGroupTitle')}</EmptyTitle>
                <EmptyDescription>{t('listPickGroupDesc')}</EmptyDescription>
              </EmptyHeader>
            </Empty>
          ) : error ? (
            <div className="p-4">
              <ErrorAlert message={error} action={<Button size="xs" variant="outline" onClick={() => setTick((n) => n + 1)}>{t('retry')}</Button>} />
            </div>
          ) : items === null ? (
            <div className="flex flex-col gap-3 p-4">
              {[0, 1, 2].map((i) => <Skeleton key={i} className="h-8 w-full" />)}
            </div>
          ) : items.length === 0 ? (
            <Empty>
              <EmptyHeader>
                <EmptyMedia variant="icon"><HugeiconsIcon icon={CalendarSetting01Icon} strokeWidth={2} /></EmptyMedia>
                <EmptyTitle>{t('listEmptyTitle')}</EmptyTitle>
                <EmptyDescription>{t('listEmptyDesc')}</EmptyDescription>
              </EmptyHeader>
            </Empty>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="ps-(--frame-panel-header-px)">{t('colName')}</TableHead>
                  <TableHead>{t('colStatus')}</TableHead>
                  <TableHead>{t('colWindow')}</TableHead>
                  <TableHead>{t('colTargets')}</TableHead>
                  <TableHead className={cn(!canCancel && 'pe-(--frame-panel-header-px)')}>{t('colCollect')}</TableHead>
                  {canCancel && <TableHead className="pe-(--frame-panel-header-px) text-end">{t('colActions')}</TableHead>}
                </TableRow>
              </TableHeader>
              <TableBody>
                {items.map((m) => (
                  <TableRow key={m.maintenanceid}>
                    <TableCell className="max-w-[280px] ps-(--frame-panel-header-px)">
                      <div className="truncate font-medium" title={m.name}>{m.name}</div>
                      {m.description && <div className="truncate text-xs text-muted-foreground" title={m.description}>{m.description}</div>}
                      {m.tags.length > 0 && <div className="truncate font-mono text-11 text-muted-foreground">{m.tags.map(tagText).join(' · ')}</div>}
                    </TableCell>
                    <TableCell>
                      <Badge size="sm" variant={m.status === 'active' ? 'warning-light' : 'info-light'}>
                        {m.status === 'active' ? t('stActive') : t('stUpcoming')}
                      </Badge>
                    </TableCell>
                    <TableCell className="whitespace-nowrap font-mono text-12">{fmtWhen(m.active_since)} → {fmtWhen(m.active_till)}</TableCell>
                    <TableCell className="max-w-[320px]">
                      <div className="truncate text-13" title={[...m.hosts, ...m.groups].join(', ')}>
                        {[...m.hosts, ...m.groups].join(', ') || '—'}
                      </div>
                    </TableCell>
                    <TableCell className={cn('text-13', !canCancel && 'pe-(--frame-panel-header-px)')}>{m.data_collection ? t('collectYes') : t('collectNo')}</TableCell>
                    {canCancel && (
                      <TableCell className="pe-(--frame-panel-header-px) text-end">
                        {/* 只有本产品建的维护能在这里取消；别人在 Zabbix 里建的不给按钮（后端也会拒）。 */}
                        {m.managed && (
                          <Button size="xs" variant="outline" onClick={() => setCancelling(m)} aria-label={`${t('cancel')}: ${m.name}`}>
                            {t('cancel')}
                          </Button>
                        )}
                      </TableCell>
                    )}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </FramePanel>
      </Frame>

      <AlertDialog open={!!cancelling} onOpenChange={(v) => !busy && !v && setCancelling(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('cancelTitle')}</AlertDialogTitle>
            <AlertDialogDescription>
              {cancelling && t('cancelBody', { name: cancelling.name, start: fmtWhen(cancelling.active_since), end: fmtWhen(cancelling.active_till) })}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={busy}>{t('keep')}</AlertDialogCancel>
            <AlertDialogAction variant="destructive" onClick={() => void cancel()} disabled={busy}>
              {busy && <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-4 animate-spin" />}
              {busy ? t('cancelling') : t('cancelOk')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </section>
  )
}
