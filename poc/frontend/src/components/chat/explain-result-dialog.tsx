// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { Loading03Icon } from '@hugeicons/core-free-icons'

import { Badge } from '@/components/reui/badge'
import { SeverityBadge } from '@/components/severity-badge'
import { BlockError } from '@/components/shared/block-states'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { chatApi, type ExplainResultResponse } from '@/lib/api/chat'
import { useT } from '@/lib/i18n'
import { chatCopy } from '@/locales/chat'

export interface ExplainResultPayload {
  index: string
  question: string
  dsl: Record<string, unknown>
  rows: Record<string, unknown>[]
  total: number | null
}

/*
 * 「解读这批结果」：把整批结果（前 50 行样本）交给 /api/explain-result，给出
 * 结论 / 关注点 / 排查建议。建议里的每一条都能一键问出去，接着这个会话往下查。
 */
export function ExplainResultDialog({
  payload,
  onClose,
  onAsk,
}: {
  payload: ExplainResultPayload | null
  onClose: () => void
  onAsk: (q: string) => void
}) {
  const t = useT(chatCopy)
  const [data, setData] = useState<ExplainResultResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [nonce, setNonce] = useState(0)

  useEffect(() => {
    if (!payload) return
    let live = true
    setData(null)
    setError(null)
    chatApi
      .explainResult(payload)
      .then((r) => live && setData(r))
      .catch((e: Error) => live && setError(e.message || t('errExplain')))
    return () => {
      live = false
    }
  }, [payload, nonce, t])

  return (
    <Dialog open={!!payload} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-h-[85svh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{t('explainTitle')}</DialogTitle>
          <DialogDescription className="truncate">{payload?.question}</DialogDescription>
        </DialogHeader>

        {!data && !error && (
          <div role="status" className="flex items-center gap-2 py-8 text-sm text-muted-foreground">
            <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-4 animate-spin" aria-hidden="true" />
            {t('explainLoading')}
          </div>
        )}
        {error && <BlockError message={error} onRetry={() => setNonce((n) => n + 1)} />}
        {data && (
          <div className="space-y-4 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              {data.severity && <SeverityBadge severity={data.severity} />}
              {data.confidence && (
                <Badge size="sm" variant="secondary">
                  {t('confidence', { level: data.confidence })}
                </Badge>
              )}
              {data.degraded && <Badge size="sm" variant="warning-light">{t('explainDegraded')}</Badge>}
            </div>
            {data.summary && <p className="leading-relaxed text-foreground">{data.summary}</p>}
            {!!data.indicators?.length && (
              <section className="space-y-1.5">
                <h3 className="text-xs font-medium text-muted-foreground">{t('explainIndicators')}</h3>
                <ul className="list-disc space-y-1 ps-5">
                  {data.indicators.map((s, i) => <li key={i}>{s}</li>)}
                </ul>
              </section>
            )}
            {!!data.investigation?.length && (
              <section className="space-y-1.5">
                <h3 className="text-xs font-medium text-muted-foreground">{t('explainNext')}</h3>
                <ul className="space-y-1.5">
                  {data.investigation.map((s, i) => (
                    <li key={i}>
                      <button
                        type="button"
                        onClick={() => onAsk(s)}
                        title={t('askThis')}
                        className="w-full rounded-md border border-border/70 px-3 py-2 text-left transition-colors hover:bg-accent/50 focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:outline-none"
                      >
                        {s}
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </div>
        )}

        <DialogFooter>
          <Button variant="outline" onClick={onClose}>{t('close')}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
