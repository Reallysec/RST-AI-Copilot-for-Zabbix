// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  AlertCircleIcon, ArrowLeft01Icon, ArrowRight01Icon, Delete02Icon, Download01Icon,
  Loading03Icon, Search01Icon,
} from '@hugeicons/core-free-icons'
import { toast } from 'sonner'

import { GatedButton } from '@/components/gated-button'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import { Frame, FrameDescription, FrameFooter, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Empty, EmptyDescription, EmptyHeader } from '@/components/ui/empty'
import { InputGroup, InputGroupAddon, InputGroupInput } from '@/components/ui/input-group'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { api } from '@/lib/api'
import { confirmDialog } from '@/lib/confirm'
import { useT } from '@/lib/i18n'
import { timeAgo, toMs } from '@/lib/timeAgo'
import { aiSettingsCopy } from '@/locales/aiSettings'

/*
 * 反馈 tab（仅管理员）—— 原来的 /feedback 独立页（FailedCasesPage）。按 §0 决策
 * 并进 AI 配置页：用户点「不对」的查询落在 eval/failed_cases.yaml，这里是复核队列，
 * 也是改提示词时的回归评测集。
 *
 * 搜索和筛选都在服务端做（覆盖全量而不是当前这一页）；导出拉的是筛选后的全量。
 */

type Case = Awaited<ReturnType<typeof api.failedCases>>['cases'][number]
type Filter = 'all' | 'with-suggested' | 'comment-only'

const PAGE_SIZE = 20

export function FeedbackTab() {
  const t = useT(aiSettingsCopy)
  const [cases, setCases] = useState<Case[]>([])
  const [total, setTotal] = useState(0)
  const [offset, setOffset] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [filter, setFilter] = useState<Filter>('all')
  const [search, setSearch] = useState('')

  const load = useCallback(async (nextOffset: number, q: string, f: Filter) => {
    setLoading(true)
    setError(null)
    try {
      const r = await api.failedCases({ limit: PAGE_SIZE, offset: nextOffset, q, filter: f })
      setCases(r.cases)
      setTotal(r.total)
      setOffset(nextOffset)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    const h = setTimeout(() => void load(0, search, filter), 250)
    return () => clearTimeout(h)
  }, [load, search, filter])

  async function onDelete(id: string | undefined) {
    if (!id || !(await confirmDialog({ message: t('fbDeleteConfirm'), danger: true }))) return
    try {
      const r = await api.failedCaseDelete(id)
      toast.success(t('fbDeleted'))
      // `remaining` 是全量剩余；筛选 / 搜索时页数按筛选后的条数算（删掉的这条
      // 就在当前列表里，所以是 total - 1），否则会翻到「第 2/1 页」的空页。
      const left = filter !== 'all' || search.trim() !== '' ? Math.max(0, total - 1) : r.remaining
      const last = Math.max(0, Math.floor((left - 1) / PAGE_SIZE) * PAGE_SIZE)
      await load(Math.min(offset, last), search, filter)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
  }

  async function onExport() {
    try {
      const r = await api.failedCases({ limit: 0, q: search, filter })
      const blob = new Blob([JSON.stringify(r.cases, null, 2)], { type: 'application/json' })
      const a = document.createElement('a')
      a.href = URL.createObjectURL(blob)
      a.download = `failed_cases_${new Date().toISOString().slice(0, 10)}.json`
      a.click()
      URL.revokeObjectURL(a.href)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
  }

  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const page = Math.floor(offset / PAGE_SIZE) + 1
  const filtered = filter !== 'all' || search.trim() !== ''

  return (
    <Frame dense className="w-full min-w-0">
      <FrameHeader className="flex-row flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-0.5">
          <FrameTitle className="flex items-center gap-2">
            {t('fbTitle')}
            <Badge size="sm" variant="secondary">{t('fbCount', { n: total })}</Badge>
          </FrameTitle>
          <FrameDescription className="text-xs text-pretty">{t('fbDesc')}</FrameDescription>
        </div>
        <Button variant="outline" size="sm" onClick={() => void onExport()} disabled={total === 0}>
          <HugeiconsIcon icon={Download01Icon} strokeWidth={2} className="size-3.5" aria-hidden />
          {t('fbExport')}
        </Button>
      </FrameHeader>

      <FramePanel className="p-0!">
        <div className="flex flex-wrap items-center gap-2 border-b px-4 py-3">
          <InputGroup className="w-full sm:w-72">
            <InputGroupAddon>
              <HugeiconsIcon icon={Search01Icon} strokeWidth={2} className="size-3.5" aria-hidden />
            </InputGroupAddon>
            <InputGroupInput
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t('fbSearch')}
              aria-label={t('fbSearch')}
            />
          </InputGroup>
          <ToggleGroup
            multiple={false}
            value={[filter]}
            onValueChange={(v) => v[0] && setFilter(v[0] as Filter)}
            variant="outline"
            size="sm"
            aria-label={t('fbFilterAria')}
          >
            <ToggleGroupItem value="all">{t('fbFilterAll')}</ToggleGroupItem>
            <ToggleGroupItem value="with-suggested">{t('fbFilterSuggested')}</ToggleGroupItem>
            <ToggleGroupItem value="comment-only">{t('fbFilterComment')}</ToggleGroupItem>
          </ToggleGroup>
          {loading && (
            <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-4 animate-spin text-muted-foreground" />
          )}
        </div>

        {error && (
          <div className="p-4">
            <Alert variant="destructive">
              <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          </div>
        )}

        {!loading && !error && cases.length === 0 ? (
          <Empty className="py-12">
            <EmptyHeader>
              <EmptyDescription>{filtered ? t('fbEmptyFiltered') : t('fbEmpty')}</EmptyDescription>
            </EmptyHeader>
          </Empty>
        ) : (
          <ul className="divide-y">
            {cases.map((c, i) => (
              <CaseRow key={c.id ?? `${offset}-${i}`} c={c} onDelete={() => void onDelete(c.id)} />
            ))}
          </ul>
        )}
      </FramePanel>

      {pages > 1 && (
        <FrameFooter className="flex-row items-center justify-end gap-2">
          <span className="text-xs text-muted-foreground tabular-nums">{t('fbPage', { page, pages })}</span>
          <Button
            variant="outline"
            size="icon-sm"
            aria-label={t('fbPrev')}
            disabled={loading || offset === 0}
            onClick={() => void load(Math.max(0, offset - PAGE_SIZE), search, filter)}
          >
            <HugeiconsIcon icon={ArrowLeft01Icon} strokeWidth={2} className="size-3.5" />
          </Button>
          <Button
            variant="outline"
            size="icon-sm"
            aria-label={t('fbNext')}
            disabled={loading || offset + PAGE_SIZE >= total}
            onClick={() => void load(offset + PAGE_SIZE, search, filter)}
          >
            <HugeiconsIcon icon={ArrowRight01Icon} strokeWidth={2} className="size-3.5" />
          </Button>
        </FrameFooter>
      )}
    </Frame>
  )
}

function CaseRow({ c, onDelete }: { c: Case; onDelete: () => void }) {
  const t = useT(aiSettingsCopy)
  const [open, setOpen] = useState(false)
  const ms = toMs(c.timestamp ?? null)
  const hasCall = !!c.dsl || !!c.suggested_dsl

  return (
    <li className="flex flex-col gap-2 px-4 py-3">
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1 space-y-1">
          <p className="text-sm font-medium break-words">
            {c.question || <span className="text-muted-foreground">{t('fbNoQuestion')}</span>}
          </p>
          <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
            {c.index && <Badge size="sm" variant="outline" className="font-mono">{c.index}</Badge>}
            {c.suggested_dsl && <Badge size="sm" variant="primary-light">{t('fbSuggested')}</Badge>}
            {c.dsl_was_edited && <Badge size="sm" variant="warning-light">{t('fbEdited')}</Badge>}
            {c.prompt_version && <span className="font-mono">{c.prompt_version}</span>}
            {ms != null && <span title={c.timestamp}>{timeAgo(ms)}</span>}
          </div>
          {c.comment && (
            <p className="text-sm text-muted-foreground">
              <span className="me-1.5 font-medium text-foreground">{t('fbComment')}</span>
              {c.comment}
            </p>
          )}
        </div>
        <GatedButton
          gate="config.manage"
          variant="ghost"
          size="icon-sm"
          className="text-muted-foreground hover:text-destructive"
          aria-label={t('fbDelete')}
          title={t('fbDelete')}
          onClick={onDelete}
          disabled={!c.id}
        >
          <HugeiconsIcon icon={Delete02Icon} strokeWidth={2} className="size-3.5" />
        </GatedButton>
      </div>

      {hasCall && (
        <Collapsible open={open} onOpenChange={setOpen}>
          <CollapsibleTrigger className="text-xs underline-offset-2 hover:underline">
            {open ? t('fbHideCall') : t('fbShowCall')}
          </CollapsibleTrigger>
          <CollapsibleContent className="mt-2 grid gap-2 @3xl:grid-cols-2">
            {c.dsl && <CallBlock title={t('fbGenerated')} value={c.dsl} />}
            {c.suggested_dsl && <CallBlock title={t('fbSuggested')} value={c.suggested_dsl} />}
          </CollapsibleContent>
        </Collapsible>
      )}
    </li>
  )
}

function CallBlock({ title, value }: { title: string; value: Record<string, unknown> }) {
  return (
    <div className="min-w-0 space-y-1">
      <span className="text-xs font-medium text-muted-foreground">{title}</span>
      <pre className="max-h-64 overflow-auto rounded-md bg-muted/50 p-3 font-mono text-xs leading-[1.5]">
        {JSON.stringify(value, null, 2)}
      </pre>
    </div>
  )
}
