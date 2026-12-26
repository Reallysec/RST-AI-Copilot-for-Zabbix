// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * 飞书扫码登录 / 绑定的前端一侧。
 *
 * 后端（backend/feishu_auth.py）发起授权：POST /api/auth/feishu/start 拿到授权地址和
 * state（同时种一个只对回调路径可见的 nonce cookie），飞书授权后回跳到
 * /api/auth/feishu/callback，由后端种会话再 302 回 SPA。前端只做两件事：
 *
 *   - 在登录页内嵌飞书官方的二维码（QRLogin SDK，iframe 来自 passport.feishu.cn），
 *     扫码后 SDK 用 postMessage 给出 tmp_code，拼到授权地址后面整页跳过去；
 *   - SDK 加载不了（内网屏蔽了飞书 CDN）时退回「跳转到飞书授权页」，那一页自己也有二维码。
 */

import { apiErrorMessage } from '@/locales/errors'

export interface FeishuStart {
  authorize_url: string
  app_id: string
  redirect_uri: string
  state: string
  /** 授权页所在的源，用来校验 postMessage 的来源。 */
  qr_origin: string
}

export async function startFeishu(mode: 'login' | 'bind'): Promise<FeishuStart> {
  const r = await fetch(`/api/auth/feishu/start?mode=${mode}`, {
    method: 'POST',
    credentials: 'same-origin',
  })
  if (!r.ok) {
    let detail = ''
    try {
      detail = apiErrorMessage(await r.json())
    } catch {
      // 非 JSON 的错误体：交给调用方的兜底文案
    }
    throw new Error(detail || `HTTP ${r.status}`)
  }
  return r.json()
}

export async function unbindFeishu(): Promise<void> {
  const r = await fetch('/api/auth/feishu/unbind', { method: 'POST', credentials: 'same-origin' })
  if (!r.ok) {
    // 后端写好了人话（没绑定 / 没权限……），别只给一个状态码。
    let detail = ''
    try {
      detail = apiErrorMessage(await r.json())
    } catch {
      // 非 JSON 的错误体：退回状态码
    }
    throw new Error(detail || `HTTP ${r.status}`)
  }
}

/* 飞书官方扫码 SDK。版本写死：SDK 的 URL 就是它的版本号。 */
const QR_SDK_URL =
  'https://lf-package-cn.feishucdn.com/obj/feishu-static/lark/passport/qrcode/LarkSSOSDKWebQRCode-1.0.3.js'

interface QrLoginHandle {
  matchOrigin: (origin: string) => boolean
  matchData: (data: unknown) => boolean
}

type QrLoginFactory = (opts: {
  id: string
  goto: string
  width: string
  height: string
  style?: string
}) => QrLoginHandle

declare global {
  interface Window {
    QRLogin?: QrLoginFactory
  }
}

let sdkPromise: Promise<QrLoginFactory> | null = null

/** 加载扫码 SDK；8 秒内没加载上算失败（内网常见：飞书 CDN 不通）。 */
export function loadQrSdk(): Promise<QrLoginFactory> {
  if (window.QRLogin) return Promise.resolve(window.QRLogin)
  if (sdkPromise) return sdkPromise
  sdkPromise = new Promise<QrLoginFactory>((resolve, reject) => {
    const s = document.createElement('script')
    s.src = QR_SDK_URL
    s.async = true
    const timer = window.setTimeout(() => reject(new Error('timeout')), 8000)
    s.onload = () => {
      window.clearTimeout(timer)
      if (window.QRLogin) resolve(window.QRLogin)
      else reject(new Error('QRLogin missing'))
    }
    s.onerror = () => {
      window.clearTimeout(timer)
      reject(new Error('load failed'))
    }
    document.head.appendChild(s)
  }).catch((e: unknown) => {
    sdkPromise = null // 下次再试
    throw e
  })
  return sdkPromise
}

/** 回调把失败原因放在 ?feishu_error=<code> 里；这里是全部的码。 */
export const FEISHU_ERRORS = [
  'state_invalid', 'denied', 'not_enabled', 'exchange_failed', 'tenant_mismatch',
  'not_bound', 'provision_failed', 'disabled', 'already_bound', 'bind_failed',
] as const
export type FeishuErrorCode = (typeof FEISHU_ERRORS)[number]

export function feishuErrorFromUrl(search: string): FeishuErrorCode | null {
  const code = new URLSearchParams(search).get('feishu_error')
  return (FEISHU_ERRORS as readonly string[]).includes(code ?? '') ? (code as FeishuErrorCode) : null
}
