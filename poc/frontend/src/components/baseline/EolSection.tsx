// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { HugeiconsIcon } from '@hugeicons/react'
import { CheckmarkCircle02Icon, HelpCircleIcon, InformationCircleIcon, TriangleAlertIcon } from '@hugeicons/core-free-icons'

import type { BaselineRunSummary } from '@/lib/api/baseline'
import { useT } from '@/lib/i18n'
import { baselineCopy } from '@/locales/baseline'
import { MetricGrid } from '@/components/metric-grid'
import { HintTip } from '@/components/hint-tip'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import { Frame, FramePanel } from '@/components/reui/frame'
import { VERDICT_STYLE, verdictLabel } from './verdictStyle'

/*
 * 设备 EOL / 固件。数据是最近一轮基线的 summary.eol：计数 + 未通过的设备（后端
 * 只列非 pass 的，最多 200 台）。EOL 目录是种子数据，条目默认 verified=false ——
 * 用到这种条目的判定在行上挂「目录待核实」，免得有人拿没核实的日期去报替换预算。
 */
export function EolSection({ summary }: { summary: BaselineRunSummary | null }) {
  const t = useT(baselineCopy)
  if (!summary) {
    return <p className="py-10 text-center text-sm text-muted-foreground">{t('eolNoRun')}</p>
  }
  const eol = summary.eol
  const counts = eol?.counts ?? {}
  const hosts = eol?.hosts ?? []
  const oldRun = hosts.length > 0 && hosts.every((h) => h.device === undefined)

  return (
    <div className="flex min-w-0 flex-col gap-5">
      <MetricGrid
        cards={[
          {
            title: t('eolKpiFail'),
            detail: t('eolKpiFailLabel'),
            value: String(counts.fail ?? 0),
            tone: (counts.fail ?? 0) > 0 ? 'destructive' : undefined,
            icon: <HugeiconsIcon icon={TriangleAlertIcon} strokeWidth={2} aria-hidden="true" />,
          },
          {
            title: t('eolKpiManual'),
            detail: t('eolKpiManualLabel'),
            value: String((counts.manual_review ?? 0) + (counts.error ?? 0)),
            icon: <HugeiconsIcon icon={HelpCircleIcon} strokeWidth={2} aria-hidden="true" />,
          },
          {
            title: t('eolKpiPass'),
            detail: t('eolKpiPassLabel'),
            value: String(counts.pass ?? 0),
            icon: <HugeiconsIcon icon={CheckmarkCircle02Icon} strokeWidth={2} aria-hidden="true" />,
          },
        ]}
      />

      {oldRun && (
        <Alert variant="info">
          <HugeiconsIcon icon={InformationCircleIcon} strokeWidth={2} className="size-4" aria-hidden="true" />
          <AlertDescription>{t('eolOldRun')}</AlertDescription>
        </Alert>
      )}

      <Frame dense spacing="sm" className="overflow-hidden">
        <FramePanel className="p-0 shadow-none">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-border text-xs text-muted-foreground">
                <tr>
                  <th scope="col" className="px-3 py-2 font-medium">{t('colHost')}</th>
                  <th scope="col" className="px-3 py-2 font-medium">
                    <span className="inline-flex items-center gap-1">
                      {t('eolColDevice')}
                      <HintTip text={t('eolDesc')} />
                    </span>
                  </th>
                  <th scope="col" className="px-3 py-2 font-medium">{t('colVerdict')}</th>
                  <th scope="col" className="px-3 py-2 font-medium">{t('colActual')}</th>
                </tr>
              </thead>
              <tbody>
                {hosts.map((h) => {
                  const dev = h.device
                  const label = dev ? [dev.vendor, dev.model, dev.version].filter(Boolean).join(' ') : ''
                  return (
                    <tr key={h.hostid} className="border-b border-border hover:bg-muted/50">
                      <td className="px-3 py-2 font-mono text-xs">{h.host}</td>
                      <td className="px-3 py-2 font-mono text-xs text-muted-foreground">{label || '—'}</td>
                      <td className="px-3 py-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge size="sm" variant={(VERDICT_STYLE[h.verdict] ?? VERDICT_STYLE.error).variant}>
                            {verdictLabel(h.verdict)}
                          </Badge>
                          {h.unverified && (
                            <span className="inline-flex items-center gap-1">
                              <Badge size="sm" variant="warning-outline">{t('eolUnverified')}</Badge>
                              <HintTip text={t('eolUnverifiedHint')} />
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="px-3 py-2 text-xs text-muted-foreground">{h.actual}</td>
                    </tr>
                  )
                })}
                {hosts.length === 0 && (
                  <tr>
                    <td colSpan={4} className="px-3 py-10 text-center text-sm text-muted-foreground">
                      {t('eolEmpty')}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </FramePanel>
      </Frame>

      <p className="text-xs text-muted-foreground">{t('eolCatalogNote')}</p>
    </div>
  )
}
