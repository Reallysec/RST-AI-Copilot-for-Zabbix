// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import {
  EMPTY_ZABBIX_FORM, zabbixFormFrom, zabbixSaveRequest, zabbixTestOutcome, zabbixTestRequest,
} from './zabbix-connection-state'

describe('zabbixTestRequest', () => {
  it('sends {} when the URL is empty (test the active config)', () => {
    expect(zabbixTestRequest({ ...EMPTY_ZABBIX_FORM, token: 'x' })).toEqual({})
  })

  it('sends only the chosen credential', () => {
    const base = { url: ' http://zbx/ ', token: 't', user: 'Admin', password: 'p' }
    expect(zabbixTestRequest({ ...base, auth: 'token' })).toEqual({ url: 'http://zbx/', token: 't' })
    expect(zabbixTestRequest({ ...base, auth: 'password' })).toEqual({ url: 'http://zbx/', token: '', user: 'Admin', password: 'p' })
  })
})

describe('zabbixTestOutcome', () => {
  it('maps ok / not ok answers', () => {
    expect(zabbixTestOutcome({ ok: true, version: '7.0.5' }, null, 'x')).toEqual({ phase: 'ok', version: '7.0.5' })
    expect(zabbixTestOutcome({ ok: false, error: 'timeout' }, null, 'x')).toEqual({ phase: 'failed', error: 'timeout' })
    expect(zabbixTestOutcome({ ok: false }, null, 'fallback')).toEqual({ phase: 'failed', error: 'fallback' })
  })

  it('treats a missing route as unsupported, not as unreachable', () => {
    const e404 = Object.assign(new Error('HTTP 404'), { status: 404 })
    expect(zabbixTestOutcome(null, e404, 'x')).toEqual({ phase: 'unsupported' })
    const e403 = Object.assign(new Error('admin only'), { status: 403 })
    expect(zabbixTestOutcome(null, e403, 'x')).toEqual({ phase: 'failed', error: 'admin only' })
  })
})

describe('zabbixSaveRequest', () => {
  const base = { url: ' http://zbx/ ', token: '', user: 'Admin', password: '' }

  it('keeps the saved secret when its box is empty, clears the other auth', () => {
    expect(zabbixSaveRequest({ ...base, auth: 'token' })).toEqual({ url: 'http://zbx/', token: undefined, user: '', password: '' })
    expect(zabbixSaveRequest({ ...base, auth: 'password' })).toEqual({ url: 'http://zbx/', token: '', user: 'Admin', password: undefined })
  })

  it('sends a newly typed secret', () => {
    expect(zabbixSaveRequest({ ...base, auth: 'token', token: ' t ' }).token).toBe('t')
  })
})

describe('zabbixFormFrom', () => {
  it('prefills url and user, picks the saved auth, never a secret', () => {
    const f = zabbixFormFrom({ url: 'http://zbx/api_jsonrpc.php', user: 'Admin', token_set: false, password_set: true })
    expect(f).toEqual({ ...EMPTY_ZABBIX_FORM, url: 'http://zbx/api_jsonrpc.php', user: 'Admin', auth: 'password' })
    expect(zabbixFormFrom({ url: '', user: '', token_set: false, password_set: false }).auth).toBe('token')
  })
})
