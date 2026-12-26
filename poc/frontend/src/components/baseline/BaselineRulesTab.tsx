// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useState, type ReactNode } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { AlertCircleIcon, Delete02Icon, PencilIcon, PlusSignIcon } from '@hugeicons/core-free-icons'

import { GatedButton } from '@/components/gated-button'
import type { ApiError } from '@/lib/api'
import { baselineApi, ruleTitle, type BaselineApplies, type BaselineRule } from '@/lib/api/baseline'
import { useLang, useT } from '@/lib/i18n'
import { SEVERITY_ORDER, severityLabel } from '@/lib/severity'
import { cn } from '@/lib/utils'
import { baselineCopy, type BaselineKey } from '@/locales/baseline'
import { commonCopy } from '@/locales/common'
import { AdvancedSection } from '@/components/shared/advanced-section'
import { BlockError, BlockLoading } from '@/components/shared/block-states'
import { Frame, FramePanel } from '@/components/reui/frame'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select as UiSelect, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'
import { defaultParams, parseParams } from './ruleDraft'

/*
 * 规则库。这里的规则不是查询语句，而是「选一个内置检查 + 调
 * 它的参数」（backend/baseline/rules.py 的 CHECKS），后端 validate_rule 严格校验。
 * 增删改是管理员动作；非管理员看得到规则，按钮灰掉并说明原因。
 */

const APPLIES: BaselineApplies[] = ['all', 'network', 'server']
const APPLIES_LABEL: Record<BaselineApplies, BaselineKey> = {
  all: 'classAll',
  network: 'classNetwork',
  server: 'classServer',
}

export function BaselineRulesTab() {
  const t = useT(baselineCopy)
  const c = useT(commonCopy)
  const lang = useLang()
  const [rules, setRules] = useState<BaselineRule[]>([])
  const [checks, setChecks] = useState<string[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [editing, setEditing] = useState<{ rule: BaselineRule | null } | null>(null)
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null)
  const [q, setQ] = useState('')

  async function load() {
    setLoading(true)
    setError(null)
    try {
      const r = await baselineApi.rules()
      setRules(r.rules)
      setChecks(r.checks)
    } catch (e) {
      setError((e as ApiError).message || t('errLoadRules'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  async function handleDelete(ruleId: string) {
    setError(null)
    try {
      await baselineApi.deleteRule(ruleId)
      setConfirmDelete(null)
      await load()
    } catch (e) {
      setError((e as ApiError).message || t('errDelete'))
    }
  }

  const needle = q.trim().toLowerCase()
  const shown = needle
    ? rules.filter((r) => `${r.rule_id} ${r.title} ${r.title_en ?? ''} ${r.category} ${r.check}`.toLowerCase().includes(needle))
    : rules

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 flex-wrap items-center gap-3">
          <span className="shrink-0 text-xs text-muted-foreground">
            {needle
              ? t('rulesCountFiltered', { shown: shown.length, total: rules.length })
              : t('rulesCountAll', { n: rules.length })}
          </span>
          <Input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder={t('rulesFilterPlaceholder')}
            aria-label={t('rulesFilterAria')}
            className="h-8 w-64 max-w-full"
          />
        </div>
        <GatedButton gate="config.manage" size="sm" onClick={() => setEditing({ rule: null })} disabled={checks.length === 0}>
          <HugeiconsIcon icon={PlusSignIcon} strokeWidth={2} className="size-4" aria-hidden="true" /> {t('newRule')}
        </GatedButton>
      </div>

      {error && <BlockError message={error} className="mb-4" onRetry={() => void load()} />}

      {loading ? (
        <BlockLoading />
      ) : (
        <Frame dense spacing="sm" className="overflow-hidden">
          <FramePanel className="p-0 shadow-none">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-border text-xs text-muted-foreground">
                  <tr>
                    <th scope="col" className="px-3 py-2 font-medium">{t('colRuleId')}</th>
                    <th scope="col" className="px-3 py-2 font-medium">{t('colTitle')}</th>
                    <th scope="col" className="px-3 py-2 font-medium">{t('colCategory')}</th>
                    <th scope="col" className="px-3 py-2 font-medium">{t('colCheck')}</th>
                    <th scope="col" className="px-3 py-2 font-medium">{t('colApplies')}</th>
                    <th scope="col" className="px-3 py-2 font-medium">{t('colSeverity')}</th>
                    <th scope="col" className="px-3 py-2 font-medium">{t('colEnabled')}</th>
                    <th scope="col" className="px-3 py-2 font-medium">{t('colSource')}</th>
                    <th scope="col" className="px-3 py-2 text-right font-medium">{t('colActions')}</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((rule) => (
                    <tr key={rule.rule_id} className="border-b border-border hover:bg-muted/50">
                      <td className="px-3 py-2 font-mono text-xs">{rule.rule_id}</td>
                      <td className="px-3 py-2">{ruleTitle(rule, lang)}</td>
                      <td className="px-3 py-2 text-xs text-muted-foreground">{rule.category}</td>
                      <td className="px-3 py-2 font-mono text-xs">{rule.check}</td>
                      <td className="px-3 py-2 text-xs text-muted-foreground">{t(APPLIES_LABEL[rule.applies_to] ?? 'classAll')}</td>
                      <td className="px-3 py-2 text-xs">{severityLabel(rule.severity)}</td>
                      <td className="px-3 py-2">
                        <span
                          className={cn(
                            'rounded-full px-2 py-0.5 text-xs font-medium',
                            rule.enabled === false ? 'bg-secondary text-muted-foreground' : 'bg-success/12 text-success',
                          )}
                        >
                          {rule.enabled === false ? t('ruleDisabled') : t('ruleEnabled')}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-xs text-muted-foreground">
                        {rule.builtin ? t('srcBuiltin') : t('srcCustom')}
                      </td>
                      <td className="px-3 py-2">
                        <div className="flex items-center justify-end gap-1">
                          <GatedButton gate="config.manage" variant="ghost" size="sm" aria-label={`${c('edit')} ${ruleTitle(rule, lang)}`} onClick={() => setEditing({ rule })}>
                            <HugeiconsIcon icon={PencilIcon} strokeWidth={2} className="size-3.5" aria-hidden="true" /> {c('edit')}
                          </GatedButton>
                          {confirmDelete === rule.rule_id ? (
                            <Button variant="destructive" size="sm" aria-label={`${t('confirmDelete')} ${ruleTitle(rule, lang)}`} onClick={() => void handleDelete(rule.rule_id)}>
                              {t('confirmDelete')}
                            </Button>
                          ) : (
                            <GatedButton gate="config.manage" variant="ghost" size="sm" aria-label={`${c('delete')} ${ruleTitle(rule, lang)}`} onClick={() => setConfirmDelete(rule.rule_id)}>
                              <HugeiconsIcon icon={Delete02Icon} strokeWidth={2} className="size-3.5" aria-hidden="true" /> {c('delete')}
                            </GatedButton>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                  {shown.length === 0 && (
                    <tr>
                      <td colSpan={9} className="px-3 py-10 text-center text-sm text-muted-foreground">
                        {t('rulesEmpty')}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </FramePanel>
        </Frame>
      )}

      {editing && (
        <RuleEditorDialog
          initial={editing.rule}
          checks={checks}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null)
            void load()
          }}
        />
      )}
    </div>
  )
}

function RuleEditorDialog({
  initial,
  checks,
  onClose,
  onSaved,
}: {
  initial: BaselineRule | null
  checks: string[]
  onClose: () => void
  onSaved: () => void
}) {
  const t = useT(baselineCopy)
  const c = useT(commonCopy)
  const creating = initial == null
  const firstCheck = initial?.check ?? checks[0] ?? 'item_present'
  const [ruleId, setRuleId] = useState(initial?.rule_id ?? '')
  const [title, setTitle] = useState(initial?.title ?? '')
  const [category, setCategory] = useState(initial?.category ?? 'custom')
  const [check, setCheck] = useState(firstCheck)
  const [applies, setApplies] = useState<BaselineApplies>(initial?.applies_to ?? 'all')
  const [severity, setSeverity] = useState(initial?.severity ?? 'medium')
  const [params, setParams] = useState(() =>
    JSON.stringify(initial?.params ?? defaultParams(firstCheck), null, 2),
  )
  const [remediation, setRemediation] = useState(initial?.remediation ?? '')
  const [enabled, setEnabled] = useState(initial?.enabled !== false)
  const [err, setErr] = useState<string | null>(null)
  const [paramsInvalid, setParamsInvalid] = useState(false)
  // 编辑已有规则多半是来调参数的，直接展开；新建时参数已按检查项填好默认值。
  const [advOpen, setAdvOpen] = useState(!creating)
  const [saving, setSaving] = useState(false)

  async function handleSave() {
    setErr(null)
    setParamsInvalid(false)
    if (!ruleId.trim()) return setErr(t('errRuleIdRequired'))
    if (!title.trim()) return setErr(t('errTitleRequired'))
    const parsed = parseParams(params)
    if (!parsed) {
      // 参数在收起的「高级」里：展开并把焦点放过去，不然用户看得到错、找不到改哪。
      setAdvOpen(true)
      setParamsInvalid(true)
      requestAnimationFrame(() => document.getElementById('bl-rule-params')?.focus())
      return setErr(t('errParamsJson'))
    }
    setSaving(true)
    try {
      await baselineApi.upsertRule({
        rule_id: ruleId.trim(),
        title: title.trim(),
        category: category.trim() || 'custom',
        check,
        params: parsed,
        severity,
        applies_to: applies,
        remediation,
        enabled,
      })
      onSaved()
    } catch (e) {
      // 后端 400 是权威：它会说哪个参数不对。
      setErr((e as ApiError).message || t('errSave'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="flex max-h-[86vh] flex-col gap-0 overflow-hidden p-0 sm:max-w-[680px]">
        <DialogHeader className="border-b px-6 pt-5 pb-4">
          <DialogTitle>{creating ? t('dlgCreateRule') : t('dlgEditRule')}</DialogTitle>
        </DialogHeader>
        <div className="min-h-0 flex-1 space-y-4 overflow-auto px-6 py-5">
          <Field label={t('fieldRuleId')} htmlFor="bl-rule-id">
            <Input
              id="bl-rule-id"
              value={ruleId}
              onChange={(e) => setRuleId(e.target.value)}
              placeholder="BL-CUSTOM-001"
              className="font-mono text-12"
              disabled={!creating}
            />
          </Field>
          <Field label={t('fieldTitle')} htmlFor="bl-rule-title">
            <Input id="bl-rule-title" value={title} onChange={(e) => setTitle(e.target.value)} />
          </Field>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label={t('fieldCheck')}>
              <Select
                value={check}
                options={checks.map((k) => [k, k])}
                ariaLabel={t('fieldCheck')}
                onChange={(v) => {
                  setCheck(v)
                  if (creating) setParams(JSON.stringify(defaultParams(v), null, 2))
                }}
              />
            </Field>
            <Field label={t('fieldApplies')}>
              <Select
                value={applies}
                options={APPLIES.map((a) => [a, t(APPLIES_LABEL[a])])}
                ariaLabel={t('fieldApplies')}
                onChange={(v) => setApplies(v as BaselineApplies)}
              />
            </Field>
            <Field label={t('colSeverity')}>
              <Select
                value={severity}
                options={SEVERITY_ORDER.map((s) => [s, severityLabel(s)])}
                ariaLabel={t('colSeverity')}
                onChange={setSeverity}
              />
            </Field>
          </div>
          <AdvancedSection open={advOpen} onOpenChange={setAdvOpen} testId="bl-rule-advanced">
            <Field label={t('colCategory')} htmlFor="bl-rule-category">
              <Input id="bl-rule-category" value={category} onChange={(e) => setCategory(e.target.value)} />
            </Field>
            <Field label={t('fieldParams')} htmlFor="bl-rule-params">
              <Textarea
                id="bl-rule-params"
                aria-invalid={paramsInvalid || undefined}
                value={params}
                onChange={(e) => setParams(e.target.value)}
                spellCheck={false}
                className="min-h-[110px] font-mono text-12"
              />
            </Field>
            <Field label={t('fieldRemediationTpl')} htmlFor="bl-rule-remediation">
              <Textarea
                id="bl-rule-remediation"
                value={remediation}
                onChange={(e) => setRemediation(e.target.value)}
                className="min-h-[70px]"
              />
            </Field>
          </AdvancedSection>
          <div className="flex items-center gap-2 text-sm text-foreground">
            <Checkbox id="bl-rule-enabled" checked={enabled} onCheckedChange={(v) => setEnabled(Boolean(v))} />
            <Label htmlFor="bl-rule-enabled">{t('enableThisRule')}</Label>
          </div>
          {err && (
            <div role="alert" className="flex items-start gap-2 rounded-md bg-destructive/10 px-3 py-2">
              <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="mt-0.5 size-3.5 shrink-0 text-destructive" aria-hidden="true" />
              <span className="text-xs text-destructive">{err}</span>
            </div>
          )}
        </div>
        <DialogFooter className="mx-0 mb-0 px-6 py-4">
          <Button variant="outline" onClick={onClose} disabled={saving}>{c('cancel')}</Button>
          <Button onClick={() => void handleSave()} disabled={saving}>
            {saving ? `${c('saving')}…` : c('save')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function Field({ label, htmlFor, children }: { label: string; htmlFor?: string; children: ReactNode }) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={htmlFor} className="text-xs text-muted-foreground">{label}</Label>
      {children}
    </div>
  )
}

function Select({
  value,
  options,
  ariaLabel,
  onChange,
}: {
  value: string
  options: readonly (readonly [string, string])[]
  ariaLabel: string
  onChange: (v: string) => void
}) {
  const labels = Object.fromEntries(options)
  return (
    <UiSelect value={value} onValueChange={(v) => onChange(String(v ?? value))}>
      <SelectTrigger className="w-full" aria-label={ariaLabel}>
        <SelectValue>{(v) => labels[String(v)] ?? String(v)}</SelectValue>
      </SelectTrigger>
      <SelectContent>
        {options.map(([v, l]) => (
          <SelectItem key={v} value={v}>{l}</SelectItem>
        ))}
      </SelectContent>
    </UiSelect>
  )
}
