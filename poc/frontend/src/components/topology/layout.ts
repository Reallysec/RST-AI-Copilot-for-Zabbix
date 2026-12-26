// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { EdgeKind, TopoEdge, TopoNode } from '@/lib/api/topology'

/*
 * 确定性分层布局：同一张图每次画出来都一样，运维记得住「核心在上面」。
 *
 * - 按所有边（物理链路 + 触发器依赖，不分方向）求连通分量。
 * - 每个分量取度数最大的节点当根（网络里通常是核心）；平手按 id。
 * - 从根 BFS 分层，同层按父节点的位置、再按名字排，分量左右并排，各层居中。
 * - 孤立节点（没有任何边）在最下面排成网格 —— 很多 Zabbix 里多数主机没有链路数据。
 *
 * ponytail: 纯分层 + BFS 顺序，不做交叉最小化。几百个节点以内够看；更大或更密的
 * 图换 @xyflow/react + elkjs。
 */

/** 边的样式按来源区分；颜色全是主题 token。 */
export const EDGE_STYLE: Record<EdgeKind, { stroke: string; dash?: string }> = {
  map: { stroke: 'var(--color-muted-foreground)' },
  lldp: { stroke: 'var(--color-info)' },
  cdp: { stroke: 'var(--color-info)', dash: '2 3' },
  dependency: { stroke: 'var(--color-warning)', dash: '6 4' },
}

export const COL_W = 120
export const ROW_H = 96
export const PAD = 48
const GRID_COLS_MIN = 6

export interface Point {
  x: number
  y: number
}

export interface Layout {
  pos: Map<string, Point>
  width: number
  height: number
}

const byId = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0)

export function layoutGraph(nodes: TopoNode[], edges: TopoEdge[]): Layout {
  const name = new Map(nodes.map((n) => [n.id, n.name || n.id]))
  const adj = new Map<string, Set<string>>(nodes.map((n) => [n.id, new Set()]))
  for (const e of edges) {
    if (!adj.has(e.source) || !adj.has(e.target) || e.source === e.target) continue
    adj.get(e.source)!.add(e.target)
    adj.get(e.target)!.add(e.source)
  }

  const ids = nodes.map((n) => n.id).sort(byId)
  const seen = new Set<string>()
  const components: string[][] = []
  const isolated: string[] = []
  for (const id of ids) {
    if (seen.has(id)) continue
    if (adj.get(id)!.size === 0) {
      seen.add(id)
      isolated.push(id)
      continue
    }
    const comp: string[] = []
    const stack = [id]
    seen.add(id)
    while (stack.length) {
      const cur = stack.pop()!
      comp.push(cur)
      for (const nb of adj.get(cur)!) if (!seen.has(nb)) { seen.add(nb); stack.push(nb) }
    }
    components.push(comp)
  }
  // 大分量在左。
  components.sort((a, b) => b.length - a.length || byId(a.slice().sort(byId)[0], b.slice().sort(byId)[0]))

  const pos = new Map<string, Point>()
  let offsetX = PAD
  let maxLayers = 0

  for (const comp of components) {
    const root = comp.slice().sort((a, b) => adj.get(b)!.size - adj.get(a)!.size || byId(a, b))[0]

    const layers: string[][] = [[root]]
    const placed = new Set([root])
    while (true) {
      const next: string[] = []
      for (const p of layers[layers.length - 1]) {
        const kids = [...adj.get(p)!]
          .filter((k) => !placed.has(k))
          .sort((a, b) => byId(name.get(a)!, name.get(b)!) || byId(a, b))
        for (const k of kids) { placed.add(k); next.push(k) }
      }
      if (!next.length) break
      layers.push(next)
    }

    const span = Math.max(...layers.map((l) => l.length))
    layers.forEach((layer, depth) => {
      const shift = ((span - layer.length) * COL_W) / 2
      layer.forEach((id, i) => pos.set(id, { x: offsetX + shift + i * COL_W, y: PAD + depth * ROW_H }))
    })
    offsetX += span * COL_W
    maxLayers = Math.max(maxLayers, layers.length)
  }

  const graphWidth = offsetX - PAD
  const cols = Math.max(GRID_COLS_MIN, Math.floor(graphWidth / COL_W))
  const gridTop = PAD + maxLayers * ROW_H + (components.length ? ROW_H / 2 : 0)
  isolated
    .sort((a, b) => byId(name.get(a)!, name.get(b)!) || byId(a, b))
    .forEach((id, i) => pos.set(id, { x: PAD + (i % cols) * COL_W, y: gridTop + Math.floor(i / cols) * ROW_H }))

  const xs = [...pos.values()].map((p) => p.x)
  const ys = [...pos.values()].map((p) => p.y)
  return {
    pos,
    width: xs.length ? Math.max(...xs) + PAD + COL_W / 2 : 0,
    height: ys.length ? Math.max(...ys) + PAD : 0,
  }
}
