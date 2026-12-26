// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  AlertCircleIcon, InformationCircleIcon, Loading03Icon, PlugSocketIcon, ServerStack01Icon,
} from '@hugeicons/core-free-icons'

import { GatedButton } from '@/components/gated-button'
import { SettingField } from '@/components/shared/setting-field'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import { IconTile } from '@/components/reui/icon-tile'
import { SettingsCard } from '@/components/settings/settings-card'
import { Input } from '@/components/ui/input'
import {
  Item, ItemActions, ItemContent, ItemDescription, ItemMedia, ItemTitle,
} from '@/components/ui/item'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { adminApi, type ZabbixConnection, type ZabbixTestResult } from '@/lib/api/admin'
import { translate, useT } from '@/lib/i18n'
import { settingsCopy } from '@/locales/settings'
import {
  EMPTY_ZABBIX_FORM, zabbixFormFrom, zabbixSaveRequest, zabbixTestOutcome, zabbixTestRequest,
  type ZabbixAuth, type ZabbixForm, type ZabbixTestState,
} from './zabbix-connection-state'

/*
 * Zabbix 连接 —— 一行状态 + 若干字段行。
 *
 * 一键安装不再在命令行里问 Zabbix，所以连接在这里配：打开时读当前生效的连接
 * （GET /api/settings/zabbix，密钥只回「有没有」）填进表单；测试通过后才能保存
 * （POST /api/settings/zabbix → settings.yml，密钥加密，立即生效）。密钥框留空 =
 * 沿用已保存的那个；改了地址就得重新填密钥（网关拒绝把旧密钥发给新地址）。
 */
export function ZabbixConnectionCard() {
  const t = useT(settingsCopy)
  const [form, setForm] = useState<ZabbixForm>(EMPTY_ZABBIX_FORM)
  const [saved, setSaved] = useState<ZabbixConnection | null>(null)
  const [test, setTest] = useState<ZabbixTestState>({ phase: 'idle' })
  const [saving, setSaving] = useState(false)
  // 每次测试一个序号；改了任何字段也加一。晚回来的旧测试对不上号就丢掉，
  // 否则测着 A 改成 B，A 的「通过」会把保存按钮点亮，存进去的却是没测过的 B。
  const testSeq = useRef(0)

  const probe = useCallback(async (f: ZabbixForm) => {
    const seq = ++testSeq.current
    setTest({ phase: 'testing' })
    let r: ZabbixTestResult | null = null
    let err: unknown = null
    try {
      r = await adminApi.zabbixTest(zabbixTestRequest(f))
    } catch (e) {
      err = e
    }
    if (seq !== testSeq.current) return
    setTest(zabbixTestOutcome(r, err, translate(settingsCopy, 'errConnect')))
  }, [])

  useEffect(() => {
    let alive = true
    void adminApi.zabbixConnection()
      .then((c) => {
        if (!alive) return
        setSaved(c)
        setForm(zabbixFormFrom(c))
        // 没配过就不探：空地址只会换来一句「地址不合法」。
        if (c.url) void probe(EMPTY_ZABBIX_FORM)
      })
      .catch(() => {
        // 读不到（老网关没有这条 GET）：退回原来的做法，探一次当前生效的配置。
        if (alive) void probe(EMPTY_ZABBIX_FORM)
      })
    return () => {
      alive = false
    }
  }, [probe])

  const patch = (p: Partial<ZabbixForm>) => {
    testSeq.current++
    setForm((f) => ({ ...f, ...p }))
    if (test.phase !== 'unsupported') setTest({ phase: 'idle' })
  }

  const save = async () => {
    setSaving(true)
    try {
      const c = await adminApi.zabbixSave(zabbixSaveRequest(form))
      setSaved(c)
      setForm(zabbixFormFrom(c))
      toast.success(t('connectionSaved'))
    } catch (e) {
      setTest({ phase: 'failed', error: e instanceof Error && e.message ? e.message : t('errConnect') })
    } finally {
      setSaving(false)
    }
  }

  const unsupported = test.phase === 'unsupported'
  // 测通的就是表单里这一套（改任何字段都会把状态打回 idle），所以 ok = 可以存。
  const canSave = test.phase === 'ok' && !!form.url.trim() && !saving
  const secretKept = (set: boolean | undefined) =>
    saved && set && form.url.trim() === saved.url ? t('secretKept') : undefined

  return (
    <SettingsCard
      title={t('cardZabbixTitle')}
      footer={
        <>
          {test.phase === 'failed' && (
            <Alert variant="destructive">
              <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
              <AlertDescription><p className="break-all">{test.error}</p></AlertDescription>
            </Alert>
          )}
          {unsupported && (
            <Alert variant="warning">
              <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
              <AlertDescription><p>{t('connUnsupportedBody')}</p></AlertDescription>
            </Alert>
          )}
          <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
            <HugeiconsIcon icon={InformationCircleIcon} strokeWidth={2} className="mt-0.5 size-3.5 shrink-0" aria-hidden />
            {t('zabbixEnvNote')}
          </p>
        </>
      }
    >
      <StatusRow
        url={form.url}
        notSet={saved !== null && !saved.url}
        test={test}
        onTest={() => void probe(form)}
        canSave={canSave}
        saving={saving}
        onSave={() => void save()}
      />

      <SettingField title={t('fieldZabbixUrl')} description={t('zabbixUrlDesc')} labelFor="zbx-url">
        <Input
          id="zbx-url"
          value={form.url}
          onChange={(e) => patch({ url: e.target.value })}
          placeholder="https://zabbix.example.com"
          disabled={unsupported}
          className="font-mono text-xs"
        />
      </SettingField>

      <SettingField title={t('fieldAuth')} contentClassName="@md/field-group:w-auto">
        <div className="flex @md/field-group:justify-end">
          <ToggleGroup
            multiple={false}
            value={[form.auth]}
            onValueChange={(v) => v[0] && patch({ auth: v[0] as ZabbixAuth })}
            variant="outline"
            size="sm"
            aria-label={t('fieldAuth')}
            disabled={unsupported}
          >
            <ToggleGroupItem value="token">{t('authToken')}</ToggleGroupItem>
            <ToggleGroupItem value="password">{t('authPassword')}</ToggleGroupItem>
          </ToggleGroup>
        </div>
      </SettingField>

      {form.auth === 'token' ? (
        <SettingField title={t('fieldToken')} hint={t('tokenDesc')} labelFor="zbx-token" last>
          <Input
            id="zbx-token"
            type="password"
            autoComplete="new-password"
            placeholder={secretKept(saved?.token_set)}
            value={form.token}
            onChange={(e) => patch({ token: e.target.value })}
            disabled={unsupported}
            className="font-mono text-xs"
          />
        </SettingField>
      ) : (
        <>
          <SettingField title={t('fieldUser')} labelFor="zbx-user">
            <Input
              id="zbx-user"
              autoComplete="off"
              value={form.user}
              onChange={(e) => patch({ user: e.target.value })}
              disabled={unsupported}
              className="font-mono text-xs"
            />
          </SettingField>
          <SettingField title={t('fieldPassword')} labelFor="zbx-password" last>
            <Input
              id="zbx-password"
              type="password"
              autoComplete="new-password"
              placeholder={secretKept(saved?.password_set)}
              value={form.password}
              onChange={(e) => patch({ password: e.target.value })}
              disabled={unsupported}
              className="font-mono text-xs"
            />
          </SettingField>
        </>
      )}
    </SettingsCard>
  )
}

function StatusRow({ url, notSet, test, onTest, canSave, saving, onSave }: {
  url: string
  notSet: boolean
  test: ZabbixTestState
  onTest: () => void
  canSave: boolean
  saving: boolean
  onSave: () => void
}) {
  const t = useT(settingsCopy)
  const status = notSet && test.phase === 'idle'
    ? { variant: 'warning-light' as const, label: t('zabbixNotSet') }
    : test.phase === 'ok'
      ? { variant: 'success-light' as const, label: t('connOk') }
      : test.phase === 'failed'
        ? { variant: 'destructive-light' as const, label: t('connFail') }
        : test.phase === 'testing'
          ? { variant: 'secondary' as const, label: t('connTesting') }
          : test.phase === 'unsupported'
            ? { variant: 'secondary' as const, label: t('connUnsupported') }
            : { variant: 'warning-light' as const, label: t('connUnverified') }

  return (
    <Item className="items-center px-4 py-3">
      <ItemMedia className="translate-y-0! self-center!">
        <IconTile variant="soft" size="sm">
          <HugeiconsIcon icon={ServerStack01Icon} strokeWidth={2} className="size-4" />
        </IconTile>
      </ItemMedia>
      <ItemContent className="min-w-0 gap-0">
        <ItemTitle className="w-full min-w-0 gap-2">
          <span className="truncate">Zabbix</span>
          <Badge size="sm" variant={status.variant}>{status.label}</Badge>
        </ItemTitle>
        <ItemDescription className="line-clamp-1 font-mono text-xs">
          {url.trim() || (notSet ? t('zabbixNotSet') : t('currentConfig'))}
          {test.phase === 'ok' && test.version ? ` · v${test.version}` : ''}
        </ItemDescription>
      </ItemContent>
      <ItemActions className="ml-auto shrink-0 justify-end">
        <GatedButton
          gate="config.manage"
          variant="outline"
          size="sm"
          onClick={onTest}
          disabled={test.phase === 'testing' || test.phase === 'unsupported'}
        >
          <HugeiconsIcon
            icon={test.phase === 'testing' ? Loading03Icon : PlugSocketIcon}
            strokeWidth={2}
            className={test.phase === 'testing' ? 'size-3.5 animate-spin' : 'size-3.5'}
          />
          {test.phase === 'testing' ? t('testing') : t('testConnection')}
        </GatedButton>
        <GatedButton gate="config.manage" size="sm" onClick={onSave} disabled={!canSave}>
          {saving && <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-3.5 animate-spin" />}
          {saving ? t('savingConnection') : t('saveConnection')}
        </GatedButton>
      </ItemActions>
    </Item>
  )
}
