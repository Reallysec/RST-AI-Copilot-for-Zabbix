// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useRef, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  AlertCircleIcon, Cancel01Icon, CheckmarkCircle02Icon, Delete02Icon, Loading03Icon,
  RefreshIcon, Rocket01Icon, Upload04Icon,
} from '@hugeicons/core-free-icons'
import { toast } from 'sonner'

import { GatedButton } from '@/components/gated-button'
import { SettingField } from '@/components/shared/setting-field'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import {
  Timeline, TimelineContent, TimelineHeader, TimelineIndicator, TimelineItem, TimelineSeparator,
  TimelineTitle,
} from '@/components/reui/timeline'
import { SettingsCard } from '@/components/settings/settings-card'
import { BeforeUpgrade, UpdateHistoryCard, UpdateNotes } from '@/components/settings/update-notes'
import { AdvancedSection } from '@/components/shared/advanced-section'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Progress } from '@/components/ui/progress'
import { type ApiError } from '@/lib/api'
import { adminApi, asNotes, type ReleaseNotes, type UpdateStatus, type UpgradeJob, type UpgradeSnapshot } from '@/lib/api/admin'
import { confirmDialog } from '@/lib/confirm'
import { useT, uiLocale } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { apiErrorMessage } from '@/locales/errors'
import { onlineUpdateCopy, type OnlineUpdateKey } from '@/locales/onlineUpdate'

/*
 * 一键在线更新。
 *
 * 网关只负责「发现新版本」和「写一张升级请求」；真正替换容器的是宿主机上的升级助手
 * （rst-zabbix-updater，root systemd 服务）。它把每一步的进度写进共享目录的
 * status.json，这里轮询 /api/admin/upgrade 显示出来：任务进行中每 2 秒一次，平时 30 秒。
 * 切换版本时网关自己会重启，轮询失败是正常的，接着轮询就行。
 */

const STEP_ORDER = ['verify', 'download', 'load', 'backup', 'switch', 'health', 'rollback'] as const

const JOB_STATE: Record<UpgradeJob['state'], { key: OnlineUpdateKey; variant: 'info-light' | 'success-light' | 'destructive-light' | 'warning-light' }> = {
  running: { key: 'jobRunning', variant: 'info-light' },
  succeeded: { key: 'jobSucceeded', variant: 'success-light' },
  failed: { key: 'jobFailed', variant: 'destructive-light' },
  rolled_back: { key: 'jobRolledBack', variant: 'warning-light' },
  rollback_failed: { key: 'jobRollbackFailed', variant: 'destructive-light' },
  interrupted: { key: 'jobInterrupted', variant: 'warning-light' },
}

function humanBytes(n: number): string {
  if (n < 1024) return `${n} B`
  const units = ['KB', 'MB', 'GB']
  let v = n / 1024
  let i = 0
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++ }
  return `${v.toFixed(v < 10 ? 1 : 0)} ${units[i]}`
}

function fmtTime(s?: string | null): string {
  return s ? new Date(s).toLocaleString(uiLocale()) : ''
}

export function UpgradeCard() {
  const t = useT(onlineUpdateCopy)
  const [update, setUpdate] = useState<UpdateStatus | null>(null)
  const [snap, setSnap] = useState<UpgradeSnapshot | null>(null)
  const [offline, setOffline] = useState(false) // 轮询失败：多半是网关正在重启
  const [checking, setChecking] = useState(false)
  const [starting, setStarting] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    try {
      const [u, s] = await Promise.all([adminApi.updateStatus(), adminApi.upgradeSnapshot()])
      setUpdate(u)
      setSnap(s)
      setOffline(false)
      setLoadError(null)
    } catch (e) {
      setOffline(true)
      setLoadError((e as ApiError).message || String(e))
    }
  }, [])

  const busy = Boolean(snap?.pending || snap?.job?.state === 'running')
  // 成功的旧任务已经在「更新记录」里；只有看着它跑完的人还要这块（里面有「刷新页面」）。
  const [watched, setWatched] = useState(false)
  if (busy && !watched) setWatched(true)

  useEffect(() => {
    void refresh()
  }, [refresh])

  useEffect(() => {
    const id = window.setInterval(() => void refresh(), busy || offline ? 2000 : 30000)
    return () => window.clearInterval(id)
  }, [busy, offline, refresh])

  async function check() {
    setChecking(true)
    try {
      setUpdate(await adminApi.updateCheck())
      setSnap(await adminApi.upgradeSnapshot())
    } catch (e) {
      const ex = e as ApiError
      toast.error(apiErrorMessage(ex.body, ex.message))
    } finally {
      setChecking(false)
    }
  }

  async function start(source: 'online' | 'offline', version: string, notes: ReleaseNotes) {
    const ok = await confirmDialog({
      title: t('confirmTitle', { from: snap?.current ?? '', to: version }), message: t('confirmBody'), confirmLabel: t('confirmGo'),
      detail: notes.before.length ? <BeforeUpgrade notes={notes} /> : undefined,
    })
    if (!ok) return
    setStarting(true)
    try {
      setSnap(await adminApi.upgradeStart({ source, version }))
    } catch (e) {
      const ex = e as ApiError
      toast.error(apiErrorMessage(ex.body, ex.message))
    } finally {
      setStarting(false)
    }
  }

  if (!update || !snap) {
    return (
      <SettingsCard title={t('title')} description={t('desc')}>
        <div className="flex flex-col gap-3 p-4">
          {loadError ? (
            <Alert variant="destructive">
              <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
              <AlertDescription>{loadError}</AlertDescription>
            </Alert>
          ) : (
            <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-4 animate-spin text-muted-foreground" />
          )}
        </div>
      </SettingsCard>
    )
  }

  const updaterOk = Boolean(snap.updater?.available)
  const canStart = snap.configured && updaterOk && !busy && !starting
  const badge = update.error_code && !['disabled', 'dev_build'].includes(update.error_code)
    ? { variant: 'destructive-light' as const, label: t('checkFailed') }
    : update.update_available
      ? { variant: 'info-light' as const, label: t('available') }
      : update.latest
        ? { variant: 'success-light' as const, label: t('upToDate') }
        : null

  return (
    <div className="flex flex-col gap-5">
    <SettingsCard
      title={t('title')}
      description={t('desc')}
      footer={offline && busy ? (
        <p className="flex items-center gap-2 text-xs text-muted-foreground">
          <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-3.5 animate-spin" />
          {t('restarting')}
        </p>
      ) : undefined}
    >
      <SettingField
        title={t('current')}
        description={update.checked_at ? t('checkedAt', { time: fmtTime(update.checked_at) }) : t('neverChecked')}
      >
        <div className="flex grow flex-wrap items-center gap-2">
          <span className="font-mono text-sm tabular-nums">{snap.current || '—'}</span>
          {badge && <Badge size="sm" variant={badge.variant}>{badge.label}</Badge>}
          <GatedButton
            gate="config.manage"
            variant="outline"
            size="sm"
            className="ms-auto"
            onClick={() => void check()}
            disabled={checking || !update.enabled}
          >
            <HugeiconsIcon icon={checking ? Loading03Icon : RefreshIcon} strokeWidth={2} className={cn('size-3.5', checking && 'animate-spin')} />
            {checking ? t('checking') : t('check')}
          </GatedButton>
        </div>
      </SettingField>

      {!update.enabled && (
        <div className="px-4 pb-3 text-xs text-muted-foreground">{t('disabled')}</div>
      )}
      {update.error_code === 'dev_build' && (
        <div className="px-4 pb-3 text-xs text-muted-foreground">{t('devBuild')}</div>
      )}
      {update.error && !['disabled', 'dev_build'].includes(update.error_code) && (
        <div className="px-4 pb-3">
          <Alert variant="destructive">
            <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
            <AlertDescription><p className="break-all">{update.error}</p></AlertDescription>
          </Alert>
        </div>
      )}

      {update.update_available && (
        <SettingField
          title={t('latest')}
          description={update.published_at ? t('publishedAt', { time: fmtTime(update.published_at) }) : undefined}
        >
          <div className="flex grow flex-col gap-3">
            <span className="font-mono text-sm tabular-nums">{update.latest}</span>
            {!update.direct_upgrade ? (
              <Alert variant="warning">
                <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
                <AlertDescription>{t('notDirect', { v: update.latest, min: update.min_upgrade_from })}</AlertDescription>
              </Alert>
            ) : (
              <GatedButton
                gate="config.manage"
                size="sm"
                className="self-start"
                disabled={!canStart}
                onClick={() => void start('online', update.latest, asNotes(update.notes))}
              >
                <HugeiconsIcon icon={starting ? Loading03Icon : Rocket01Icon} strokeWidth={2} className={cn('size-3.5', starting && 'animate-spin')} />
                {t('updateNow', { v: update.latest })}
              </GatedButton>
            )}
          </div>
        </SettingField>
      )}
      {update.update_available && <NotesPanel notes={asNotes(update.notes)} />}

      <UpdaterRow snap={snap} />

      {(snap.pending || (snap.job && (watched || snap.job.state !== 'succeeded'))) && <JobPanel snap={snap} offline={offline} />}

      <OfflineRow
        snap={snap}
        canStart={canStart}
        // 一张卡只留一个主按钮：在线更新可用时，离线包的「更新」退成次要样式。
        primary={!(update.update_available && update.direct_upgrade)}
        onSnap={setSnap}
        onStart={(v, notes) => void start('offline', v, notes)}
      />
    </SettingsCard>
    <UpdateHistoryCard refreshKey={`${uiLocale()} ${snap.current} ${snap.job?.id ?? ''} ${snap.job?.state ?? ''}`} />
    </div>
  )
}

/* 整行宽：说明里有列表和代码块，放不进设置行右边的窄列。 */
function NotesPanel({ notes }: { notes: ReleaseNotes }) {
  const t = useT(onlineUpdateCopy)
  return (
    <section aria-label={t('notes')} className="border-b p-4">
      <h3 className="mb-3 text-sm font-medium">{t('notes')}</h3>
      <div className="max-h-96 overflow-y-auto" tabIndex={0}><UpdateNotes notes={notes} /></div>
    </section>
  )
}

function UpdaterRow({ snap }: { snap: UpgradeSnapshot }) {
  const t = useT(onlineUpdateCopy)
  const ok = Boolean(snap.updater?.available)
  return (
    <SettingField title={t('updater')}>
      <div className="flex grow flex-col gap-2">
        {!snap.configured ? (
          <>
            <Badge size="sm" variant="secondary" className="self-start">{t('notConfigured')}</Badge>
            <p className="text-xs text-muted-foreground">{t('notConfiguredHint')}</p>
          </>
        ) : ok ? (
          <Badge size="sm" variant="success-light" className="self-start">{t('updaterRunning', { v: snap.updater?.version ?? '' })}</Badge>
        ) : (
          <>
            <Badge size="sm" variant="warning-light" className="self-start">{t('updaterDown')}</Badge>
            <p className="text-xs text-muted-foreground">{t('updaterDownHint')}</p>
            <code className="self-start bg-muted px-2 py-1 font-mono text-xs">sudo ./install-updater.sh</code>
            {/* 只有从 2.0.x 升上来、安装目录里缺脚本的部署才用得到。 */}
            <AdvancedSection>
              <p className="text-xs text-muted-foreground">{t('updaterExtractHint')}</p>
              <code className="block bg-muted px-2 py-1 font-mono text-xs break-all">
                {`docker run --rm --entrypoint cat rst-ai-copilot-for-zabbix-gateway:${snap.current} /usr/local/share/rst-zabbix/deploy/install-updater.sh > install-updater.sh && chmod +x install-updater.sh`}
              </code>
            </AdvancedSection>
          </>
        )}
      </div>
    </SettingField>
  )
}

function JobPanel({ snap, offline }: { snap: UpgradeSnapshot; offline: boolean }) {
  const t = useT(onlineUpdateCopy)
  const job = snap.job
  if (!job || (snap.pending && job.state !== 'running')) {
    return (
      <SettingField title={t('jobTitle')}>
        <span className="flex items-center gap-2 text-sm text-muted-foreground">
          <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-3.5 animate-spin" />
          {t('jobPending')}
        </span>
      </SettingField>
    )
  }
  const meta = JOB_STATE[job.state] ?? JOB_STATE.interrupted
  const steps = [...job.steps]
    .filter((s) => s.key !== 'rollback' || s.state !== 'pending')
    .sort((a, b) => STEP_ORDER.indexOf(a.key) - STEP_ORDER.indexOf(b.key))
  const doneCount = steps.filter((s) => s.state === 'done' || s.state === 'skipped').length
  const finishedOk = job.state === 'succeeded' && !offline && snap.current === job.to

  return (
    <SettingField
      title={t('jobTitle')}
      description={t('jobBy', { user: job.requested_by, source: job.source })}
    >
      <div className="flex grow flex-col gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-sm tabular-nums">{t('jobFromTo', { from: job.from, to: job.to })}</span>
          <Badge size="sm" variant={meta.variant}>{t(meta.key)}</Badge>
          {finishedOk && (
            <Button size="sm" variant="outline" className="ms-auto" onClick={() => window.location.reload()}>
              {t('reload')}
            </Button>
          )}
        </div>
        <Timeline value={doneCount}>
          {steps.map((s, i) => (
            <TimelineItem key={s.key} step={i + 1} className="pb-4 last:pb-0">
              <TimelineHeader>
                <TimelineSeparator />
                <TimelineTitle className="flex items-center gap-1.5 text-sm">
                  {t(`step_${s.key}` as OnlineUpdateKey)}
                  {s.state === 'running' && (
                    <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-3.5 animate-spin text-muted-foreground" />
                  )}
                  {s.state === 'failed' && (
                    <HugeiconsIcon icon={Cancel01Icon} strokeWidth={2} className="size-3.5 text-destructive" />
                  )}
                  {s.state === 'done' && (
                    <HugeiconsIcon icon={CheckmarkCircle02Icon} strokeWidth={2} className="size-3.5 text-muted-foreground" />
                  )}
                </TimelineTitle>
                <TimelineIndicator />
              </TimelineHeader>
              {(s.detail || (s.key === 'download' && job.downloaded)) && (
                <TimelineContent className="text-xs break-all">
                  {s.detail || t('downloaded', { size: humanBytes(job.downloaded ?? 0) })}
                </TimelineContent>
              )}
            </TimelineItem>
          ))}
        </Timeline>
        {job.error && (
          <Alert variant="destructive">
            <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
            <AlertDescription><p className="break-all">{job.error}</p></AlertDescription>
          </Alert>
        )}
        {job.backup && <span className="text-xs text-muted-foreground">{t('backupFile', { file: job.backup })}</span>}
      </div>
    </SettingField>
  )
}

/* 离线包：请求体就是发布包本身，签名放在 X-Release-Signature 头里（后端流式落盘）。
   用 XHR 是为了上传进度 —— 发布包有好几百 MB。 */
function OfflineRow({ snap, canStart, primary, onSnap, onStart }: {
  snap: UpgradeSnapshot
  canStart: boolean
  primary: boolean
  onSnap: (s: UpgradeSnapshot) => void
  onStart: (version: string, notes: ReleaseNotes) => void
}) {
  const t = useT(onlineUpdateCopy)
  const bundleRef = useRef<HTMLInputElement>(null)
  const sigRef = useRef<HTMLInputElement>(null)
  const [pct, setPct] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function upload() {
    const bundle = bundleRef.current?.files?.[0]
    const sigFile = sigRef.current?.files?.[0]
    if (!bundle || !sigFile) {
      setError(t('needBoth'))
      return
    }
    setError(null)
    const signature = (await sigFile.text()).trim()
    setPct(0)
    const xhr = new XMLHttpRequest()
    xhr.open('POST', '/api/admin/upgrade/package')
    xhr.withCredentials = true
    xhr.setRequestHeader('Content-Type', 'application/octet-stream')
    xhr.setRequestHeader('X-Release-Signature', signature)
    xhr.setRequestHeader('Accept-Language', uiLocale())
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) setPct(Math.floor((e.loaded / e.total) * 100))
    }
    xhr.onload = () => {
      setPct(null)
      let body: unknown = null
      try { body = JSON.parse(xhr.responseText) } catch { /* 非 JSON */ }
      if (xhr.status >= 200 && xhr.status < 300 && body) {
        onSnap(body as UpgradeSnapshot)
        if (bundleRef.current) bundleRef.current.value = ''
        if (sigRef.current) sigRef.current.value = ''
      } else {
        setError(t('uploadFailed', { reason: apiErrorMessage(body, `HTTP ${xhr.status}`) }))
      }
    }
    xhr.onerror = () => {
      setPct(null)
      setError(t('uploadFailed', { reason: 'network' }))
    }
    xhr.send(bundle)
  }

  async function remove() {
    try {
      onSnap(await adminApi.upgradeDeletePackage())
    } catch (e) {
      const ex = e as ApiError
      toast.error(apiErrorMessage(ex.body, ex.message))
    }
  }

  const up = snap.upload
  return (
    // 连得上外网的服务器用不到离线包：默认收起，已经传了包就展开。
    <div className="px-4 py-3">
      <AdvancedSection label={t('offlineTitle')} defaultOpen={!!up}>
        <div className="flex grow flex-col gap-2">
          <p className="text-xs text-muted-foreground">{t('offlineDesc')}</p>
          {up && <div className="max-h-96 overflow-y-auto" tabIndex={0}><UpdateNotes notes={asNotes(up.notes)} /></div>}
          {up ? (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-sm">{t('uploaded', { v: up.version, size: humanBytes(up.size) })}</span>
              <GatedButton gate="config.manage" size="sm" variant={primary ? 'default' : 'outline'} disabled={!canStart} onClick={() => onStart(up.version, asNotes(up.notes))}>
                <HugeiconsIcon icon={Rocket01Icon} strokeWidth={2} className="size-3.5" />
                {t('useOffline', { v: up.version })}
              </GatedButton>
              <Button size="sm" variant="ghost" onClick={() => void remove()} disabled={!canStart}>
                <HugeiconsIcon icon={Delete02Icon} strokeWidth={2} className="size-3.5" />
                {t('removeUpload')}
              </Button>
            </div>
          ) : (
            <>
              <label className="flex flex-col gap-1 text-xs text-muted-foreground">
                {t('pickBundle')}
                <Input ref={bundleRef} type="file" accept=".tar.gz,.gz" disabled={pct !== null || !snap.configured} />
              </label>
              <label className="flex flex-col gap-1 text-xs text-muted-foreground">
                {t('pickSig')}
                <Input ref={sigRef} type="file" accept=".sig" disabled={pct !== null || !snap.configured} />
              </label>
              {pct !== null && (
                <div className="flex items-center gap-2">
                  <Progress value={pct} className="grow" />
                  <span className="text-xs tabular-nums text-muted-foreground">{t('uploading', { pct })}</span>
                </div>
              )}
              <GatedButton
                gate="config.manage"
                size="sm"
                variant="outline"
                className="self-start"
                disabled={pct !== null || !canStart}
                onClick={() => void upload()}
              >
                <HugeiconsIcon icon={Upload04Icon} strokeWidth={2} className="size-3.5" />
                {t('upload')}
              </GatedButton>
            </>
          )}
          {error && (
            <Alert variant="destructive">
              <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}
        </div>
      </AdvancedSection>
    </div>
  )
}
