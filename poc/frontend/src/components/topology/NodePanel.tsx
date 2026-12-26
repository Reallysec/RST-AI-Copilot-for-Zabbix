// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useRef, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { Cancel01Icon, LinkSquare02Icon, Loading03Icon } from '@hugeicons/core-free-icons'

import { GatedButton } from '@/components/gated-button'
import { HintTip } from '@/components/hint-tip'
import { useCan } from '@/lib/auth'
import type { ApiError } from '@/lib/api'
import {
  topologyApi, type DiagPrepare, type DiagResult, type TopoHostDetail, type TopoImpact,
} from '@/lib/api/topology'
import { useT, uiLocale } from '@/lib/i18n'
import { severityBadgeVariant, severityLabel } from '@/lib/severity'
import { topologyCopy, type TopologyKey } from '@/locales/topology'
import { BlockError, BlockLoading } from '@/components/shared/block-states'
import { Badge } from '@/components/reui/badge'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { Separator } from '@/components/ui/separator'

/*
 * 选中设备的详情：状态、当前故障、在 Zabbix 中打开、影响面、远程诊断。
 * 影响面由页面拿（图上也要高亮），这里只负责展示。
 */

function fmtClock(clock: string) {
  const n = Number(clock)
  return Number.isFinite(n) && n > 0 ? new Date(n * 1000).toLocaleString(uiLocale()) : '—'
}

export function NodePanel({
  hostid,
  impact,
  impactLoading,
  impactError,
  onClose,
}: {
  hostid: string
  impact: TopoImpact | null
  impactLoading: boolean
  impactError: string | null
  onClose: () => void
}) {
  const t = useT(topologyCopy)
  // 「没配核心设备」的提示里有环境变量名，只对能改配置的人有用。
  const canConfigure = useCan('config.manage')
  const [detail, setDetail] = useState<TopoHostDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let live = true
    setLoading(true)
    setError(null)
    setDetail(null)
    topologyApi
      .host(hostid)
      .then((d) => live && setDetail(d))
      .catch((e) => live && setError((e as ApiError).message || t('errHost')))
      .finally(() => live && setLoading(false))
    return () => {
      live = false
    }
  }, [hostid, t])

  const h = detail?.host
  const ip = detail?.interfaces.find((i) => String(i.main) === '1')?.ip ?? detail?.interfaces[0]?.ip

  return (
    <Frame spacing="sm" className="min-w-0">
      <FrameHeader className="flex flex-row items-start justify-between gap-2">
        <div className="min-w-0">
          <FrameTitle className="truncate">{h?.name ?? hostid}</FrameTitle>
          {ip && <p className="font-mono text-xs text-muted-foreground">{ip}</p>}
        </div>
        <Button variant="ghost" size="icon-sm" aria-label={t('closeDetail')} onClick={onClose}>
          <HugeiconsIcon icon={Cancel01Icon} strokeWidth={2} className="size-4" />
        </Button>
      </FrameHeader>
      <FramePanel className="flex flex-col gap-4">
        {loading && <BlockLoading className="py-6" />}
        {error && <BlockError message={error} />}

        {detail && h && (
          <>
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge size="sm" variant={h.enabled ? 'success-light' : 'secondary'}>
                {h.enabled ? t('hostEnabled') : t('hostDisabled')}
              </Badge>
              {h.in_maintenance && <Badge size="sm" variant="info-light">{t('hostMaintenance')}</Badge>}
              {detail.groups.map((g) => (
                <Badge key={g} size="sm" variant="outline">{g}</Badge>
              ))}
            </div>
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" size="sm" render={<a href={detail.links.problems_url} target="_blank" rel="noreferrer" />}>
                <HugeiconsIcon icon={LinkSquare02Icon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
                {t('openProblems')}
              </Button>
              <Button variant="ghost" size="sm" render={<a href={detail.links.latest_url} target="_blank" rel="noreferrer" />}>
                <HugeiconsIcon icon={LinkSquare02Icon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
                {t('openLatest')}
              </Button>
            </div>
          </>
        )}

        <Separator />
        <section aria-label={t('secImpact')} className="flex flex-col gap-2">
          <h3 className="text-sm font-medium">{t('secImpact')}</h3>
          {impactLoading && <p className="text-sm text-muted-foreground">{t('impactLoading')}</p>}
          {impactError && <p className="text-sm text-destructive">{impactError}</p>}
          {impact && !impactLoading && (
            impact.count === 0 ? (
              <p className="text-sm text-muted-foreground">{t('impactNone')}</p>
            ) : (
              <>
                <p className="flex items-center gap-1 text-sm">
                  {t('impactCount', { n: impact.count })}
                  {impact.roots.length === 0 && canConfigure && <HintTip text={t('impactRootsHint')} />}
                </p>
                <ul className="flex max-h-40 flex-col gap-1 overflow-auto text-xs">
                  {impact.impacted.map((i) => (
                    <li key={i.hostid} className="flex items-center justify-between gap-2">
                      <span className="truncate font-mono">{i.name}</span>
                      <span className="shrink-0 text-muted-foreground">
                        {i.via === 'link' ? t('impactViaLink') : t('impactViaDependency')}
                      </span>
                    </li>
                  ))}
                </ul>
              </>
            )
          )}
        </section>

        {detail && (
          <>
            <Separator />
            <section aria-label={t('secProblems')} className="flex flex-col gap-2">
              <h3 className="text-sm font-medium">{t('secProblems')}</h3>
              {detail.problems.length === 0 ? (
                <p className="text-sm text-muted-foreground">{t('problemsNone')}</p>
              ) : (
                <ul className="flex flex-col gap-2">
                  {detail.problems.map((p) => (
                    <li key={p.eventid} className="flex flex-col gap-0.5">
                      <div className="flex items-center gap-1.5">
                        <Badge size="sm" variant={severityBadgeVariant(p.severity_name)}>
                          {severityLabel(p.severity_name)}
                        </Badge>
                        {String(p.acknowledged) === '1' && (
                          <span className="text-xs text-muted-foreground">{t('problemAcked')}</span>
                        )}
                      </div>
                      <span className="text-sm">{p.name}</span>
                      <span className="text-xs text-muted-foreground">{fmtClock(p.clock)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </>
        )}

        <Separator />
        <Diagnostics hostid={hostid} />
      </FramePanel>
    </Frame>
  )
}

/* 远程诊断：两步。先 prepare 拿到预览和一次性确认令牌，人确认后再执行。 */
function Diagnostics({ hostid }: { hostid: string }) {
  const t = useT(topologyCopy)
  const [actions, setActions] = useState<string[] | null>(null)
  const [actionsError, setActionsError] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [pending, setPending] = useState<DiagPrepare | null>(null)
  const [result, setResult] = useState<DiagResult | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    topologyApi
      .diagActions()
      .then((r) => setActions(r.actions.map((a) => a.action)))
      .catch((e) => setActionsError((e as ApiError).message || t('diagUnavailable')))
  }, [t])

  // 换设备时清掉上一台的输出和未确认的令牌；代次 +1，上一台还在飞的诊断回来也不认。
  const hostGen = useRef(0)
  useEffect(() => {
    hostGen.current++
    setPending(null)
    setResult(null)
    setError(null)
    setBusy(null)
  }, [hostid])

  const label = (a: string) => {
    const key = `diag_${a}` as TopologyKey
    const s = t(key)
    return s === key ? a : s
  }

  async function prepare(action: string) {
    const gen = hostGen.current
    setBusy(action)
    setError(null)
    setResult(null)
    try {
      const p = await topologyApi.diagPrepare(action, hostid)
      if (gen === hostGen.current) setPending(p)
    } catch (e) {
      if (gen === hostGen.current) setError((e as ApiError).message || t('errDiag'))
    } finally {
      if (gen === hostGen.current) setBusy(null)
    }
  }

  async function run() {
    if (!pending) return
    const p = pending
    const gen = hostGen.current
    setPending(null)
    setBusy(p.action)
    try {
      // 令牌绑定的是 prepare 时那台设备；用它自己的 hostid，别用此刻选中的那台。
      const r = await topologyApi.diagRun(p.action, p.host.hostid, p.confirm_token)
      if (gen === hostGen.current) setResult(r)
    } catch (e) {
      if (gen === hostGen.current) setError((e as ApiError).message || t('errDiag'))
    } finally {
      if (gen === hostGen.current) setBusy(null)
    }
  }

  return (
    <section aria-label={t('secDiag')} className="flex flex-col gap-2">
      <h3 className="text-sm font-medium">{t('secDiag')}</h3>
      {actionsError && <p className="text-sm text-destructive">{actionsError}</p>}
      {actions && (
        <div className="flex flex-wrap gap-2">
          {actions.map((a) => (
            <GatedButton key={a} gate="script.execute" variant="outline" size="sm" disabled={busy !== null} onClick={() => void prepare(a)}>
              {busy === a && <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-3.5 animate-spin" aria-hidden="true" />}
              {label(a)}
            </GatedButton>
          ))}
        </div>
      )}
      <div aria-live="polite" className="flex flex-col gap-2">
        {error && <p className="text-sm text-destructive">{error}</p>}
        {result && (
          <div className="flex flex-col gap-1">
            <span className="text-xs text-muted-foreground">
              {t('diagOutput', { action: label(result.action), host: result.host })}
            </span>
            <pre className="max-h-64 overflow-auto rounded-lg bg-muted/50 px-3 py-2 font-mono text-11 leading-[1.5] whitespace-pre-wrap">
              {result.output || t('diagEmptyOutput')}
            </pre>
          </div>
        )}
      </div>

      <AlertDialog open={pending !== null} onOpenChange={(open) => !open && setPending(null)}>
        <AlertDialogContent>
          {pending && (
            <>
              <AlertDialogHeader>
                <AlertDialogTitle>{t('diagConfirmTitle', { script: pending.script })}</AlertDialogTitle>
                <AlertDialogDescription>
                  {t('diagConfirmBody', {
                    script: pending.script,
                    runs_on: pending.runs_on,
                    host: pending.host.name,
                    ip: pending.host.ip ?? '—',
                  })}{' '}
                  {t('diagConfirmExpires', { s: pending.expires_in })}
                </AlertDialogDescription>
              </AlertDialogHeader>
              <AlertDialogFooter>
                <AlertDialogCancel>{t('diagCancel')}</AlertDialogCancel>
                <AlertDialogAction onClick={() => void run()}>{t('diagRun')}</AlertDialogAction>
              </AlertDialogFooter>
            </>
          )}
        </AlertDialogContent>
      </AlertDialog>
    </section>
  )
}
