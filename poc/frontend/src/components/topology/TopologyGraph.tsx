// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useMemo, type KeyboardEvent } from 'react'

import type { TopoGraph } from '@/lib/api/topology'
import { useT } from '@/lib/i18n'
import { topologyCopy } from '@/locales/topology'
import { EDGE_STYLE, layoutGraph } from './layout'

/*
 * 手画的 SVG：节点几百个以内，用不着图库。颜色全走主题 token（--color-*），
 * 深浅色自动跟随。每个节点是一个可聚焦的按钮（Tab 进入，Enter/空格选中）。
 */

const R = 9
const LABEL_MAX = 16

function clip(s: string) {
  return s.length > LABEL_MAX ? `${s.slice(0, LABEL_MAX - 1)}…` : s
}

export function TopologyGraph({
  graph,
  selected,
  impacted,
  onSelect,
}: {
  graph: TopoGraph
  selected: string | null
  impacted: Set<string>
  onSelect: (id: string) => void
}) {
  const t = useT(topologyCopy)
  const layout = useMemo(() => layoutGraph(graph.nodes, graph.edges), [graph])
  const { pos, width, height } = layout
  const hot = (id: string) => id === selected || impacted.has(id)

  const onKey = (e: KeyboardEvent, id: string) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      onSelect(id)
    }
  }

  return (
    <svg
      role="group"
      aria-label={t('graphAria', { n: graph.nodes.length })}
      viewBox={`0 0 ${width} ${height}`}
      // 按框宽缩放（viewBox + w-full），手机上不再横向滚动；maxWidth 封顶在自然尺寸，大屏不放大。
      preserveAspectRatio="xMidYMin meet"
      style={{ maxWidth: width }}
      className="mx-auto block h-auto w-full select-none"
    >
      <defs>
        <marker id="topo-arrow" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M0,0 L10,5 L0,10 z" fill="var(--color-warning)" />
        </marker>
      </defs>

      <g>
        {graph.edges.map((e) => {
          const a = pos.get(e.source)
          const b = pos.get(e.target)
          if (!a || !b) return null
          const style = EDGE_STYLE[e.kind] ?? EDGE_STYLE.map
          // 有向边画到圆边上，箭头才不会钻进节点里。
          const dx = b.x - a.x
          const dy = b.y - a.y
          const len = Math.hypot(dx, dy) || 1
          const end = e.directed ? { x: b.x - (dx / len) * (R + 2), y: b.y - (dy / len) * (R + 2) } : b
          const lit = hot(e.source) && hot(e.target)
          return (
            <line
              key={`${e.source}-${e.target}-${e.kind}`}
              x1={a.x}
              y1={a.y}
              x2={end.x}
              y2={end.y}
              stroke={lit ? 'var(--color-destructive)' : style.stroke}
              strokeWidth={lit ? 2 : 1.25}
              strokeDasharray={style.dash}
              strokeOpacity={lit ? 1 : 0.7}
              markerEnd={e.directed ? 'url(#topo-arrow)' : undefined}
            >
              {e.via.length > 0 && <title>{e.via.join(', ')}</title>}
            </line>
          )
        })}
      </g>

      <g>
        {graph.nodes.map((n) => {
          const p = pos.get(n.id)
          if (!p) return null
          const isSel = n.id === selected
          const isHit = impacted.has(n.id)
          const fill = isSel ? 'var(--color-primary)' : isHit ? 'var(--color-destructive)' : 'var(--color-card)'
          const stroke = isSel ? 'var(--color-primary)' : isHit ? 'var(--color-destructive)' : 'var(--color-muted-foreground)'
          const label = n.name || n.id
          const base = t(n.enabled ? 'nodeAria' : 'nodeAriaDisabled', { name: label, ip: n.ip ?? '—' })
          return (
            <g
              key={n.id}
              role="button"
              tabIndex={0}
              aria-pressed={isSel}
              aria-label={isHit ? t('nodeAriaImpacted', { base }) : base}
              data-state={isHit ? 'impacted' : undefined}
              transform={`translate(${p.x},${p.y})`}
              onClick={() => onSelect(n.id)}
              onKeyDown={(e) => onKey(e, n.id)}
              className="group cursor-pointer outline-none"
            >
              <circle r={R + 5} fill="none" stroke="var(--color-ring)" strokeWidth={2} className="opacity-0 group-focus-visible:opacity-100" />
              <circle
                r={R}
                fill={fill}
                stroke={stroke}
                strokeWidth={1.5}
                strokeDasharray={n.enabled ? undefined : '2 2'}
                className="transition-[r] group-hover:[r:11]"
              />
              <title>{[label, n.ip].filter(Boolean).join(' · ')}</title>
              <text
                y={R + 14}
                textAnchor="middle"
                fontSize={11}
                fill={n.enabled ? 'var(--color-foreground)' : 'var(--color-muted-foreground)'}
                fontWeight={isSel ? 600 : 400}
              >
                {clip(label)}
              </text>
            </g>
          )
        })}
      </g>
    </svg>
  )
}
