// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { request } from '@/lib/api'
import { streamStructured } from '@/lib/streamingClient'

/*
 * 触发器生成（/api/detection-rule/generate/stream）+ 监控配置助手（/api/monitor-assist/*）。
 * 形状照 backend/detection_rule.py normalize() 与 detection_rule_assist.normalize_*()。
 */

export type Confidence = 'low' | 'medium' | 'high'

export interface TriggerResult {
  rule: Record<string, unknown> | null
  explanation: string
  confidence: string
  confidence_reason?: string | null
  rule_type: string | null
  rag_chunks_used?: number
}

export interface ItemKeySuggestion {
  name: string
  item_type: string
  key: string
  snmp_oid: string
  value_type: string
  units: string
  preprocessing: string[]
  delay: string
  lld: boolean
  reason: string
  kb_verified: boolean
}

export interface ItemKeyResult {
  suggestions: ItemKeySuggestion[]
  template_hint: string
  explanation: string
  confidence: Confidence
}

export interface LldRule {
  name: string
  key: string
  item_type: string
  snmp_oid: string
  delay: string
  lifetime: string
  filter: { evaltype: 'and' | 'or'; conditions: Array<{ macro: string; operator: string; value: string }> }
  item_prototypes: Array<{ name: string; key: string; snmp_oid: string; value_type: string; units: string; preprocessing: string[] }>
  trigger_prototypes: Array<{ name: string; expression: string; severity: string }>
}

export interface LldResult {
  rule: LldRule | null
  warnings: string[]
  explanation: string
  confidence: Confidence
  draft_only?: boolean
}

export interface TemplateResult {
  recommendations: Array<{ name: string; templateid: string; reason: string; confidence: Confidence }>
  explanation: string
  missing_info: string
}

export interface UnsupportedItem {
  itemid: string
  host: string | null
  name: string
  key: string
  item_type: string
  snmp_oid: string
  error: string
  category: string
  label: string
  diagnosis?: {
    cause: string
    fix_steps: string[]
    suggested_key: string
    suggested_oid: string
    confidence: Confidence
  }
}

export interface UnsupportedResult {
  items: UnsupportedItem[]
  summary: string
  degraded: boolean
}

interface StreamCb<T> {
  onChunk?: (delta: string, full: string) => void
  onDone: (r: T) => void
  onError: (msg: string) => void
}

function stream<T>(url: string, body: unknown, cb: StreamCb<T>): AbortController {
  return streamStructured(url, body, {
    onChunk: cb.onChunk,
    onDone: (r) => cb.onDone(r as T),
    // 结构化错误体（{code, detail}）会原样作为 detail 传上来，别把对象交给 React 渲染。
    onError: (m: unknown) => cb.onError(typeof m === 'string' ? m : JSON.stringify(m)),
  })
}

export const streamTrigger = (req: { index: string; question: string; rule_type_hint?: string }, cb: StreamCb<TriggerResult>) =>
  stream('/api/detection-rule/generate/stream', req, cb)

export const streamItemKey = (req: { question: string; vendor?: string }, cb: StreamCb<ItemKeyResult>) =>
  stream('/api/monitor-assist/item-key/stream', req, cb)

export const streamLld = (req: { question: string; vendor?: string }, cb: StreamCb<LldResult>) =>
  stream('/api/monitor-assist/lld-draft/stream', req, cb)

export const recommendTemplates = (req: { index: string; host: string }) =>
  request<TemplateResult>('/api/monitor-assist/template-recommend', { method: 'POST', body: JSON.stringify(req) })

export const diagnoseUnsupported = (req: { index: string; host?: string; limit?: number }) =>
  request<UnsupportedResult>('/api/monitor-assist/unsupported', { method: 'POST', body: JSON.stringify(req) })
