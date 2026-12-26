// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { request } from '@/lib/api'

/* 拓扑 + 远程诊断 —— backend/topology_routes.py、topology.py、diagnostics_routes.py。 */

export type EdgeKind = 'map' | 'lldp' | 'cdp' | 'dependency'

export interface TopoNode {
  id: string
  name: string
  ip: string | null
  enabled: boolean
}

export interface TopoEdge {
  source: string
  target: string
  kind: EdgeKind
  /** dependency 有向：source 是上游。其余是物理链路，无向。 */
  directed: boolean
  via: string[]
}

export interface TopoGraph {
  nodes: TopoNode[]
  edges: TopoEdge[]
}

export interface TopoImpact {
  hostid: string
  name: string
  count: number
  impacted: { hostid: string; name: string; via: 'link' | 'dependency' }[]
  roots: string[]
}

export interface HostProblem {
  eventid: string
  name: string
  severity: string
  severity_name: string
  clock: string
  acknowledged: string
}

export interface TopoHostDetail {
  host: { hostid: string; host: string; name: string; enabled: boolean; in_maintenance: boolean }
  groups: string[]
  interfaces: { type?: string; ip?: string; dns?: string; port?: string; available?: string; main?: string }[]
  problems: HostProblem[]
  links: { problems_url: string; latest_url: string }
}

export interface DiagPrepare {
  confirm_required: true
  confirm_token: string
  expires_in: number
  action: string
  host: { hostid: string; name: string; ip: string | null }
  script: string
  runs_on: string
}

export interface DiagResult {
  action: string
  hostid: string
  host: string
  response: string | null
  output: string
}

const groupQs = (group?: string) => (group ? `group=${encodeURIComponent(group)}` : '')

export const topologyApi = {
  graph: (group?: string) => request<TopoGraph>(`/api/topology?${groupQs(group)}`),
  impact: (hostid: string, group?: string) =>
    request<TopoImpact>(`/api/topology/impact?hostid=${encodeURIComponent(hostid)}&${groupQs(group)}`),
  host: (hostid: string) => request<TopoHostDetail>(`/api/topology/host?hostid=${encodeURIComponent(hostid)}`),
  groups: () =>
    request<{ indices: { name: string }[] }>('/api/indices').then((r) => r.indices.map((i) => i.name)),
  diagActions: () =>
    request<{ actions: { action: string; script: string }[]; confirm_ttl_s: number; rate_per_min: number }>(
      '/api/diagnostics/actions',
    ),
  diagPrepare: (action: string, hostid: string) =>
    request<DiagPrepare>('/api/diagnostics/run', { method: 'POST', body: JSON.stringify({ action, hostid }) }),
  diagRun: (action: string, hostid: string, confirm_token: string) =>
    request<DiagResult>('/api/diagnostics/run', {
      method: 'POST',
      body: JSON.stringify({ action, hostid, confirm_token }),
    }),
}
