// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useId, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  AiBrain01Icon, AlertCircleIcon, ArrowDown01Icon, ArrowUp01Icon, CheckmarkCircle02Icon, Delete02Icon,
  Loading03Icon, PlugSocketIcon, PlusIcon, RefreshCwIcon, SquareLock02Icon,
} from '@hugeicons/core-free-icons'
import { toast } from 'sonner'

import { GateNotice, GatedButton } from '@/components/gated-button'
import { cn } from '@/lib/utils'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import { Frame, FrameFooter, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { IconTile } from '@/components/reui/icon-tile'
import { Button } from '@/components/ui/button'
import { Field, FieldDescription, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { InputGroup, InputGroupAddon, InputGroupInput, InputGroupText } from '@/components/ui/input-group'
import { AdvancedSection } from '@/components/shared/advanced-section'
import {
  Item, ItemActions, ItemContent, ItemDescription, ItemMedia, ItemTitle,
} from '@/components/ui/item'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { useT, translate } from '@/lib/i18n'
import { aiSettingsCopy, type AiSettingsKey } from '@/locales/aiSettings'
import { commonCopy } from '@/locales/common'
import { HintTip } from '@/components/hint-tip'
import { adminApi } from '@/lib/api/admin'
import { confirmDialog } from '@/lib/confirm'
import { providerHealth } from '@/hooks/useAiOpsData'
import { openUpgrade, useEntitlements } from '@/lib/entitlements'
import { apiErrorMessage } from '@/locales/errors'

/*
 * 模型路由 —— 一列 provider，按顺序故障转移。
 *
 * 一行一个端点 + 健康状态 + 开关：
 * 每个 provider 收成一行 `Item`，行上只放身份（id）、状态和开关，展开才是编辑表单。
 * 原来七个字段是七个常驻的裸 `<input>`，四个 provider 就是二十八个输入框铺满一屏，
 * 谁在跑、谁挂了要从一个 2px 的色点上读。
 *
 * 顶上那排指标卡搬到了 `AiOpsOverview`，
 * 这张卡只管「一列可编辑的 provider」。
 */

interface DraftProvider {
  /** 只在前端用的稳定行 key：行可以上下移动，按下标当 key 会让展开状态、测试结果跟错行。 */
  key: number
  id: string
  model: string
  base_url: string
  enabled: boolean
  tags: string
  timeout_s: number
  reasoning: string  // auto | off | low | high
  ca_bundle: string  // PEM path on the gateway host; empty = system roots
  tls_verify: boolean
  api_key: string  // empty = keep existing
  api_key_last4?: string
  consec_failures?: number
  total_calls?: number
  last_ok_at?: number | string | null
  last_error?: string | null
  // Marks new rows that need a real api_key on save.
  is_new?: boolean
  // 从哪个预设加的：只影响占位提示，不落盘。
  preset?: 'rst-fabric'
}

let rowSeq = 0
const nextRowKey = () => ++rowSeq

const DEFAULT_TIMEOUT_S = 30

/** 高级里有任何一项不是默认值就默认展开，免得用户看不到自己改过的东西。 */
function hasAdvancedValues(d: DraftProvider): boolean {
  return d.tags.trim() !== '' || d.timeout_s !== DEFAULT_TIMEOUT_S || d.reasoning !== 'auto'
    || d.ca_bundle.trim() !== '' || !d.tls_verify
}

/** RST AI Fabric 预设：内网 vLLM 前面的 OpenAI 兼容网关（地址形如 http://<host>:8080/v1）。 */
function fabricDraft(existing: DraftProvider[]): DraftProvider {
  const ids = new Set(existing.map((d) => d.id))
  let id = 'rst-fabric'
  for (let n = 2; ids.has(id); n++) id = `rst-fabric-${n}`
  return {
    key: nextRowKey(),
    id,
    model: '',
    base_url: '',
    enabled: true,
    tags: 'primary,airgapped',
    timeout_s: 180,
    reasoning: 'auto',
    ca_bundle: '',
    tls_verify: true,
    api_key: '',
    is_new: true,
    preset: 'rst-fabric',
  }
}

function hasKey(d: DraftProvider): boolean {
  return d.api_key.trim() !== '' || !!d.api_key_last4
}

function isFailing(d: DraftProvider): boolean {
  return (d.consec_failures ?? 0) >= 1
}

/** `onChanged`：保存 / 重载成功之后调 —— 页面上的指标卡和故障转移链读的是另一份数据，得跟着重拉。 */
export function ProvidersCard({ onChanged }: { onChanged?: () => void } = {}) {
  const t = useT(aiSettingsCopy)
  const [drafts, setDrafts] = useState<DraftProvider[] | null>(null)
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // 展开的是哪几行（按行 key）。新加的行默认展开 —— 它一个字段都没填。
  const [openRows, setOpenRows] = useState<Set<number>>(new Set())
  // 无 llm_failover（企业版）：只用第一个已启用的，其余已启用的行标锁（backend/llm_router.py）。
  const canFailover = useEntitlements().can('llm_failover')

  async function load() {
    setLoading(true)
    setError(null)
    try {
      const r = await adminApi.llmProviders()
      setDrafts(
        r.providers.map((p) => ({
          key: nextRowKey(),
          id: p.id,
          model: p.model,
          base_url: p.base_url,
          enabled: p.enabled,
          tags: (p.tags || []).join(','),
          timeout_s: p.timeout_s ?? DEFAULT_TIMEOUT_S,
          reasoning: p.reasoning || 'auto',
          ca_bundle: p.ca_bundle || '',
          tls_verify: p.tls_verify !== false,
          api_key: '',
          api_key_last4: p.api_key_last4,
          consec_failures: p.consec_failures,
          total_calls: p.total_calls,
          last_ok_at: p.last_ok_at,
          last_error: p.last_error,
        })),
      )
      setOpenRows(new Set())
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }

  async function reload() {
    setLoading(true)
    setError(null)
    try {
      await adminApi.llmReload()
      await load()
      onChanged?.()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }

  async function onSave() {
    if (!drafts) return
    setSaving(true)
    setError(null)
    try {
      const payload = drafts.map((d) => ({
        id: d.id.trim(),
        base_url: d.base_url.trim(),
        api_key: d.api_key,  // empty preserved by backend if existing
        model: d.model.trim(),
        enabled: d.enabled,
        tags: d.tags.split(',').map((t) => t.trim()).filter(Boolean),
        timeout_s: Number(d.timeout_s) || DEFAULT_TIMEOUT_S,
        reasoning: d.reasoning || 'auto',
        ca_bundle: d.ca_bundle.trim(),
        tls_verify: d.tls_verify,
      }))
      await adminApi.llmProvidersSave({ providers: payload })
      toast.success(t('prSaved'))
      await load()
      onChanged?.()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setSaving(false)
    }
  }

  function patch(idx: number, partial: Partial<DraftProvider>) {
    setDrafts((prev) => (prev ? prev.map((d, i) => (i === idx ? { ...d, ...partial } : d)) : prev))
  }

  function addProvider(preset?: 'rst-fabric') {
    const next: DraftProvider = preset === 'rst-fabric' ? fabricDraft(drafts ?? []) : {
      key: nextRowKey(),
      id: '',
      model: '',
      base_url: '',
      enabled: true,
      tags: '',
      timeout_s: DEFAULT_TIMEOUT_S,
      reasoning: 'auto',
      ca_bundle: '',
      tls_verify: true,
      api_key: '',
      is_new: true,
    }
    setDrafts([...(drafts ?? []), next])
    setOpenRows((prev) => new Set(prev).add(next.key))
  }

  /* 故障转移按列表顺序走，顺序随保存落盘（payload 就是这个数组）。 */
  function moveProvider(idx: number, delta: -1 | 1) {
    setDrafts((prev) => {
      if (!prev) return prev
      const to = idx + delta
      if (to < 0 || to >= prev.length) return prev
      const next = [...prev]
      ;[next[idx], next[to]] = [next[to], next[idx]]
      return next
    })
  }

  async function removeProvider(idx: number) {
    if (!drafts) return
    if (!(await confirmDialog({ message: t('prConfirmRemove'), danger: true }))) return
    setDrafts((prev) => (prev ? prev.filter((_, i) => i !== idx) : prev))
  }

  function toggleRow(key: number) {
    setOpenRows((prev) => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial load on mount
    load()
  }, [])

  return (
    <>
      <Frame dense className="w-full min-w-0">
        {/* `flex-wrap` 是承重的：标题列是唯一能伸缩的子项，不给 wrap 窄屏下会被压扁。 */}
        <FrameHeader className="flex-row flex-wrap items-center justify-between gap-3 pb-[calc(var(--frame-panel-header-py)+2px)]">
          <FrameTitle className="flex items-center gap-1.5 text-balance">
            {t('prTitle')}
            <HintTip text={t('prDesc')} />
          </FrameTitle>
          <div className="flex shrink-0 items-center gap-3 pt-0.5">
            <GatedButton
              gate="config.manage"
              variant="ghost"
              size="sm"
              onClick={() => void reload()}
              disabled={loading || saving}
            >
              <HugeiconsIcon
                icon={RefreshCwIcon}
                strokeWidth={2}
                className={cn('size-3.5', loading && 'animate-spin')}
              />
              {t('prReload')}
            </GatedButton>
          </div>
        </FrameHeader>

        <FramePanel className="p-0">
          {/* 下面每一行都还能改（草稿是本地状态），但保存要管理员 —— 不在这儿
              说一句，非管理员会改完一圈才发现存不了。 */}
          <GateNotice gate="config.manage" className="px-4 pt-3" />
          {error && (
            <div className="p-4">
              <Alert variant="destructive">
                <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
                <AlertDescription>{error}</AlertDescription>
              </Alert>
            </div>
          )}

          {drafts && drafts.length === 0 && (
            <div className="p-4">
              <Alert variant="warning">
                <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
                <AlertDescription>
                  <p>
                    {t('prEmpty')}
                  </p>
                </AlertDescription>
              </Alert>
            </div>
          )}

          {drafts?.map((d, i) => (
            <ProviderRow
              key={d.key}
              draft={d}
              failoverLocked={!canFailover && d.enabled && drafts.findIndex((x) => x.enabled) !== i}
              open={openRows.has(d.key)}
              onToggleOpen={() => toggleRow(d.key)}
              onMoveUp={i > 0 ? () => moveProvider(i, -1) : undefined}
              onMoveDown={i < drafts.length - 1 ? () => moveProvider(i, 1) : undefined}
              onPatch={(partial) => patch(i, partial)}
              onRemove={() => void removeProvider(i)}
            />
          ))}
        </FramePanel>

        <FrameFooter className="flex-row flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1">
            <GatedButton gate="config.manage" variant="ghost" size="sm" onClick={() => addProvider()} disabled={saving}>
              <HugeiconsIcon icon={PlusIcon} strokeWidth={2} className="size-3.5" />
              {t('prAdd')}
            </GatedButton>
            <GatedButton gate="config.manage" variant="ghost" size="sm" onClick={() => addProvider('rst-fabric')} disabled={saving}>
              <HugeiconsIcon icon={PlusIcon} strokeWidth={2} className="size-3.5" />
              {t('prAddFabric')}
            </GatedButton>
          </div>
          <GatedButton gate="config.manage" className="rounded-full" size="sm" onClick={() => void onSave()} disabled={saving || !drafts}>
            <HugeiconsIcon
              icon={saving ? Loading03Icon : CheckmarkCircle02Icon}
              strokeWidth={2}
              className={cn('size-3.5', saving && 'animate-spin')}
            />
            {saving ? t('prSaving') : t('prSaveReload')}
          </GatedButton>
        </FrameFooter>
      </Frame>
    </>
  )
}

/* ---------------- 一行一个 provider ---------------- */

function statusBadge(d: DraftProvider) {
  const tr = (k: AiSettingsKey, v?: Record<string, string | number>) =>
    translate(aiSettingsCopy, k, v)
  if (d.is_new) return { variant: 'primary-light' as const, label: tr('prUnsaved') }
  if (!d.enabled) return { variant: 'secondary' as const, label: tr('prDisabled') }
  if (!hasKey(d)) return { variant: 'warning-light' as const, label: tr('prNoKey') }
  if (isFailing(d))
    return {
      variant: 'destructive-light' as const,
      label: tr('prFailing', { n: d.consec_failures ?? 0 }),
    }
  // 一次都没调用过：不知道通不通，别标「正常」。
  if (providerHealth(d) === 'untested') return { variant: 'secondary' as const, label: tr('prUntested') }
  return { variant: 'success-light' as const, label: tr('prOk') }
}

function ProviderRow({
  draft,
  failoverLocked,
  open,
  onToggleOpen,
  onMoveUp,
  onMoveDown,
  onPatch,
  onRemove,
}: {
  draft: DraftProvider
  failoverLocked: boolean
  open: boolean
  onToggleOpen: () => void
  /** 已在顶 / 底时不传，按钮禁用。 */
  onMoveUp?: () => void
  onMoveDown?: () => void
  onPatch: (partial: Partial<DraftProvider>) => void
  onRemove: () => void
}) {
  const t = useT(aiSettingsCopy)
  const status = statusBadge(draft)
  const name = draft.id || t('prThisProvider')

  // 行根自带 `@container`：行内的响应式按这张卡的宽度算，不按窗口。
  return (
    <div className="@container border-b border-border last:border-b-0">
      <Item variant="outline" className="border-0">
        <ItemMedia variant="icon" className="translate-y-0! self-center!">
          <IconTile variant="soft" size="default">
            <HugeiconsIcon icon={AiBrain01Icon} strokeWidth={2} aria-hidden="true" />
          </IconTile>
        </ItemMedia>

        <ItemContent className="min-w-0 gap-1">
          <ItemTitle className="min-w-0 gap-2">
            <span className="min-w-0 truncate font-mono">
              {draft.id || <span className="text-muted-foreground">{t('prUnnamed')}</span>}
            </span>
            <Badge size="sm" variant={status.variant}>{status.label}</Badge>
            {failoverLocked && (
              <Badge
                variant="outline"
                size="sm"
                data-testid="provider-failover-locked"
                render={<button type="button" onClick={() => openUpgrade('llm_failover')} />}
                className="cursor-pointer gap-1"
                title={t('chainDescSingle', { n: 2 })}
              >
                <HugeiconsIcon icon={SquareLock02Icon} strokeWidth={2} aria-hidden="true" />
                {t('chainStandby')} · {t('chainLocked')}
              </Badge>
            )}
          </ItemTitle>
          <ItemDescription className="min-w-0 truncate font-mono text-xs">
            {draft.model || t('prNoModel')} · {draft.base_url || t('prNoBaseUrl')}
          </ItemDescription>
        </ItemContent>

        <ItemActions className="gap-1 self-start @md:self-center">
          <Switch
            checked={draft.enabled}
            onCheckedChange={(v) => onPatch({ enabled: v })}
            aria-label={t('prEnableAria', { name })}
          />
          <Button
            variant="ghost"
            size="icon-sm"
            title={t('prMoveUp')}
            aria-label={t('prMoveUpAria', { name })}
            disabled={!onMoveUp}
            onClick={onMoveUp}
          >
            <HugeiconsIcon icon={ArrowUp01Icon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
          </Button>
          <Button
            variant="ghost"
            size="icon-sm"
            title={t('prMoveDown')}
            aria-label={t('prMoveDownAria', { name })}
            disabled={!onMoveDown}
            onClick={onMoveDown}
          >
            <HugeiconsIcon icon={ArrowDown01Icon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
          </Button>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label={open ? t('prCollapse') : t('prExpand')}
            aria-expanded={open}
            onClick={onToggleOpen}
          >
            <HugeiconsIcon
              icon={ArrowDown01Icon}
              strokeWidth={2}
              className={cn('size-3.5 transition-transform', open && 'rotate-180')}
              aria-hidden="true"
            />
          </Button>
          <Button
            variant="ghost"
            size="icon-sm"
            className="text-muted-foreground hover:text-destructive"
            title={t('prRemove')}
            aria-label={t('prRemoveAria', { name })}
            onClick={onRemove}
          >
            <HugeiconsIcon icon={Delete02Icon} strokeWidth={2} className="size-3.5" />
          </Button>
        </ItemActions>
      </Item>

      {isFailing(draft) && draft.last_error && !open && (
        <p className="truncate px-4 pb-3 font-mono text-xs text-destructive">
          {draft.last_error}
        </p>
      )}

      {open && <ProviderEditor draft={draft} onPatch={onPatch} />}
    </div>
  )
}

type ProbeState =
  | { status: 'idle' | 'testing' }
  | { status: 'ok'; models: string[]; modelAvailable: boolean | null }
  | { status: 'err'; message: string; requestId?: string }

function ProviderEditor({
  draft,
  onPatch,
}: {
  draft: DraftProvider
  onPatch: (partial: Partial<DraftProvider>) => void
}) {
  const t = useT(aiSettingsCopy)
  const c = useT(commonCopy)
  // 两行新加的 provider id 都是空串，拿 id 拼 DOM id 会撞车。
  const uid = useId()
  const REASONING_LABEL: Record<string, string> = {
    auto: t('prReasoningAuto'), off: t('prReasoningOff'), low: t('prReasoningLow'), high: t('prReasoningHigh'),
  }
  const fabric = draft.preset === 'rst-fabric'
  const [test, setTest] = useState<ProbeState>({ status: 'idle' })

  async function runTest() {
    setTest({ status: 'testing' })
    try {
      const r = await adminApi.llmProviderTest({
        // 新行的 id 还没落盘：后端按 id 找已存 Key，拿临时 id 去找只会找错。
        id: draft.is_new ? '' : draft.id.trim(),
        base_url: draft.base_url.trim(),
        api_key: draft.api_key,
        model: draft.model.trim(),
        ca_bundle: draft.ca_bundle.trim(),
        tls_verify: draft.tls_verify,
        timeout_s: Number(draft.timeout_s) || 20,
      })
      if (r.ok) {
        setTest({ status: 'ok', models: r.models ?? [], modelAvailable: r.model_available ?? null })
      } else {
        setTest({
          status: 'err',
          message: apiErrorMessage({ detail: r.error, code: r.code, params: r.params }, t('emErrTest')),
          requestId: r.request_id || undefined,
        })
      }
    } catch (e) {
      setTest({ status: 'err', message: e instanceof Error ? e.message : String(e) })
    }
  }

  return (
    <div className="grid gap-4 bg-muted/30 px-4 pb-4 pt-1 @md:grid-cols-2">
      <Field>
        <FieldLabel htmlFor={`${uid}-id`}>Provider ID</FieldLabel>
        <Input
          id={`${uid}-id`}
          value={draft.id}
          onChange={(e) => onPatch({ id: e.target.value })}
          placeholder="ark-primary"
          // 已保存的行 ID 只读：后端按 ID 找已存的 Key，改了 ID 再保存会 400，
          // 界面却还写着「沿用 ****1234」。
          readOnly={!draft.is_new}
          className="font-mono text-xs read-only:bg-muted/50 read-only:text-muted-foreground"
        />
        {!draft.is_new && <FieldDescription>{t('prIdLocked')}</FieldDescription>}
      </Field>

      <Field className="@md:col-span-2">
        <FieldLabel htmlFor={`${uid}-url`}>Base URL</FieldLabel>
        <Input
          id={`${uid}-url`}
          value={draft.base_url}
          onChange={(e) => onPatch({ base_url: e.target.value })}
          placeholder={fabric ? t('prFabricUrlPlaceholder') : 'https://ark.cn-beijing.volces.com/api/v3'}
          className="font-mono text-xs"
        />
        {fabric && <FieldDescription>{t('prFabricUrlHint')}</FieldDescription>}
      </Field>

      <Field className="@md:col-span-2">
        <FieldLabel htmlFor={`${uid}-model`}>
          {t('prFieldModel')}
        </FieldLabel>
        <Input
          id={`${uid}-model`}
          value={draft.model}
          onChange={(e) => onPatch({ model: e.target.value })}
          placeholder={fabric ? t('prFabricModelPlaceholder') : t('prModelPlaceholder')}
          className="font-mono text-xs"
        />
        {test.status === 'ok' && test.models.length > 0 && (
          <Select
            value={test.models.includes(draft.model) ? draft.model : null}
            onValueChange={(v) => { if (v) onPatch({ model: String(v) }) }}
          >
            <SelectTrigger id={`${uid}-model-pick`} aria-label={t('prPickModel')} className="font-mono text-xs">
              <SelectValue>{(v) => (v ? String(v) : t('prPickModel'))}</SelectValue>
            </SelectTrigger>
            <SelectContent>
              {test.models.map((m) => (
                <SelectItem key={m} value={m} className="font-mono text-xs">{m}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
      </Field>

      <Field className="@md:col-span-2">
        <FieldLabel htmlFor={`${uid}-key`}>API Key</FieldLabel>
        <Input
          id={`${uid}-key`}
          type="password"
          value={draft.api_key}
          onChange={(e) => onPatch({ api_key: e.target.value })}
          placeholder={
            draft.is_new
              ? fabric ? t('prFabricKeyPlaceholder') : t('prKeyPasteNew')
              : draft.api_key_last4
                ? t('prKeyKeep', { last4: draft.api_key_last4 })
                : t('prKeyRequired')
          }
          className="font-mono text-xs"
        />
      </Field>

      {/* 标签 / 超时 / 推理 / 证书这些平时用不到，收进「高级」。 */}
      <div className="@md:col-span-2">
        <AdvancedSection defaultOpen={hasAdvancedValues(draft)}>
          <div className="grid gap-4 @md:grid-cols-2">
            <Field>
              <FieldLabel htmlFor={`${uid}-tags`}>{t('prFieldTags')}</FieldLabel>
              <Input
                id={`${uid}-tags`}
                value={draft.tags}
                onChange={(e) => onPatch({ tags: e.target.value })}
                placeholder={t('prTagsPlaceholder')}
                className="font-mono text-xs"
              />
            </Field>

            <Field>
              <FieldLabel htmlFor={`${uid}-timeout`}>{t('prFieldTimeout')}</FieldLabel>
              <InputGroup>
                <InputGroupInput
                  id={`${uid}-timeout`}
                  type="number"
                  min={1}
                  max={300}
                  value={draft.timeout_s}
                  onChange={(e) => onPatch({ timeout_s: Number(e.target.value) || DEFAULT_TIMEOUT_S })}
                  className="font-mono text-xs"
                />
                <InputGroupAddon align="inline-end">
                  <InputGroupText>{c('unitSec')}</InputGroupText>
                </InputGroupAddon>
              </InputGroup>
            </Field>

            <Field>
              <FieldLabel htmlFor={`${uid}-reasoning`} className="inline-flex items-center gap-1">
                {t('prFieldReasoning')}
                <HintTip text={t('prReasoningHint')} />
              </FieldLabel>
              <Select value={draft.reasoning} onValueChange={(v) => onPatch({ reasoning: v ?? 'auto' })}>
                <SelectTrigger id={`${uid}-reasoning`} aria-label={t('prFieldReasoning')}>
                  <SelectValue>{(v) => REASONING_LABEL[String(v)] ?? t('prReasoningAuto')}</SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="auto">{t('prReasoningAuto')}</SelectItem>
                  <SelectItem value="off">{t('prReasoningOff')}</SelectItem>
                  <SelectItem value="low">{t('prReasoningLow')}</SelectItem>
                  <SelectItem value="high">{t('prReasoningHigh')}</SelectItem>
                </SelectContent>
              </Select>
            </Field>

            <Field className="@md:col-span-2">
              <FieldLabel htmlFor={`${uid}-ca`}>{t('prFieldCaBundle')}</FieldLabel>
              <Input
                id={`${uid}-ca`}
                value={draft.ca_bundle}
                onChange={(e) => onPatch({ ca_bundle: e.target.value })}
                placeholder={t('prCaBundlePlaceholder')}
                disabled={!draft.tls_verify}
                className="font-mono text-xs"
              />
              <FieldDescription>{t('prCaBundleHint')}</FieldDescription>
            </Field>

            <div className="flex flex-col gap-2 @md:col-span-2">
              <label className="inline-flex items-center gap-2 text-sm">
                <Switch
                  checked={draft.tls_verify}
                  onCheckedChange={(v) => onPatch({ tls_verify: v })}
                  aria-label={t('prTlsVerify')}
                />
                {t('prTlsVerify')}
              </label>
              {!draft.tls_verify && (
                <Alert variant="warning">
                  <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
                  <AlertDescription>
                    <p>{t('prTlsSkipWarn')}</p>
                  </AlertDescription>
                </Alert>
              )}
            </div>
          </div>
        </AdvancedSection>
      </div>

      <div className="flex flex-col gap-2 @md:col-span-2">
        <div>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void runTest()}
            disabled={test.status === 'testing' || !draft.base_url.trim()}
          >
            <HugeiconsIcon
              icon={test.status === 'testing' ? Loading03Icon : PlugSocketIcon}
              strokeWidth={2}
              className={cn('size-3.5', test.status === 'testing' && 'animate-spin')}
            />
            {test.status === 'testing' ? t('prTesting') : t('prTest')}
          </Button>
        </div>
        {test.status === 'ok' && (
          <Alert variant={test.models.length === 0 || test.modelAvailable === false ? 'warning' : 'success'}>
            <HugeiconsIcon
              icon={test.models.length === 0 || test.modelAvailable === false ? AlertCircleIcon : CheckmarkCircle02Icon}
              strokeWidth={2}
              className="size-4"
            />
            <AlertDescription>
              <p>{test.models.length === 0 ? t('prTestOkNoModels') : t('prTestOk', { n: test.models.length })}</p>
              {test.modelAvailable === false && <p>{t('prTestModelMissing', { model: draft.model })}</p>}
            </AlertDescription>
          </Alert>
        )}
        {test.status === 'err' && (
          <Alert variant="destructive">
            <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
            <AlertDescription>
              <p>{test.message}</p>
              {test.requestId && <p className="font-mono text-xs">{t('prTestRequestId', { id: test.requestId })}</p>}
            </AlertDescription>
          </Alert>
        )}
      </div>

      {isFailing(draft) && draft.last_error && (
        <div className="@md:col-span-2">
          <Alert variant="destructive">
            <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
            <AlertDescription>
              <p>{t('prLastError', { err: draft.last_error })}</p>
            </AlertDescription>
          </Alert>
        </div>
      )}
    </div>
  )
}
