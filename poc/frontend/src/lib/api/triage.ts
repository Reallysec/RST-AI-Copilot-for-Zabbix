// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { request } from '@/lib/api'
import { streamStructured, type StructuredStreamCallbacks } from '@/lib/streamingClient'

/* 告警收敛（/api/triage/*）。形状照 backend/triage.py finalize() 与 correlation._incident()。 */

export interface TriageCluster {
  cluster_id: string
  rule_id: string
  subject_field: string
  subject_value: string
  count: number
  alert_ids: string[]
  first_seen: string | null
  last_seen: string | null
  severity: string
  priority_rank: number
  recommendation: string
  is_likely_fp: boolean
  fp_reason: string
  /** 后端沿用的字段名；在 Zabbix 版里是「故障类型」。 */
  attack_intent: string
  /** 只有风暴根因 cluster 才带下面三项。 */
  incident_id?: string
  is_root_cause?: boolean
  symptom_hosts?: number
}

export interface TriageIncident {
  incident_id: string
  basis: 'dependency' | 'lldp' | 'group' | string
  confidence: number
  root: {
    hostid: string
    host: string
    first_clock: number | string
    severity: string
    problems: string[]
  }
  hosts_affected: number
  symptom_hosts: string[]
  event_count: number
  first_seen: number | string
  last_seen: number | string
  max_severity: string
  /** Final severity of the root clusters as the queue shows them (max with max_severity). */
  severity?: string
  blast_radius: {
    hosts: number
    host_groups: string[]
    at_risk_neighbours: string[]
  }
  root_cluster_ids: string[]
  collapsed_cluster_ids: string[]
  collapsed_alerts: number
}

export interface TriageResult {
  total_alerts: number
  total_clusters: number
  scored_clusters: number
  truncated: boolean
  degraded?: boolean
  degraded_reason?: string
  rag_chunks_used?: number
  clusters: TriageCluster[]
  incidents?: TriageIncident[]
  collapsed_clusters?: number
  skipped_clusters?: Array<{ cluster_id: string; count: number; reason: string }>
  analysis_id?: string | null
}

export interface TriageRequest {
  alerts?: Record<string, unknown>[]
  index?: string
  /** Every host group the caller may see (RST_INDEX_WHITELIST) instead of one. */
  all_groups?: boolean
  query?: Record<string, unknown>
  window_minutes?: number
  max_alerts?: number
  max_clusters_to_llm?: number
}

/** 流式分诊：chunk 只用来显示进度，`done` 帧带完整结果。返回 AbortController。 */
export function streamTriage(
  req: TriageRequest,
  cb: { onChunk?: StructuredStreamCallbacks['onChunk']; onDone: (r: TriageResult) => void; onError: (msg: string) => void },
): AbortController {
  return streamStructured('/api/triage/batch/stream', req, {
    onChunk: cb.onChunk,
    onDone: (r) => cb.onDone(r as TriageResult),
    // 结构化错误体（{code, detail}）会原样作为 detail 传上来，别把对象交给 React 渲染。
    onError: (m: unknown) => cb.onError(typeof m === 'string' ? m : JSON.stringify(m)),
  })
}

/** 升级 → 推给值班渠道。dispatched = 0 表示没有匹配的渠道。 */
export function triageEscalate(cluster: TriageCluster) {
  return request<{ dispatched: number }>('/api/triage/escalate', {
    method: 'POST',
    body: JSON.stringify({ cluster }),
  })
}
