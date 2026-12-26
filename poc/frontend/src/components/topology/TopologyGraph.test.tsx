// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'

import type { TopoGraph } from '@/lib/api/topology'
import { TopologyGraph } from './TopologyGraph'

// Found live: on a phone the graph kept its natural pixel width and the frame
// scrolled sideways. It must scale to the frame width through its viewBox.
describe('TopologyGraph sizing', () => {
  it('scales to the frame width instead of a fixed pixel width', () => {
    const nodes = Array.from({ length: 30 }, (_, i) => ({ id: String(i), name: `sw-${i}`, ip: null, enabled: true }))
    const graph = { nodes, edges: [] } as unknown as TopoGraph
    const html = renderToStaticMarkup(
      <TopologyGraph graph={graph} selected={null} impacted={new Set()} onSelect={() => {}} />,
    )
    const svg = html.slice(0, html.indexOf('>'))
    expect(svg).toMatch(/viewBox="0 0 \d+ \d+"/)
    expect(svg).toContain('w-full')
    expect(svg).not.toMatch(/ width="\d+"/)
    expect(svg).toMatch(/max-width:\s*\d+px/)
  })
})
