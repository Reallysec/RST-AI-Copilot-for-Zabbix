// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useId, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { ArrowLeft01Icon, LinkSquare02Icon, Loading03Icon } from '@hugeicons/core-free-icons'

import { loadQrSdk, startFeishu, type FeishuStart } from '@/lib/feishu'
import { useT } from '@/lib/i18n'
import { feishuCopy } from '@/locales/feishu'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Button } from '@/components/ui/button'

/*
 * 登录页的飞书扫码面板：占登录表单的位置，二维码来自飞书官方 QRLogin SDK（iframe）。
 * 扫码确认后 SDK 用 postMessage 给 tmp_code，拼到授权地址后整页跳过去，后端回调
 * 再 302 回来。SDK 加载失败（内网不通飞书 CDN）就只给「在飞书授权页登录」。
 */

type Phase = 'starting' | 'loading' | 'ready' | 'fallback' | 'error'

const QR_SIZE = 220

export function FeishuQrPanel({ onBack }: { onBack: () => void }) {
  const t = useT(feishuCopy)
  const containerId = `feishu-qr-${useId().replace(/[^a-zA-Z0-9]/g, '')}`
  const [phase, setPhase] = useState<Phase>('starting')
  const [start, setStart] = useState<FeishuStart | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let live = true
    let onMessage: ((e: MessageEvent) => void) | null = null
    void (async () => {
      let s: FeishuStart
      try {
        s = await startFeishu('login')
      } catch (e) {
        if (!live) return
        setError(t('startFailed', { reason: e instanceof Error ? e.message : String(e) }))
        setPhase('error')
        return
      }
      if (!live) return
      setStart(s)
      setPhase('loading')
      try {
        const QRLogin = await loadQrSdk()
        if (!live) return
        const el = document.getElementById(containerId)
        if (el) el.innerHTML = ''
        const qr = QRLogin({
          id: containerId,
          goto: s.authorize_url,
          width: String(QR_SIZE),
          height: String(QR_SIZE),
          style: `width:${QR_SIZE}px;height:${QR_SIZE}px;border:0`,
        })
        onMessage = (e: MessageEvent) => {
          // 只认飞书 passport 源发来的、SDK 自己认得的消息。
          if (!qr.matchOrigin(e.origin) || !qr.matchData(e.data)) return
          const tmp = (e.data as { tmp_code?: string }).tmp_code
          if (tmp) window.location.href = `${s.authorize_url}&tmp_code=${encodeURIComponent(tmp)}`
        }
        window.addEventListener('message', onMessage)
        setPhase('ready')
      } catch {
        if (live) setPhase('fallback')
      }
    })()
    return () => {
      live = false
      if (onMessage) window.removeEventListener('message', onMessage)
    }
    // 打开面板时发起一次；语言切换不需要重新拿 state。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [containerId])

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col items-center gap-3">
        <div
          className="relative flex items-center justify-center overflow-hidden rounded-xl border bg-white"
          style={{ width: QR_SIZE + 16, height: QR_SIZE + 16 }}
        >
          {/* SDK 把 iframe 挂进这个节点。浅色底是二维码本身的要求，深色主题下也保持白底。 */}
          <div id={containerId} className={phase === 'ready' ? '' : 'hidden'} />
          {(phase === 'starting' || phase === 'loading') && (
            <div className="flex flex-col items-center gap-2 text-xs text-neutral-500">
              <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-5 animate-spin" />
              {t('scanLoading')}
            </div>
          )}
          {(phase === 'fallback' || phase === 'error') && (
            <HugeiconsIcon icon={LinkSquare02Icon} strokeWidth={1.5} className="size-10 text-neutral-400" />
          )}
        </div>
        <p className="text-center text-sm text-muted-foreground">
          {phase === 'fallback' ? t('scanFallback') : t('scanHint')}
        </p>
      </div>

      {phase === 'error' && (
        <Alert variant="destructive" role="alert">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {start && (phase === 'fallback' || phase === 'ready') && (
        <Button
          variant={phase === 'fallback' ? 'default' : 'outline'}
          className="w-full"
          nativeButton={false}
          render={<a href={start.authorize_url} />}
        >
          <HugeiconsIcon icon={LinkSquare02Icon} strokeWidth={2} className="size-4" />
          {t('scanOpenAuthorize')}
        </Button>
      )}

      <Button type="button" variant="ghost" className="w-full text-muted-foreground" onClick={onBack}>
        <HugeiconsIcon icon={ArrowLeft01Icon} strokeWidth={2} className="size-4" />
        {t('backToPassword')}
      </Button>
    </div>
  )
}
