// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useRef, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { AlertCircleIcon, ArrowRight01Icon, LinkSquare02Icon } from '@hugeicons/core-free-icons'

import { Markdown } from '@/components/markdown'
import { Alert, AlertDescription, AlertTitle } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import { SettingsCard } from '@/components/settings/settings-card'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { adminApi, type ReleaseNotes, type UpdateHistory, type UpdateNotice, type UpdateRecord } from '@/lib/api/admin'
import { useCan } from '@/lib/auth'
import { uiLocale, useT } from '@/lib/i18n'
import { onlineUpdateCopy, type OnlineUpdateKey } from '@/locales/onlineUpdate'

/* 更新说明和更新记录：更新前、更新后的提示、更新记录三处共用同一种显示。 */

const RELEASES_URL = 'https://github.com/Reallysec/RST-AI-Copilot-for-Zabbix/releases'

const RESULT: Record<UpdateRecord['state'], { key: OnlineUpdateKey; variant: 'success-light' | 'destructive-light' | 'warning-light' }> = {
  succeeded: { key: 'resSucceeded', variant: 'success-light' },
  failed: { key: 'resFailed', variant: 'destructive-light' },
  rolled_back: { key: 'resRolledBack', variant: 'warning-light' },
  rollback_failed: { key: 'jobRollbackFailed', variant: 'destructive-light' },
  interrupted: { key: 'jobInterrupted', variant: 'warning-light' },
}

/** 各版本的「升级前请注意」，合并成一块。没有就不渲染。 */
export function BeforeUpgrade({ notes }: { notes: ReleaseNotes }) {
  const t = useT(onlineUpdateCopy)
  if (!notes.before.length) return null
  return (
    <Alert variant="warning">
      <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
      <AlertTitle>{t('beforeUpgrade')}</AlertTitle>
      <AlertDescription className="min-w-0">
        {notes.before.map((b) => (
          <div key={b.version} className="min-w-0">
            {notes.versions.length > 1 && <p className="font-mono text-xs tabular-nums">{b.version}</p>}
            <Markdown>{b.notes}</Markdown>
          </div>
        ))}
      </AlertDescription>
    </Alert>
  )
}

export function UpdateNotes({ notes }: { notes: ReleaseNotes }) {
  const t = useT(onlineUpdateCopy)
  if (!notes.versions.length) return <p className="text-sm text-muted-foreground">{t('noNotes')}</p>
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <BeforeUpgrade notes={notes} />
      {notes.versions.map((v) => (
        <section key={v.version} aria-label={v.version} className="min-w-0">
          <h4 className="flex items-baseline gap-2 text-sm font-semibold">
            <span className="font-mono tabular-nums">{v.version}</span>
            {/* 发布日期不带时刻，按原样显示，不换算时区。 */}
            <span className="text-xs font-normal text-muted-foreground">{v.published_at.slice(0, 10)}</span>
          </h4>
          {v.notes && <Markdown>{v.notes}</Markdown>}
        </section>
      ))}
    </div>
  )
}

function RecordRow({ rec, defaultOpen }: { rec: UpdateRecord; defaultOpen: boolean }) {
  const t = useT(onlineUpdateCopy)
  const res = RESULT[rec.state]
  const time = rec.finished_at || rec.started_at
  return (
    <Collapsible defaultOpen={defaultOpen} className="border-b last:border-b-0" data-testid="update-record">
      <CollapsibleTrigger className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3 text-left text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring/50">
        <HugeiconsIcon icon={ArrowRight01Icon} strokeWidth={2} aria-hidden="true" className="size-3.5 text-muted-foreground transition-transform in-data-open:rotate-90" />
        <span className="font-mono tabular-nums">{t('jobFromTo', { from: rec.from, to: rec.to })}</span>
        <Badge size="sm" variant={res.variant}>{t(res.key)}</Badge>
        {time && <time dateTime={time} className="ms-auto text-xs text-muted-foreground">{new Date(time).toLocaleString(uiLocale())}</time>}
      </CollapsibleTrigger>
      <CollapsibleContent className="flex flex-col gap-3 px-4 pb-4">
        <p className="text-xs text-muted-foreground">{t('recordBy', { user: rec.by || '—', source: t(`src_${rec.source}` as OnlineUpdateKey) })}</p>
        {rec.state !== 'succeeded' && (
          <Alert variant="destructive">
            <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
            <AlertDescription>
              {rec.error && <p className="break-all">{rec.error}</p>}
              <p>
                {rec.running ? t('stillRunning', { v: rec.running }) : t('runningUnknown')}
                {rec.source === 'installer' && ` ${t('noAutoRollback')}`}
              </p>
            </AlertDescription>
          </Alert>
        )}
        <div className="max-h-128 min-w-0 overflow-y-auto" tabIndex={0}><UpdateNotes notes={rec.notes} /></div>
      </CollapsibleContent>
    </Collapsible>
  )
}

/** 最近三次更新；还没有记录时显示最近三个版本的说明。`refreshKey` 变了就重新取。 */
export function UpdateHistoryCard({ refreshKey }: { refreshKey: string }) {
  const t = useT(onlineUpdateCopy)
  const [data, setData] = useState<UpdateHistory | null>(null)

  useEffect(() => {
    let live = true
    adminApi.updateHistory().then((d) => { if (live) setData(d) }).catch(() => { /* 网关重启中，下次 refreshKey 变化再取 */ })
    return () => { live = false }
  }, [refreshKey])

  if (!data) return null
  return (
    <SettingsCard
      title={t('history')}
      footer={
        <Button
          variant="outline"
          size="sm"
          className="self-start"
          nativeButton={false}
          render={<a href={RELEASES_URL} target="_blank" rel="noopener noreferrer" />}
        >
          {t('allVersions')}
          <HugeiconsIcon icon={LinkSquare02Icon} strokeWidth={2} className="size-3.5" />
        </Button>
      }
    >
      {data.updates.length
        ? data.updates.map((r, i) => <RecordRow key={r.id} rec={r} defaultOpen={i === 0} />)
        : <div className="p-4"><UpdateNotes notes={data.versions} /></div>}
    </SettingsCard>
  )
}

/** 更新后管理员第一次进来看到一次；任意一位点「知道了」，所有管理员都不再显示。 */
export function UpdateNoticeHost() {
  const t = useT(onlineUpdateCopy)
  const isAdmin = useCan('config.manage')
  const [notice, setNotice] = useState<UpdateNotice | null>(null)
  const lang = uiLocale()
  const okRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!isAdmin) return
    let live = true
    let timer = 0
    const load = (left: number) => {
      adminApi.updateNotice().then((r) => { if (live) setNotice(r.notice) })
        // 刚更新完网关可能还在重启：隔 10 秒再试，最多 5 分钟。
        .catch(() => { if (live && left > 0) timer = window.setTimeout(() => load(left - 1), 10_000) })
    }
    load(30)
    return () => { live = false; window.clearTimeout(timer) }
  }, [isAdmin, lang])

  if (!notice) return null
  return (
    <Dialog open onOpenChange={(open) => { if (!open) setNotice(null) }}>
      <DialogContent className="sm:max-w-2xl" initialFocus={okRef}>
        <DialogHeader>
          <DialogTitle>{t('updatedTitle', { from: notice.from, to: notice.to })}</DialogTitle>
        </DialogHeader>
        <div className="max-h-[60vh] min-w-0 overflow-y-auto" tabIndex={0}>
          <UpdateNotes notes={notice.notes} />
        </div>
        <DialogFooter>
          <Button ref={okRef} onClick={() => { void adminApi.updateNoticeAck(notice.id).catch(() => {}); setNotice(null) }}>{t('gotIt')}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
