// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import type { TopoEdge, TopoNode } from '@/lib/api/topology'
import { layoutGraph } from './layout'

const node = (id: string, name = id): TopoNode => ({ id, name, ip: null, enabled: true })
const link = (a: string, b: string): TopoEdge => ({ source: a, target: b, kind: 'lldp', directed: false, via: [] })
const dep = (a: string, b: string): TopoEdge => ({ source: a, target: b, kind: 'dependency', directed: true, via: [] })

describe('layoutGraph', () => {
  // core(1) ── dist(2) ── acc(3), dist ── acc2(5); srv(6) depends on acc(3); lonely(9)
  const nodes = ['1', '2', '3', '5', '6', '9'].map((i) => node(i))
  const edges = [link('1', '2'), link('2', '3'), link('2', '5'), dep('3', '6')]

  it('puts the highest-degree node of a component on top and layers by BFS', () => {
    const { pos } = layoutGraph(nodes, edges)
    expect(pos.get('2')!.y).toBeLessThan(pos.get('1')!.y)
    expect(pos.get('1')!.y).toBe(pos.get('3')!.y)
    expect(pos.get('6')!.y).toBeGreaterThan(pos.get('3')!.y)
  })

  it('places isolated hosts below every component', () => {
    const { pos } = layoutGraph(nodes, edges)
    const maxGraphY = Math.max(...['1', '2', '3', '5', '6'].map((i) => pos.get(i)!.y))
    expect(pos.get('9')!.y).toBeGreaterThan(maxGraphY)
  })

  it('is deterministic regardless of input order', () => {
    const a = layoutGraph(nodes, edges)
    const b = layoutGraph([...nodes].reverse(), [...edges].reverse())
    expect([...b.pos.entries()].sort()).toEqual([...a.pos.entries()].sort())
  })

  it('ignores edges to unknown nodes and handles an empty graph', () => {
    expect(layoutGraph([], []).width).toBe(0)
    const { pos } = layoutGraph([node('a')], [link('a', 'ghost')])
    expect(pos.has('a')).toBe(true)
  })
})
