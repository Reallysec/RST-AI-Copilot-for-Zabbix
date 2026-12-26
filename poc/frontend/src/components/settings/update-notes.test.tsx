// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'

import { UpdateNotes } from './update-notes'

const v = (version: string, notes: string) => ({ version, published_at: '2026-12-24T00:00:00Z', notes })

describe('UpdateNotes', () => {
  it('puts the merged warnings first and lists every version', () => {
    const html = renderToStaticMarkup(
      <UpdateNotes notes={{ before: [{ version: '2.4.0', notes: 'WARN' }], versions: [v('2.4.0', 'four'), v('2.3.0', 'three')] }} />,
    )
    const at = ['WARN', 'four', 'three'].map((s) => html.indexOf(s))
    expect(at.every((i) => i >= 0)).toBe(true)
    expect(at).toEqual([...at].sort((a, b) => a - b))
    expect(html).toContain('2026-12-24')
  })

  it('never renders HTML from the notes', () => {
    const html = renderToStaticMarkup(<UpdateNotes notes={{ before: [], versions: [v('2.4.0', 'a <img src=x onerror=alert(1)> b')] }} />)
    expect(html).not.toContain('<img')
  })

  it('says so when there are no notes', () => {
    expect(renderToStaticMarkup(<UpdateNotes notes={{ before: [], versions: [] }} />)).toMatch(/没有取到更新说明|No release notes found/)
  })
})
