// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  AlertCircleIcon, CheckmarkCircle02Icon, Copy01Icon, InformationCircleIcon, Loading03Icon,
  PlugSocketIcon, UserMultipleIcon,
} from '@hugeicons/core-free-icons'

import { GatedButton } from '@/components/gated-button'
import { SettingField } from '@/components/shared/setting-field'
import { AdvancedSection } from '@/components/shared/advanced-section'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import { IconTile } from '@/components/reui/icon-tile'
import { SettingsCard } from '@/components/settings/settings-card'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Item, ItemActions, ItemContent, ItemDescription, ItemMedia, ItemTitle } from '@/components/ui/item'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { type ApiError } from '@/lib/api'
import { adminApi, type FeishuSettings, type UserRole } from '@/lib/api/admin'
import { useT } from '@/lib/i18n'
import { feishuCopy } from '@/locales/feishu'
import { ROLE_KEY, shellCopy } from '@/locales/shell'
import { commonCopy } from '@/locales/common'

/*
 * 飞书自建应用 —— 版式同 Zabbix 连接卡（状态行 + 字段行）。
 *
 * 和页面底部的保存条无关：这张卡自己存（POST /api/settings/feishu），因为 App Secret
 * 要加密落到 settings.yml 的 `feishu:` 段，不是 /api/settings 那张扁平键表里的东西。
 * App Secret 读不回来：留空 = 沿用已存的；换了 App ID 必须重填（后端同样会拒）。
 */

type Form = {
  app_id: string
  app_secret: string
  domain: 'feishu' | 'lark'
  login_enabled: boolean
  auto_provision: boolean
  default_role: UserRole
  tenant_key: string
  public_url: string
}

const ROLES: UserRole[] = ['viewer', 'analyst', 'auditor', 'admin']

function toForm(s: FeishuSettings): Form {
  return {
    app_id: s.app_id, app_secret: '', domain: s.domain, login_enabled: s.login_enabled,
    auto_provision: s.auto_provision, default_role: s.default_role, tenant_key: s.tenant_key,
    public_url: s.public_url,
  }
}

type Test = { phase: 'idle' } | { phase: 'testing' } | { phase: 'ok' } | { phase: 'failed'; error: string }

export function FeishuAppCard() {
  const t = useT(feishuCopy)
  const sh = useT(shellCopy)
  const c = useT(commonCopy)
  const [snap, setSnap] = useState<FeishuSettings | null>(null)
  const [form, setForm] = useState<Form | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [test, setTest] = useState<Test>({ phase: 'idle' })
  const [copied, setCopied] = useState(false)
  // 密钥框留空 = 沿用已存的（发 null），所以「清空」得是一个明确的动作：发 ''。
  const [clearSecret, setClearSecret] = useState(false)
  const secretOut = clearSecret ? '' : (form?.app_secret || null)

  async function load() {
    setLoadError(null)
    try {
      const s = await adminApi.feishuSettings()
      setSnap(s)
      setForm(toForm(s))
      setClearSecret(false)
    } catch (e) {
      setLoadError((e as ApiError).message || String(e))
    }
  }

  useEffect(() => {
    void load()
  }, [])

  const patch = (p: Partial<Form>) => {
    setForm((f) => (f ? { ...f, ...p } : f))
    setSaved(false)
    setTest({ phase: 'idle' })
  }

  async function runTest() {
    if (!form) return
    setTest({ phase: 'testing' })
    try {
      const r = await adminApi.feishuTest({ app_id: form.app_id.trim(), app_secret: secretOut })
      setTest(r.ok ? { phase: 'ok' } : { phase: 'failed', error: r.error || '' })
    } catch (e) {
      setTest({ phase: 'failed', error: (e as ApiError).message || String(e) })
    }
  }

  async function save() {
    if (!form) return
    setSaving(true)
    setSaveError(null)
    try {
      const s = await adminApi.feishuSave({ ...form, app_id: form.app_id.trim(), app_secret: secretOut })
      setSnap(s)
      setForm(toForm(s))
      setClearSecret(false)
      setSaved(true)
    } catch (e) {
      setSaveError((e as ApiError).message || String(e))
    } finally {
      setSaving(false)
    }
  }

  async function copyCallback() {
    if (!snap) return
    try {
      await navigator.clipboard.writeText(snap.callback_url)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1500)
    } catch {
      // 非 https 下没有剪贴板权限：地址就在输入框里，手动选中即可
    }
  }

  if (loadError) {
    return (
      <SettingsCard title={t('settingsTitle')}>
        <div className="flex flex-col gap-3 p-4">
          <Alert variant="destructive">
            <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
            <AlertDescription>{loadError}</AlertDescription>
          </Alert>
          <Button variant="outline" size="sm" className="self-start" onClick={() => void load()}>{c('retry')}</Button>
        </div>
      </SettingsCard>
    )
  }

  if (!snap || !form) {
    return (
      <SettingsCard title={t('settingsTitle')}>
        <div className="flex flex-col gap-3 p-4">
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-8 w-full" />
          <Skeleton className="h-8 w-full" />
        </div>
      </SettingsCard>
    )
  }

  // 卡标题已经是「飞书应用」，这一行只讲状态：配了哪个应用（没配就直说），测过的话再挂测试结果。
  const testBadge =
    test.phase === 'ok' ? { variant: 'success-light' as const, label: t('testOk') }
      : test.phase === 'failed' ? { variant: 'destructive-light' as const, label: t('testFailedShort') }
        : null

  return (
    <SettingsCard
      title={t('settingsTitle')}
      footer={
        <div className="flex w-full flex-col gap-3">
          {!snap.multi_user && (
            <Alert variant="warning">
              <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
              <AlertDescription>{t('singleUserWarn')}</AlertDescription>
            </Alert>
          )}
          {snap.source === 'env' && (
            <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
              <HugeiconsIcon icon={InformationCircleIcon} strokeWidth={2} className="mt-0.5 size-3.5 shrink-0" aria-hidden />
              {t('sourceEnv')}
            </p>
          )}
          {test.phase === 'failed' && (
            <Alert variant="destructive">
              <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
              <AlertDescription><p className="break-all">{t('testFailed', { reason: test.error })}</p></AlertDescription>
            </Alert>
          )}
          {saveError && (
            <Alert variant="destructive">
              <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
              <AlertDescription>{saveError}</AlertDescription>
            </Alert>
          )}
          <details className="text-xs text-muted-foreground">
            <summary className="cursor-pointer transition-colors hover:text-foreground">{t('consoleSteps')}</summary>
            <ol className="mt-2 flex list-decimal flex-col gap-1 ps-5">
              <li>{t('step1')}</li>
              <li>{t('step2')}</li>
              <li>{t('step3')}</li>
            </ol>
          </details>
          <div className="flex items-center justify-end gap-2">
            <GatedButton gate="config.manage" size="sm" onClick={() => void save()} disabled={saving}>
              <HugeiconsIcon
                icon={saving ? Loading03Icon : CheckmarkCircle02Icon}
                strokeWidth={2}
                className={saving ? 'size-3.5 animate-spin' : 'size-3.5'}
              />
              {saved ? t('saved') : t('save')}
            </GatedButton>
          </div>
        </div>
      }
    >
      <Item className="items-center px-4 py-3">
        <ItemMedia className="translate-y-0! self-center!">
          <IconTile variant="soft" size="sm">
            <HugeiconsIcon icon={UserMultipleIcon} strokeWidth={2} className="size-4" />
          </IconTile>
        </ItemMedia>
        <ItemContent className="min-w-0 gap-0">
          <ItemTitle className="w-full min-w-0 gap-2">
            {snap.configured ? (
              <span className="truncate font-mono">{snap.app_id}</span>
            ) : (
              <Badge size="sm" variant="warning-light">{t('statusNotConfigured')}</Badge>
            )}
            {testBadge && <Badge size="sm" variant={testBadge.variant}>{testBadge.label}</Badge>}
          </ItemTitle>
          <ItemDescription className="line-clamp-1 text-xs">
            {t('boundUsers', { n: snap.bound_users })}
          </ItemDescription>
        </ItemContent>
        <ItemActions className="ml-auto shrink-0 justify-end">
          <GatedButton
            gate="config.manage"
            variant="outline"
            size="sm"
            onClick={() => void runTest()}
            disabled={test.phase === 'testing' || !form.app_id.trim()}
          >
            <HugeiconsIcon
              icon={test.phase === 'testing' ? Loading03Icon : PlugSocketIcon}
              strokeWidth={2}
              className={test.phase === 'testing' ? 'size-3.5 animate-spin' : 'size-3.5'}
            />
            {test.phase === 'testing' ? t('testing') : t('test')}
          </GatedButton>
        </ItemActions>
      </Item>

      <SettingField title={t('appId')} labelFor="fs-app-id">
        <Input
          id="fs-app-id"
          value={form.app_id}
          onChange={(e) => patch({ app_id: e.target.value })}
          placeholder="cli_xxxxxxxxxxxxxxxx"
          autoComplete="off"
          className="font-mono text-xs"
        />
      </SettingField>

      <SettingField title={t('appSecret')} labelFor="fs-app-secret">
        <div className="flex items-center gap-2">
          <Input
            id="fs-app-secret"
            type="password"
            autoComplete="new-password"
            value={clearSecret ? '' : form.app_secret}
            onChange={(e) => patch({ app_secret: e.target.value })}
            placeholder={clearSecret ? t('appSecretWillClear') : snap.app_secret_set ? t('appSecretKeep') : ''}
            disabled={clearSecret}
            className="font-mono text-xs"
          />
          {snap.app_secret_set && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="shrink-0"
              data-testid="fs-secret-clear"
              onClick={() => {
                setClearSecret((v) => !v)
                patch({ app_secret: '' })
              }}
            >
              {clearSecret ? t('appSecretUndoClear') : t('appSecretClear')}
            </Button>
          )}
        </div>
      </SettingField>

      <SettingField title={t('domain')} contentClassName="@md/field-group:w-auto">
        <div className="flex @md/field-group:justify-end">
          <ToggleGroup
            multiple={false}
            value={[form.domain]}
            onValueChange={(v) => v[0] && patch({ domain: v[0] as Form['domain'] })}
            variant="outline"
            size="sm"
            aria-label={t('domain')}
          >
            <ToggleGroupItem value="feishu">{t('domainFeishu')}</ToggleGroupItem>
            <ToggleGroupItem value="lark">{t('domainLark')}</ToggleGroupItem>
          </ToggleGroup>
        </div>
      </SettingField>

      <SettingField title={t('loginEnabled')} hint={t(snap.login_entitled === false ? 'loginLocked' : 'loginEnabledHint')} contentClassName="@md/field-group:w-auto">
        <div className="flex @md/field-group:justify-end">
          <Switch
            checked={form.login_enabled}
            onCheckedChange={(v) => patch({ login_enabled: v })}
            aria-label={t('loginEnabled')}
          />
        </div>
      </SettingField>

      <SettingField title={t('autoProvision')} hint={t('autoProvisionHint')} contentClassName="@md/field-group:w-auto">
        <div className="flex @md/field-group:justify-end">
          <Switch
            checked={form.auto_provision}
            onCheckedChange={(v) => patch({ auto_provision: v })}
            aria-label={t('autoProvision')}
          />
        </div>
      </SettingField>

      {form.auto_provision && (
        <SettingField title={t('defaultRole')}>
          <Select value={form.default_role} onValueChange={(v) => v && patch({ default_role: v as UserRole })}>
            <SelectTrigger size="sm" className="w-full" aria-label={t('defaultRole')}>
              <SelectValue>{ROLE_KEY[form.default_role] ? sh(ROLE_KEY[form.default_role]) : form.default_role}</SelectValue>
            </SelectTrigger>
            <SelectContent>
              {ROLES.map((r) => (
                <SelectItem key={r} value={r}>{ROLE_KEY[r] ? sh(ROLE_KEY[r]) : r}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </SettingField>
      )}

      {/* 限定企业 / 对外地址 / 回调地址平时不用动，收进「高级」；还没配置时默认展开 ——
          首次接入要把回调地址填到飞书开放平台。 */}
      <div className="px-4 py-3">
        <AdvancedSection defaultOpen={!snap.configured || !!form.tenant_key.trim() || !!form.public_url.trim()}>
          <div className="-mx-4">
            <SettingField title={t('tenantKey')} hint={t('tenantKeyHint')} labelFor="fs-tenant">
              <Input
                id="fs-tenant"
                value={form.tenant_key}
                onChange={(e) => patch({ tenant_key: e.target.value })}
                autoComplete="off"
                className="font-mono text-xs"
              />
            </SettingField>

            <SettingField title={t('publicUrl')} hint={t('publicUrlHint')} labelFor="fs-public-url">
              <Input
                id="fs-public-url"
                value={form.public_url}
                onChange={(e) => patch({ public_url: e.target.value })}
                placeholder="https://copilot.example.com"
                autoComplete="off"
                className="font-mono text-xs"
              />
            </SettingField>

            <SettingField title={t('callbackUrl')} description={t('callbackHint')} labelFor="fs-callback" last>
              <div className="flex w-full items-center gap-2">
                <Input id="fs-callback" readOnly value={snap.callback_url} className="font-mono text-xs" />
                <Button type="button" variant="outline" size="sm" onClick={() => void copyCallback()}>
                  <HugeiconsIcon icon={copied ? CheckmarkCircle02Icon : Copy01Icon} strokeWidth={2} className="size-3.5" />
                  {copied ? t('copied') : t('copy')}
                </Button>
              </div>
            </SettingField>
          </div>
        </AdvancedSection>
      </div>
    </SettingsCard>
  )
}
