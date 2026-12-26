// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useId, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { AlertCircleIcon, CheckIcon } from '@hugeicons/core-free-icons'

import { GatedButton } from '@/components/gated-button'
import { HintTip } from '@/components/hint-tip'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { useCan } from '@/lib/auth'
import { type ApiError } from '@/lib/api'
import { adminApi, type NotifyConfig, type EgressKind } from '@/lib/api/admin'
import { useT } from '@/lib/i18n'
import { notifyCopy, type NotifyKey } from '@/locales/notify'

// Teams / Slack 是品牌名，不进文案表。
const KINDS: { kind: EgressKind; label: NotifyKey | 'Teams' | 'Slack'; official: string }[] = [
  { kind: 'feishu', label: 'chFeishu', official: 'open.feishu.cn, open.larksuite.com' },
  { kind: 'wecom', label: 'chWecom', official: 'qyapi.weixin.qq.com' },
  { kind: 'dingtalk', label: 'chDingtalk', official: 'oapi.dingtalk.com' },
  { kind: 'teams', label: 'Teams', official: '*.webhook.office.com, *.logic.azure.com' },
  { kind: 'slack', label: 'Slack', official: 'hooks.slack.com' },
]

/*
 * 私有化 IM 的额外地址（backend/notify/egress.py）。默认每个渠道只能发往它的
 * 官方域名；私有部署的飞书 / 企业微信等要在这里按渠道加上主机名、IP 或网段。
 * 云元数据地址无论写不写都拒绝；内网地址只有把那个 IP / 网段本身写进来才放行
 * （只写主机名不够：发送时会解析并逐个检查解析到的地址）。
 */
export function EgressBlock({ config, onSaved }: { config: NotifyConfig; onSaved: (egress: Record<EgressKind, string[]>) => void }) {
  const t = useT(notifyCopy)
  const fid = useId()
  const canEdit = useCan('config.manage')
  const [draft, setDraft] = useState<Record<string, string>>(() =>
    Object.fromEntries(KINDS.map(({ kind }) => [kind, (config.egress?.[kind] ?? []).join('\n')])),
  )
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  async function save() {
    setErr(null)
    setSaving(true)
    try {
      const body = Object.fromEntries(KINDS.map(({ kind }) => [kind, draft[kind] ?? ''])) as Record<EgressKind, string>
      const r = await adminApi.notifySaveEgress(body)
      setDraft(Object.fromEntries(KINDS.map(({ kind }) => [kind, (r.egress[kind] ?? []).join('\n')])))
      onSaved(r.egress)
      setSaved(true)
      setTimeout(() => setSaved(false), 1500)
    } catch (e) {
      setErr((e as ApiError).message || t('errSave'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="flex flex-col gap-3">
      {/* 一句讲要做什么；放行规则（元数据永远拒绝、内网要写 IP、按解析结果检查）进问号。 */}
      <p className="flex items-center gap-1.5 text-13 leading-[1.6] text-muted-foreground">
        {t('egressDesc')}
        <HintTip text={t('egressRules')} />
      </p>
      <div className="grid grid-cols-1 gap-3 @2xl:grid-cols-2">
        {KINDS.map(({ kind, label, official }) => (
          <div key={kind} className="space-y-1.5">
            <Label htmlFor={`${fid}-${kind}`} className="text-xs text-foreground">{label === 'Teams' || label === 'Slack' ? label : t(label)}</Label>
            <p id={`${fid}-${kind}-official`} className="font-mono text-11 text-muted-foreground">{t('egressOfficial', { hosts: official })}</p>
            <Textarea
              id={`${fid}-${kind}`}
              aria-describedby={`${fid}-${kind}-official`}
              data-testid={`egress-${kind}`}
              value={draft[kind] ?? ''}
              onChange={(e) => setDraft((d) => ({ ...d, [kind]: e.target.value }))}
              placeholder={t('egressPlaceholder')}
              readOnly={!canEdit}
              rows={3}
              className="font-mono text-12"
            />
          </div>
        ))}
      </div>
      {err && (
        <Alert variant="destructive">
          <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
          <AlertDescription>{err}</AlertDescription>
        </Alert>
      )}
      <div className="flex justify-end">
        <GatedButton gate="config.manage" className="rounded-full" size="sm" onClick={() => void save()} disabled={saving}>
          {saved ? <HugeiconsIcon icon={CheckIcon} strokeWidth={2} className="size-3.5" /> : null}
          {saving ? t('savingDots') : saved ? t('saved') : t('egressSave')}
        </GatedButton>
      </div>
    </div>
  )
}
