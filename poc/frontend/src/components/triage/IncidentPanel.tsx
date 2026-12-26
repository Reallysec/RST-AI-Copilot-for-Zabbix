// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { ReactNode } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { AlertCircleIcon, ArrowRight01Icon, HierarchyIcon, RouterIcon } from '@hugeicons/core-free-icons'

import { useT } from '@/lib/i18n'
import { fmtTime } from '@/lib/triageView'
import type { TriageIncident } from '@/lib/api/triage'
import { triageCopy, type TriageKey } from '@/locales/triage'
import { SeverityBadge } from '@/components/severity-badge'
import { HintTip } from '@/components/hint-tip'
import { Badge } from '@/components/reui/badge'
import { Frame, FrameDescription, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { Button } from '@/components/ui/button'

/*
 * 告警风暴 → 根因设备。后端（correlation.py）把同一时段里有依赖 / LLDP 邻接 / 同组关系
 * 的设备故障并成一起「事件」，选出根因设备，下游设备的分组不再单独评分。
 * 这一块回答值班员最先要问的三件事：哪台是根、压了多少、还有谁可能跟着倒。
 */

const SHOW = 12

function HostChips({ hosts, tone }: { hosts: string[]; tone: 'outline' | 'warning-light' }) {
  const t = useT(triageCopy)
  return (
    <div className="flex flex-wrap gap-1.5">
      {hosts.slice(0, SHOW).map((h) => (
        <Badge key={h} size="sm" variant={tone} className="font-mono">{h}</Badge>
      ))}
      {hosts.length > SHOW && (
        <span className="font-mono text-11 text-muted-foreground">{t('incMore', { n: hosts.length - SHOW })}</span>
      )}
    </div>
  )
}

function Stat({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-xs text-muted-foreground">{label}</span>
      <span className="text-lg font-semibold tabular-nums tracking-tight">{value}</span>
    </div>
  )
}

function Section({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      <span className="flex items-center gap-1 text-xs font-medium text-muted-foreground">
        {label}
        {hint && <HintTip text={hint} />}
      </span>
      {children}
    </div>
  )
}

export function IncidentPanel({
  incidents, collapsedClusters, onOpenRoot,
}: {
  incidents: TriageIncident[]
  collapsedClusters: number
  /** 打开根因分组的详情；没有已评分的根因分组时为 null。 */
  onOpenRoot: (inc: TriageIncident) => void
}) {
  const t = useT(triageCopy)
  if (incidents.length === 0) return null
  return (
    <section aria-label={t('secIncidents')}>
      <Frame dense spacing="sm" className="w-full min-w-0">
        <FrameHeader>
          <FrameTitle className="flex items-center gap-2">
            <HugeiconsIcon icon={HierarchyIcon} strokeWidth={2} className="size-4" aria-hidden="true" />
            {t('incidentsTitle')}
          </FrameTitle>
          <FrameDescription className="text-xs">
            {t('incidentsDesc', { n: incidents.length, m: collapsedClusters })}
          </FrameDescription>
        </FrameHeader>
        {incidents.map((inc) => {
          const basisKey = `basis_${inc.basis}` as TriageKey
          const basis = ['dependency', 'lldp', 'group'].includes(inc.basis) ? t(basisKey) : inc.basis
          const atRisk = inc.blast_radius?.at_risk_neighbours ?? []
          const groups = inc.blast_radius?.host_groups ?? []
          return (
            <FramePanel key={inc.incident_id} className="flex flex-col gap-4 bg-card shadow-none!">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="flex min-w-0 flex-col gap-1.5">
                  <span className="text-xs text-muted-foreground">{t('incRootDevice')}</span>
                  <span className="flex flex-wrap items-center gap-2">
                    <HugeiconsIcon icon={RouterIcon} strokeWidth={2} className="size-4 text-destructive" aria-hidden="true" />
                    <code className="font-mono text-sm font-semibold">{inc.root.host}</code>
                    <SeverityBadge severity={inc.severity ?? inc.max_severity} />
                    <Badge size="sm" variant="secondary">{t('incBasis')} · {basis}</Badge>
                    <Badge size="sm" variant="outline">{t('incConfidence', { pct: Math.round((inc.confidence ?? 0) * 100) })}</Badge>
                  </span>
                  <span className="font-mono text-11 text-muted-foreground">
                    {t('incWindow')} {fmtTime(inc.first_seen)} → {fmtTime(inc.last_seen)}
                  </span>
                </div>
                {inc.root_cluster_ids.length > 0 && (
                  <Button size="sm" variant="outline" onClick={() => onOpenRoot(inc)}>
                    {t('incShowRootCluster')}
                    <HugeiconsIcon icon={ArrowRight01Icon} strokeWidth={2} className="size-3.5" />
                  </Button>
                )}
              </div>

              <div className="grid grid-cols-3 gap-4 sm:max-w-md">
                <Stat label={t('incHostsAffected')} value={inc.hosts_affected} />
                <Stat label={t('incCollapsed')} value={inc.collapsed_alerts} />
                <Stat label={t('incEvents')} value={inc.event_count} />
              </div>

              {inc.root.problems?.length > 0 && (
                <Section label={t('incRootProblems')}>
                  <ul className="flex flex-col gap-0.5 text-13">
                    {inc.root.problems.map((p) => (
                      <li key={p} className="flex items-start gap-1.5">
                        <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
                        <span className="min-w-0 break-words">{p}</span>
                      </li>
                    ))}
                  </ul>
                </Section>
              )}

              {inc.symptom_hosts.length > 0 && (
                <Section label={t('incSymptomHosts', { n: inc.symptom_hosts.length })}>
                  <HostChips hosts={inc.symptom_hosts} tone="outline" />
                </Section>
              )}

              {atRisk.length > 0 && (
                <Section label={t('incAtRisk', { n: atRisk.length })} hint={t('incAtRiskHint')}>
                  <HostChips hosts={atRisk} tone="warning-light" />
                </Section>
              )}

              {groups.length > 0 && (
                <Section label={t('incGroups')}>
                  <p className="text-13 text-muted-foreground">{groups.join(' · ')}</p>
                </Section>
              )}
            </FramePanel>
          )
        })}
      </Frame>
    </section>
  )
}
