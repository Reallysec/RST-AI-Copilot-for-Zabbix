// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type {
  ZabbixConnection, ZabbixSaveRequest, ZabbixTestRequest, ZabbixTestResult,
} from '@/lib/api/admin'

/*
 * Zabbix 连接测试的状态机。`idle` 是「这套参数还没验证过」，不等于「连不上」；
 * `unsupported` 是网关还没有 POST /api/settings/zabbix/test（404）—— 那是网关版本
 * 的事，不能画成红色的「连不上」。
 */
export type ZabbixTestState =
  | { phase: 'idle' }
  | { phase: 'testing' }
  | { phase: 'ok'; version?: string }
  | { phase: 'failed'; error: string }
  | { phase: 'unsupported' }

export type ZabbixAuth = 'token' | 'password'

export interface ZabbixForm {
  url: string
  auth: ZabbixAuth
  token: string
  user: string
  password: string
}

export const EMPTY_ZABBIX_FORM: ZabbixForm = { url: '', auth: 'token', token: '', user: '', password: '' }

/**
 * 只发选中那种认证方式的凭据；地址空着 = 测当前生效的配置（发 `{}`）。
 * 密钥框空着 = 不传 = 网关沿用已保存的那个（只限同一地址）。选了用户名/密码时
 * 明确发 token: ''，否则已保存的 token 会盖过填的用户名密码。
 */
export function zabbixTestRequest(f: ZabbixForm): ZabbixTestRequest {
  const url = f.url.trim()
  if (!url) return {}
  return f.auth === 'token'
    ? { url, token: f.token.trim() || undefined }
    : { url, token: '', user: f.user.trim() || undefined, password: f.password || undefined }
}

/** 保存：和测试同一套参数，另一种认证方式的凭据清掉（'' = 清空）。 */
export function zabbixSaveRequest(f: ZabbixForm): ZabbixSaveRequest {
  const url = f.url.trim()
  return f.auth === 'token'
    ? { url, token: f.token.trim() || undefined, user: '', password: '' }
    : { url, token: '', user: f.user.trim(), password: f.password || undefined }
}

/** 网关当前生效的连接 → 表单初值（密钥从不回传，框留空 = 沿用）。 */
export function zabbixFormFrom(c: ZabbixConnection): ZabbixForm {
  return {
    ...EMPTY_ZABBIX_FORM,
    url: c.url,
    user: c.user,
    auth: c.password_set && !c.token_set ? 'password' : 'token',
  }
}

/** 一次测试的结局 → 状态。`err` 是 request() 抛出的 ApiError（带 status）。 */
export function zabbixTestOutcome(
  r: ZabbixTestResult | null,
  err: unknown,
  fallbackError: string,
): ZabbixTestState {
  if (err) {
    const status = (err as { status?: number }).status
    if (status === 404 || status === 405) return { phase: 'unsupported' }
    const msg = err instanceof Error && err.message ? err.message : fallbackError
    return { phase: 'failed', error: msg }
  }
  if (r?.ok) return { phase: 'ok', version: r.version || undefined }
  return { phase: 'failed', error: r?.error || fallbackError }
}
