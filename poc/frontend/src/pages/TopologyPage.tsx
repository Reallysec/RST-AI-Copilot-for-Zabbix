// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { HierarchySquare01Icon, Loading03Icon, RefreshIcon, TriangleAlertIcon } from '@hugeicons/core-free-icons'

import type { ApiError } from '@/lib/api'
import { topologyApi, type EdgeKind, type TopoGraph, type TopoImpact } from '@/lib/api/topology'
import { useT } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { topologyCopy, type TopologyKey } from '@/locales/topology'
import { HintTip } from '@/components/hint-tip'
import { NodePanel } from '@/components/topology/NodePanel'
import { TopologyGraph } from '@/components/topology/TopologyGraph'
import { EDGE_STYLE } from '@/components/topology/layout'
import { BlockLoading } from '@/components/shared/block-states'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Frame, FramePanel } from '@/components/reui/frame'
import { PageHeader } from '@/components/shell/page-header'
import { Button } from '@/components/ui/button'
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'

/*
 * 网络拓扑 —— Zabbix 地图连线、LLDP/CDP 邻居、触发器依赖拼成的一张图。点设备看
 * 当前故障和影响面（宕机后哪些设备跟着断），并可经 Zabbix server/proxy 发起
 * ping/traceroute（operator 才能执行，两步确认）。全部只读 Zabbix，除了诊断脚本。
 */

const ALL = '__all__'

const EDGE_LABEL: Record<EdgeKind, TopologyKey> = {
  map: 'edgeMap',
  lldp: 'edgeLldp',
  cdp: 'edgeCdp',
  dependency: 'edgeDependency',
}

export function TopologyPage() {
  const t = useT(topologyCopy)
  const [groups, setGroups] = useState<string[]>([])
  const [group, setGroup] = useState('')
  const [graph, setGraph] = useState<TopoGraph | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<string | null>(null)
  const [impact, setImpact] = useState<TopoImpact | null>(null)
  const [impactLoading, setImpactLoading] = useState(false)
  const [impactError, setImpactError] = useState<string | null>(null)
  const impactReq = useRef(0)

  useEffect(() => {
    // 主机组列表只是筛选项，取不到就只有「全部」。
    topologyApi.groups().then(setGroups).catch(() => setGroups([]))
  }, [])

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    setSelected(null)
    setImpact(null)
    try {
      setGraph(await topologyApi.graph(group || undefined))
    } catch (e) {
      setGraph(null)
      setError((e as ApiError).message || t('errLoad'))
    } finally {
      setLoading(false)
    }
  }, [group, t])

  useEffect(() => {
    void load()
  }, [load])

  const select = useCallback(
    async (id: string) => {
      setSelected(id)
      setImpact(null)
      setImpactError(null)
      setImpactLoading(true)
      // 连点几台时只认最后一台的结果。
      const req = ++impactReq.current
      try {
        const r = await topologyApi.impact(id, group || undefined)
        if (req === impactReq.current) setImpact(r)
      } catch (e) {
        if (req === impactReq.current) setImpactError((e as ApiError).message || t('errImpact'))
      } finally {
        if (req === impactReq.current) setImpactLoading(false)
      }
    },
    [group, t],
  )

  const close = () => {
    impactReq.current++
    setSelected(null)
    setImpact(null)
    setImpactLoading(false)
  }

  const impacted = useMemo(() => new Set(impact?.impacted.map((i) => i.hostid) ?? []), [impact])
  const isolated = useMemo(() => {
    if (!graph) return 0
    const linked = new Set(graph.edges.flatMap((e) => [e.source, e.target]))
    return graph.nodes.filter((n) => !linked.has(n.id)).length
  }, [graph])
  const kinds = useMemo(() => [...new Set(graph?.edges.map((e) => e.kind) ?? [])], [graph])

  return (
    <div className="@container flex w-full flex-col gap-5">
      <PageHeader
        title={t('title')}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Select value={group || ALL} onValueChange={(v) => setGroup(v === ALL ? '' : String(v))}>
              <SelectTrigger className="w-[200px]" aria-label={t('groupAria')}>
                <SelectValue>{(v) => (v === ALL ? t('groupAll') : String(v))}</SelectValue>
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL}>{t('groupAll')}</SelectItem>
                {groups.map((g) => (
                  <SelectItem key={g} value={g}>{g}</SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button variant="outline" onClick={() => void load()} disabled={loading}>
              <HugeiconsIcon
                icon={loading ? Loading03Icon : RefreshIcon}
                strokeWidth={2}
                className={cn('size-4', loading && 'animate-spin')}
                aria-hidden="true"
              />
              {t('refresh')}
            </Button>
          </div>
        }
      />

      {error && (
        <Alert variant="destructive">
          <HugeiconsIcon icon={TriangleAlertIcon} strokeWidth={2} className="size-4" aria-hidden="true" />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {loading ? (
        <BlockLoading />
      ) : graph && graph.nodes.length === 0 ? (
        <Empty className="border border-dashed">
          <EmptyHeader>
            <EmptyMedia variant="icon">
              <HugeiconsIcon icon={HierarchySquare01Icon} strokeWidth={2} />
            </EmptyMedia>
            <EmptyTitle>{t('emptyTitle')}</EmptyTitle>
            <EmptyDescription>{t('emptyDesc')}</EmptyDescription>
          </EmptyHeader>
        </Empty>
      ) : graph ? (
        <div className="grid items-start gap-5 @5xl:grid-cols-[minmax(0,1fr)_340px]">
          <div className="flex min-w-0 flex-col gap-3">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
              <span className="tabular-nums">{t('statNodes', { n: graph.nodes.length })}</span>
              {graph.edges.length === 0 ? (
                <span className="inline-flex items-center gap-1">
                  {t('noLinks')}
                  <HintTip text={t('noLinksHint')} />
                </span>
              ) : (
                <span className="tabular-nums">{t('statEdges', { n: graph.edges.length })}</span>
              )}
              {isolated > 0 && <span className="tabular-nums">{t('statIsolated', { n: isolated })}</span>}
              <Legend kinds={kinds} />
            </div>
            <Frame spacing="sm" className="min-w-0">
              <FramePanel className="max-h-[70vh] overflow-auto p-0!">
                <TopologyGraph graph={graph} selected={selected} impacted={impacted} onSelect={(id) => void select(id)} />
              </FramePanel>
            </Frame>
          </div>
          <div className="min-w-0 @5xl:sticky @5xl:top-4">
            {selected ? (
              <NodePanel
                hostid={selected}
                impact={impact}
                impactLoading={impactLoading}
                impactError={impactError}
                onClose={close}
              />
            ) : (
              <Empty className="border border-dashed">
                <EmptyHeader>
                  <EmptyTitle>{t('pickNode')}</EmptyTitle>
                  <EmptyDescription>{t('pickNodeDesc')}</EmptyDescription>
                </EmptyHeader>
              </Empty>
            )}
          </div>
        </div>
      ) : null}
    </div>
  )
}

function Legend({ kinds }: { kinds: EdgeKind[] }) {
  const t = useT(topologyCopy)
  return (
    <span role="group" className="flex flex-wrap items-center gap-x-3 gap-y-1" aria-label={t('legendTitle')}>
      {kinds.map((k) => (
        <span key={k} className="inline-flex items-center gap-1">
          <svg width="22" height="6" aria-hidden="true">
            <line x1="0" y1="3" x2="22" y2="3" stroke={EDGE_STYLE[k].stroke} strokeWidth="1.5" strokeDasharray={EDGE_STYLE[k].dash} />
          </svg>
          {t(EDGE_LABEL[k])}
        </span>
      ))}
      <span className="inline-flex items-center gap-1">
        <span className="size-2.5 rounded-full bg-primary" aria-hidden="true" />
        {t('legendSelected')}
      </span>
      <span className="inline-flex items-center gap-1">
        <span className="size-2.5 rounded-full bg-destructive" aria-hidden="true" />
        {t('legendImpacted')}
      </span>
      <span className="inline-flex items-center gap-1">
        <span className="size-2.5 rounded-full border border-dashed border-muted-foreground" aria-hidden="true" />
        {t('legendDisabled')}
      </span>
    </span>
  )
}
