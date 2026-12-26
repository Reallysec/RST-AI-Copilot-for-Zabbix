// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * 智能查询（对话面）用到、而 lib/api.ts 里还没有的接口。形状照后端原样：
 *   GET  /api/conversations, /api/conversations/{id}   main.py + conversation.py
 *   GET  /api/posture/summary                           posture_routes.py
 *   POST /api/explain-result, /api/suggest-angles (SSE) crosscut_routes.py
 */

import { request, type ExecuteResponse } from '@/lib/api'
import { apiErrorMessage } from '@/locales/errors'

export interface ConversationSummary {
  id: string
  /** unix 秒 */
  created_at: number
  last_at: number
  turn_count: number
  first_question: string | null
}

export interface ConversationTurn {
  question: string
  /** 2026-10 起才写进轮次；老记录没有。 */
  index?: string
  dsl?: Record<string, unknown> | null
  explanation?: string
}

export interface PostureSummary {
  problems: { total: number; unacknowledged: number; by_severity: { key: string; count: number }[] }
  hosts: { monitored: number; unreachable: number }
  unreachable_hosts: { total: number }
  top_flapping_interfaces: unknown[]
  recent_problems: { eventid: string; name: string; host: string; severity: string; clock: number }[]
}

export interface ExplainResultResponse {
  summary?: string
  log_type?: string
  key_fields?: { name?: string; value?: unknown; why?: string }[]
  indicators?: string[]
  investigation?: string[]
  severity?: string
  confidence?: string
  degraded?: boolean
}

export const chatApi = {
  /** /api/execute 的完整请求体（lib/api 的 ExecuteRequest 还没有 since/until/question）。
      窗口不传 = 不改模型写的 time_from/time_till。 */
  execute: (req: {
    index: string
    dsl: Record<string, unknown>
    since?: string
    until?: string
    question?: string
  }) => request<ExecuteResponse>('/api/execute', { method: 'POST', body: JSON.stringify(req) }),

  conversations: (limit = 30) =>
    request<{ total: number; conversations: ConversationSummary[] }>(`/api/conversations?limit=${limit}`),

  conversation: (id: string) =>
    request<{ id: string; turns: ConversationTurn[] }>(`/api/conversations/${encodeURIComponent(id)}`),

  conversationDelete: (id: string) =>
    request<{ ok: boolean }>(`/api/conversations/${encodeURIComponent(id)}`, { method: 'DELETE' }),

  posture: (group?: string) =>
    request<PostureSummary>(
      `/api/posture/summary?hours=24${group ? `&group=${encodeURIComponent(group)}` : ''}`,
    ),

  explainResult: (req: {
    index?: string
    question: string
    dsl: Record<string, unknown>
    rows: Record<string, unknown>[]
    total?: number | null
  }) => request<ExplainResultResponse>('/api/explain-result', { method: 'POST', body: JSON.stringify(req) }),
}

/**
 * 「让 AI 再想几个角度」。帧：{type:'angle', text} × N，然后 {type:'done'}；
 * 失败是 {type:'error', message}（流已经开了，变不成 500）。整个流完才 resolve。
 */
export async function streamSuggestAngles(
  req: { question: string; indices: string[]; existing: string[]; lang: string },
  onAngle: (text: string) => void,
): Promise<void> {
  const r = await fetch('/api/suggest-angles', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  if (!r.ok || !r.body) throw new Error(`HTTP ${r.status}`)
  const reader = r.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buf = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buf += decoder.decode(value, { stream: true })
    let sep: number
    while ((sep = buf.indexOf('\n\n')) >= 0) {
      const ev = parseFrame(buf.slice(0, sep))
      buf = buf.slice(sep + 2)
      if (ev?.type === 'angle' && ev.text) onAngle(ev.text)
      else if (ev?.type === 'error') throw new Error(apiErrorMessage({ detail: ev.message, code: ev.code, params: ev.params }, 'suggest-angles failed'))
    }
  }
}

function parseFrame(block: string): { type?: string; text?: string; message?: string; code?: string; params?: unknown } | null {
  const data = block
    .split('\n')
    .filter((l) => l.startsWith('data:'))
    .map((l) => l.slice(5).trimStart())
    .join('\n')
  if (!data) return null
  try {
    return JSON.parse(data)
  } catch {
    return null
  }
}
