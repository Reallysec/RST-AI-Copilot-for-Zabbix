// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { AlertCircleIcon, SquareLock02Icon } from '@hugeicons/core-free-icons'

import { api } from '@/lib/api'
import { openUpgrade } from '@/lib/entitlements'
import { Button } from '@/components/ui/button'
import { useSettingsDraft } from '@/hooks/useSettingsDraft'
import { ContentPackCard } from '@/components/settings/content-pack-card'
import { UpgradeCard } from '@/components/settings/upgrade-card'
import { SaveBar } from '@/components/settings/save-bar'
import { SettingsCard } from '@/components/settings/settings-card'
import { ZabbixConnectionCard } from '@/components/settings/zabbix-connection'
import { FeishuAppCard } from '@/components/settings/feishu-app'
import { SettingField } from '@/components/shared/setting-field'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { useT } from '@/lib/i18n'
import { settingsCopy, type SettingsKey } from '@/locales/settings'
import { PageHeader } from '@/components/shell/page-header'
import { AdminOnlyView } from '@/components/gated-button'
import { useCanPage } from '@/hooks/useGate'
import { FieldDescription } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { Switch } from '@/components/ui/switch'
import type { Permission } from '@/lib/auth'
import { parseOverrides, REMOVABLE, toggleOverride, type OverrideRole } from '@/lib/rbac'

/*
 * 系统设置 —— 管理员不用 SSH 进网关就能改的那几项运行配置。版式是
 * SettingField 行 + 底部 SaveBar。
 *
 * 可编辑（/api/settings，写 settings.yml + 改 os.environ + 重置相关模块）：
 *   - 数据访问：index_whitelist（主机组白名单）、masking_mode
 * 只测不存：Zabbix 连接（ZABBIX_* 在 .env 里，见 zabbix-connection.tsx）。
 * 审计 + 多通道转发搬去了「通知」页（components/settings/audit-card）—— 它和飞书、
 * 邮件是同一件事：有什么东西会离开这套系统。两屏写的都是差量，互不覆盖。
 * 在线更新、内容包各自一张卡，按钮各自直连 /api/admin/*，不进保存浮条。
 */

const SETTINGS_KEYS = ['index_whitelist', 'masking_mode', 'rbac.role_overrides', 'rbac.separation_of_duties'] as const

type SettingsBlob = Record<(typeof SETTINGS_KEYS)[number], string>

const MASKING_MODES = ['cloud', 'private', 'airgapped'] as const

const MASKING_KEY: Record<(typeof MASKING_MODES)[number], SettingsKey> = {
  cloud: 'maskCloud',
  private: 'maskPrivate',
  airgapped: 'maskAirgapped',
}

/* 写设置要管理员；非管理员不挂载下面那个组件 —— 挂了只会换来一串 403。 */
export function SettingsPage() {
  const t = useT(settingsCopy)
  const isAdmin = useCanPage('config.manage')
  if (isAdmin === null) return null // /api/me 未回：先不挂载，免得发出注定 403 的请求
  if (!isAdmin) return <AdminOnlyView title={t('title')} />
  return <SettingsView />
}

function SettingsView() {
  const t = useT(settingsCopy)
  const [maskingInfo, setMaskingInfo] = useState<{ current_mode: string; available_modes: string[] } | null>(null)

  const onLoaded = useCallback(() => {
    void api.maskingInfo().then(setMaskingInfo).catch(() => {})
  }, [])

  const { draft, patch, dirty, loading, saving, error, save, revert, envLocked, sodEntitled } = useSettingsDraft({
    keys: SETTINGS_KEYS,
    onLoaded,
  })

  return (
    <div className="@container flex w-full flex-col gap-5">
      <PageHeader title={t('title')} />

      {error && (
        <Alert variant="destructive">
          <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {/* 安装后的第一步：连上没有。放在最上面。 */}
      <section aria-label={t('secZabbix')}>
        <ZabbixConnectionCard />
      </section>

      {/* 飞书自建应用：扫码登录、告警私信、报告文档共用。自己存，不走底部保存条。 */}
      <section aria-label={t('secFeishu')}>
        <FeishuAppCard />
      </section>

      <section aria-label={t('secDataAccess')}>
        <DataAccessCard draft={draft} patch={patch} maskingInfo={maskingInfo} loading={loading} />
      </section>

      <section aria-label={t('secRbac')}>
        <RbacCard draft={draft} patch={patch} loading={loading} sodEnv={envLocked['rbac.separation_of_duties']} sodEntitled={sodEntitled} />
      </section>

      <section aria-label={t('secVersion')}>
        <UpgradeCard />
      </section>

      <section aria-label={t('secContent')}>
        <ContentPackCard />
      </section>

      <SaveBar dirty={dirty} saving={saving} onSave={() => void save()} onRevert={revert} />
    </div>
  )
}

/* ---------------- 数据访问 ---------------- */

function DataAccessCard({
  draft,
  patch,
  maskingInfo,
  loading,
}: {
  draft: SettingsBlob
  patch: (k: keyof SettingsBlob, v: string) => void
  maskingInfo: { current_mode: string; available_modes: string[] } | null
  loading: boolean
}) {
  const t = useT(settingsCopy)
  const licenseBlocked =
    maskingInfo != null &&
    draft.masking_mode !== '' &&
    !maskingInfo.available_modes.includes(draft.masking_mode)

  return (
    <SettingsCard title={t('cardDataTitle')}>
      <SettingField title={t('fieldWhitelist')} description={t('whitelistDesc')} labelFor="index-whitelist">
        <Input
          id="index-whitelist"
          value={draft.index_whitelist}
          onChange={(e) => patch('index_whitelist', e.target.value)}
          placeholder="Linux servers,Network devices,Core*"
          disabled={loading}
          className="font-mono text-xs"
        />
      </SettingField>

      <SettingField title={t('fieldMasking')} last>
        <ToggleGroup
          multiple={false}
          value={draft.masking_mode ? [draft.masking_mode] : []}
          onValueChange={(v) => patch('masking_mode', v[0] ?? '')}
          variant="outline"
          size="sm"
          aria-label={t('fieldMasking')}
        >
          {MASKING_MODES.map((mode) => (
            <ToggleGroupItem
              key={mode}
              value={mode}
              disabled={loading || (maskingInfo ? !maskingInfo.available_modes.includes(mode) : false)}
            >
              {t(MASKING_KEY[mode])}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
        {licenseBlocked && (
          <FieldDescription className="text-destructive">
            {t('maskingBlocked', {
              mode: draft.masking_mode,
              available: maskingInfo.available_modes.join(', '),
            })}
          </FieldDescription>
        )}
      </SettingField>
    </SettingsCard>
  )
}

/* ---------------- 角色权限（docs/rbac.md） ---------------- */

const PERM_KEY: Partial<Record<Permission, SettingsKey>> = {
  'problem.ack': 'permProblemAck',
  'trigger.create': 'permTriggerCreate',
  'maintenance.apply': 'permMaintenanceApply',
  'script.execute': 'permScriptExecute',
  'ai.use': 'permAiUse',
}

const ROLE_LABEL: Record<OverrideRole, SettingsKey> = { analyst: 'rbacAnalyst', viewer: 'rbacViewer' }

export function RbacCard({
  draft,
  patch,
  loading,
  sodEnv,
  sodEntitled,
}: {
  draft: SettingsBlob
  patch: (k: keyof SettingsBlob, v: string) => void
  loading: boolean
  /** 部署环境变量固定了职责分离时是那个变量名：开关锁住、说明去哪改。 */
  sodEnv?: string
  /** 职责分离随 sso_oidc（企业版）。 */
  sodEntitled: boolean
}) {
  const t = useT(settingsCopy)
  const removed = parseOverrides(draft['rbac.role_overrides'])
  const sod = ['1', 'true', 'yes'].includes(draft['rbac.separation_of_duties'].trim().toLowerCase())
  const rows = (Object.keys(REMOVABLE) as OverrideRole[]).flatMap((role) =>
    REMOVABLE[role].map((perm) => ({ role, perm })),
  )
  return (
    <SettingsCard title={t('cardRbacTitle')} description={t('rbacDesc')}>
      {rows.map(({ role, perm }) => {
        const id = `rbac-${role}-${perm}`
        const label = PERM_KEY[perm]
        return (
          <SettingField
            key={id}
            title={`${t(ROLE_LABEL[role])} · ${label ? t(label) : perm}`}
            labelFor={id}
            contentClassName="@md/field-group:w-auto"
          >
            <div className="flex @md/field-group:justify-end">
              <Switch
                id={id}
                checked={!removed.has(`${role}:${perm}`)}
                disabled={loading}
                onCheckedChange={(on) =>
                  patch('rbac.role_overrides', toggleOverride(draft['rbac.role_overrides'], role, perm, on))
                }
              />
            </div>
          </SettingField>
        )
      })}
      <SettingField
        title={t('fieldSod')}
        description={t('sodDesc')}
        labelFor="rbac-sod"
        contentClassName="@md/field-group:w-auto"
        last
      >
        <div className="flex items-center gap-2 @md/field-group:justify-end">
          {!sodEntitled && (
            <Button variant="outline" size="xs" onClick={() => openUpgrade('sso_oidc')} data-testid="sod-locked">
              <HugeiconsIcon icon={SquareLock02Icon} strokeWidth={2} data-icon="inline-start" aria-hidden="true" />
              {t('sodNeedsEnterprise')}
            </Button>
          )}
          <Switch
            id="rbac-sod"
            checked={sod}
            disabled={loading || !!sodEnv || !sodEntitled}
            aria-describedby={sodEnv ? 'rbac-sod-env' : undefined}
            onCheckedChange={(on) => patch('rbac.separation_of_duties', on ? 'true' : '')}
          />
        </div>
        {sodEnv && (
          <FieldDescription id="rbac-sod-env" role="note" data-testid="sod-env-locked">
            {t('sodEnvLocked', { env: sodEnv })}
          </FieldDescription>
        )}
      </SettingField>
    </SettingsCard>
  )
}
