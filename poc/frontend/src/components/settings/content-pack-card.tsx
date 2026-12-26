// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { AlertCircleIcon, Loading03Icon, RotateLeft01Icon, Upload01Icon } from '@hugeicons/core-free-icons'
import { toast } from 'sonner'

import { GatedButton } from '@/components/gated-button'
import { SettingField } from '@/components/shared/setting-field'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import { SettingsCard } from '@/components/settings/settings-card'
import { Textarea } from '@/components/ui/textarea'
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from '@/components/ui/select'
import { adminApi, type ContentStatus } from '@/lib/api/admin'
import { confirmDialog } from '@/lib/confirm'
import { useT } from '@/lib/i18n'
import { timeAgo, toMs } from '@/lib/timeAgo'
import { settingsCopy } from '@/locales/settings'

/*
 * 内容包（签名的提示词 / 模板包，update_routes.py 的 /api/admin/content/*）。
 * 版式跟着同页的「在线更新」卡走：状态一行、动作一行。
 * 导入走离线渠道拿到的令牌；回滚只能回到本机存过的版本（后端防降级，导入旧版会被拒）。
 */
export function ContentPackCard() {
  const t = useT(settingsCopy)
  const [status, setStatus] = useState<ContentStatus | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [token, setToken] = useState('')
  const [target, setTarget] = useState('')

  useEffect(() => {
    adminApi
      .contentStatus()
      .then(setStatus)
      .catch((e) => setErr(e instanceof Error ? e.message : String(e)))
      .finally(() => setLoading(false))
  }, [])

  async function run(fn: () => Promise<ContentStatus>, ok: (s: ContentStatus) => string) {
    setBusy(true)
    setErr(null)
    try {
      const s = await fn()
      setStatus(s)
      toast.success(ok(s))
      return true
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
      return false
    } finally {
      setBusy(false)
    }
  }

  async function onImport() {
    const done = await run(
      () => adminApi.contentImport(token.trim()),
      (s) => t('contentImported', { version: s.active_version ?? '—' }),
    )
    if (done) setToken('')
  }

  async function onRollback() {
    if (!target) return
    if (!(await confirmDialog({ message: t('contentConfirmRollback', { version: target }), danger: true }))) return
    const done = await run(() => adminApi.contentRollback(target), () => t('contentRolledBack', { version: target }))
    // 回滚后选中的版本已经是当前版本了，留着它就能对同一版再「回滚」一次。
    if (done) setTarget('')
  }

  const active = status?.active_version ?? null
  const others = (status?.available_versions ?? []).filter((v) => v !== active)
  const applied = toMs(status?.applied_at ?? null)

  return (
    <SettingsCard
      title={t('contentCardTitle')}
      footer={
        err ? (
          <Alert variant="destructive">
            <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
            <AlertDescription><p className="break-all">{err}</p></AlertDescription>
          </Alert>
        ) : null
      }
    >
      <SettingField
        title={t('contentActive')}
        description={
          active && status
            ? [
                status.applied_by && applied ? t('contentAppliedBy', { by: status.applied_by, when: timeAgo(applied) }) : '',
                t('contentAssets', { n: status.asset_count }),
              ].filter(Boolean).join(' · ')
            : undefined
        }
      >
        <div className="flex flex-wrap items-center gap-2 @md/field-group:justify-end">
          {loading ? (
            <code className="font-mono text-sm">…</code>
          ) : active ? (
            <code className="font-mono text-sm">{active}</code>
          ) : (
            <Badge size="sm" variant="secondary">{t('contentNone')}</Badge>
          )}
        </div>
      </SettingField>

      <SettingField title={t('contentImportTitle')} hint={t('contentImportDesc')} labelFor="content-token">
        <div className="flex flex-col gap-2">
          <Textarea
            id="content-token"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            placeholder={t('contentTokenPlaceholder')}
            spellCheck={false}
            className="min-h-20 font-mono text-xs"
            disabled={busy}
          />
          <div className="flex @md/field-group:justify-end">
            <GatedButton
              gate="config.manage"
              size="sm"
              onClick={() => void onImport()}
              disabled={busy || !token.trim()}
            >
              <HugeiconsIcon
                icon={busy ? Loading03Icon : Upload01Icon}
                strokeWidth={2}
                className={busy ? 'size-3.5 animate-spin' : 'size-3.5'}
              />
              {busy ? t('contentImporting') : t('contentImport')}
            </GatedButton>
          </div>
        </div>
      </SettingField>

      <SettingField title={t('contentRollbackTitle')} last>
        <div className="flex flex-wrap items-center gap-2 @md/field-group:justify-end">
          <Select value={target} onValueChange={(v) => setTarget(String(v ?? ''))} disabled={busy || others.length === 0}>
            <SelectTrigger className="w-40 font-mono text-xs" aria-label={t('contentRollbackTitle')}>
              <SelectValue>{(v) => (v ? String(v) : '—')}</SelectValue>
            </SelectTrigger>
            <SelectContent>
              {others.map((v) => (
                <SelectItem key={v} value={v} className="font-mono text-xs">{v}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          <GatedButton
            gate="config.manage"
            variant="outline"
            size="sm"
            onClick={() => void onRollback()}
            disabled={busy || !target}
          >
            <HugeiconsIcon icon={RotateLeft01Icon} strokeWidth={2} className="size-3.5" />
            {t('contentRollback')}
          </GatedButton>
        </div>
      </SettingField>
    </SettingsCard>
  )
}
