// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { afterEach, describe, expect, it, vi } from 'vitest'

import { streamStructured } from './streamingClient'

function sseResponse(frames: string[]): Response {
  const enc = new TextEncoder()
  const body = new ReadableStream<Uint8Array>({
    start(c) {
      for (const f of frames) c.enqueue(enc.encode(f))
      c.close()
    },
  })
  return new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } })
}

function run(frames: string[]) {
  vi.stubGlobal('fetch', vi.fn(async () => sseResponse(frames)))
  return new Promise<{ done?: unknown; error?: string }>((resolve) => {
    streamStructured('/x', {}, {
      onDone: (r) => resolve({ done: r }),
      onError: (m) => resolve({ error: m }),
    })
  })
}

afterEach(() => vi.unstubAllGlobals())

describe('streamStructured', () => {
  it('delivers the done frame', async () => {
    expect(await run(['data: {"type":"chunk","text":"a"}\n\n', 'data: {"type":"done","result":{"ok":1}}\n\n']))
      .toEqual({ done: { ok: 1 } })
  })

  // A proxy cutting the stream used to leave triage / chat stuck on "generating".
  it('reports an error when the stream ends without done or error', async () => {
    const r = await run(['data: {"type":"chunk","text":"a"}\n\n'])
    expect(r.done).toBeUndefined()
    expect(r.error).toBeTruthy()
  })
})
