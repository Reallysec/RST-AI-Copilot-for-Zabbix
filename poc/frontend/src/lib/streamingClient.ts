// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * SSE client for /api/generate/stream.
 *
 * Browsers don't expose EventSource for POST requests with bodies, so we hand-
 * roll the parser on top of `fetch` + a `ReadableStream`. The server side emits
 * `data: <json>\n\n` frames; we split on the blank-line separator and dispatch.
 *
 * Returns an `AbortController` so callers can cancel mid-stream.
 */

import { apiErrorMessage } from '@/locales/errors'
import { libCopy } from '@/locales/lib'
import { translate } from '@/lib/i18n'
import { TZ_HEADERS } from '@/lib/tz'

/** 流正常收尾却既没有 done 也没有 error 帧（代理掐断、网关重启）：当作错误报出去，
 *  否则调用方永远停在「生成中」。 */
function endedEarly(): string {
  return translate(libCopy, 'streamEndedEarly')
}

export interface StreamMetaEvent {
  type: 'meta'
  conversation_id?: string | null
  prompt_version?: string | null
}

export interface StreamChunkEvent {
  type: 'chunk'
  text: string
  provider?: string
}

/** 供应商吐的推理增量（豆包 / DeepSeek / Qwen 的 reasoning_content）。 */
export interface StreamThinkingEvent {
  type: 'thinking'
  text: string
}

export interface StreamDoneEvent {
  type: 'done'
  dsl: Record<string, unknown> | null
  explanation: string
  confidence: 'low' | 'medium' | 'high'
  confidence_reason?: string | null
  validation_error?: string | null
  duration_ms?: number
  conversation_id?: string | null
}

export interface StreamErrorEvent {
  type: 'error'
  message: string
  /** 后端错误码（api_errors），英文界面按码出文案。 */
  code?: string
  params?: Record<string, unknown>
}

/** SSE 错误帧 → 界面文案：带码的按当前语言出，不带码的用原文。 */
function frameError(ev: { message?: string; code?: string; params?: unknown }, fallback: string): string {
  return apiErrorMessage({ detail: ev.message || fallback, code: ev.code, params: ev.params }, fallback)
}

export type StreamEvent =
  | StreamMetaEvent
  | StreamChunkEvent
  | StreamThinkingEvent
  | StreamDoneEvent
  | StreamErrorEvent

export interface StreamGenerateRequest {
  index: string
  question: string
  conversation_id?: string | null
  time_range?: string | null
  host?: string | null
  tag?: string | null
  /** 「深度思考」开关；不传 = 供应商默认。 */
  reasoning?: 'on' | 'off'
}

export interface StreamCallbacks {
  onMeta?: (e: StreamMetaEvent) => void
  onChunk?: (e: StreamChunkEvent) => void
  onThinking?: (e: StreamThinkingEvent) => void
  onDone?: (e: StreamDoneEvent) => void
  onError?: (message: string) => void
}

/**
 * Start a streaming generate. Returns an AbortController; call .abort() to
 * cancel the request and stop reading frames.
 */
export function streamGenerate(
  req: StreamGenerateRequest,
  cb: StreamCallbacks,
): AbortController {
  const ctrl = new AbortController()
  void runStream(req, cb, ctrl).catch((e: unknown) => {
    if ((e as { name?: string })?.name === 'AbortError') return
    cb.onError?.(e instanceof Error ? e.message : String(e))
  })
  return ctrl
}

async function runStream(
  req: StreamGenerateRequest,
  cb: StreamCallbacks,
  ctrl: AbortController,
): Promise<void> {
  const r = await fetch('/api/generate/stream', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...TZ_HEADERS },
    body: JSON.stringify(req),
    signal: ctrl.signal,
  })
  if (!r.ok) {
    let detail = `HTTP ${r.status}`
    try {
      detail = apiErrorMessage(await r.json(), detail)
    } catch {
      // ignore
    }
    cb.onError?.(detail)
    return
  }
  if (!r.body) {
    cb.onError?.('response has no body')
    return
  }

  const reader = r.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''
  let finished = false
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })

    // SSE frames are separated by a blank line — `\n\n` in our case.
    let sep: number
    while ((sep = buffer.indexOf('\n\n')) >= 0) {
      const block = buffer.slice(0, sep)
      buffer = buffer.slice(sep + 2)
      if (dispatchBlock(block, cb)) finished = true
    }
  }
  if (buffer.trim().length > 0 && dispatchBlock(buffer, cb)) finished = true
  if (!finished && !ctrl.signal.aborted) cb.onError?.(endedEarly())
}

// ── Generic structured streamer (trigger / triage / investigate) ──────────
// Emits chunk text for progress, then a `done` frame carrying the fully parsed
// `result` object (endpoint-specific shape).

export interface StructuredStreamCallbacks {
  onChunk?: (delta: string, full: string) => void
  onDone?: (result: unknown) => void
  onError?: (message: string) => void
}

export function streamStructured(
  url: string,
  body: unknown,
  cb: StructuredStreamCallbacks,
): AbortController {
  const ctrl = new AbortController()
  void runStructured(url, body, cb, ctrl).catch((e: unknown) => {
    if ((e as { name?: string })?.name === 'AbortError') return
    cb.onError?.(e instanceof Error ? e.message : String(e))
  })
  return ctrl
}

async function runStructured(
  url: string,
  body: unknown,
  cb: StructuredStreamCallbacks,
  ctrl: AbortController,
): Promise<void> {
  const r = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...TZ_HEADERS },
    body: JSON.stringify(body),
    signal: ctrl.signal,
  })
  if (!r.ok) {
    let detail = `HTTP ${r.status}`
    try {
      detail = apiErrorMessage(await r.json(), detail)
    } catch { /* ignore */ }
    cb.onError?.(detail)
    return
  }
  if (!r.body) {
    cb.onError?.('response has no body')
    return
  }
  const reader = r.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''
  let full = ''
  let finished = false
  const handle = (block: string) => {
    const dataLines: string[] = []
    for (const line of block.split('\n')) {
      if (line.startsWith('data: ')) dataLines.push(line.slice(6))
      else if (line.startsWith('data:')) dataLines.push(line.slice(5))
    }
    if (dataLines.length === 0) return
    let ev: { type?: string; text?: string; result?: unknown; message?: string; code?: string; params?: unknown }
    try {
      ev = JSON.parse(dataLines.join('\n'))
    } catch {
      return
    }
    if (ev.type === 'chunk' && ev.text) {
      full += ev.text
      cb.onChunk?.(ev.text, full)
    } else if (ev.type === 'done') {
      finished = true
      cb.onDone?.(ev.result)
    } else if (ev.type === 'error') {
      finished = true
      cb.onError?.(frameError(ev, 'stream error'))
    }
  }
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let sep: number
    while ((sep = buffer.indexOf('\n\n')) >= 0) {
      handle(buffer.slice(0, sep))
      buffer = buffer.slice(sep + 2)
    }
  }
  if (buffer.trim().length > 0) handle(buffer)
  if (!finished && !ctrl.signal.aborted) cb.onError?.(endedEarly())
}

/** Returns true when the block was a terminal frame (done / error). */
function dispatchBlock(block: string, cb: StreamCallbacks): boolean {
  // A block can contain multiple `data:` lines; concatenate them per spec.
  const dataLines: string[] = []
  for (const line of block.split('\n')) {
    if (line.startsWith('data: ')) dataLines.push(line.slice(6))
    else if (line.startsWith('data:')) dataLines.push(line.slice(5))
  }
  if (dataLines.length === 0) return false
  const json = dataLines.join('\n')
  let event: StreamEvent
  try {
    event = JSON.parse(json) as StreamEvent
  } catch {
    cb.onError?.(`unparseable SSE frame: ${json.slice(0, 120)}`)
    return true
  }
  switch (event.type) {
    case 'meta':
      cb.onMeta?.(event)
      break
    case 'chunk':
      cb.onChunk?.(event)
      break
    case 'thinking':
      cb.onThinking?.(event)
      break
    case 'done':
      cb.onDone?.(event)
      return true
    case 'error':
      cb.onError?.(frameError(event, 'stream error'))
      return true
  }
  return false
}
