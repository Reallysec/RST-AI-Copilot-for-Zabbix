// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useId, useRef, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { CheckmarkCircle02Icon, Download01Icon, Loading03Icon, Upload01Icon } from '@hugeicons/core-free-icons'

import { GatedButton } from '@/components/gated-button'
import { HintTip } from '@/components/hint-tip'
import type { ApiError } from '@/lib/api'
import { assetsApi, type AssetStatus } from '@/lib/api/assets'
import { confirmDialog } from '@/lib/confirm'
import { useT } from '@/lib/i18n'
import { assetsCopy } from '@/locales/assets'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'
import { Pill } from '@/components/ui/Pill'

/* 列白名单和 backend/enrich/ledger.py 的 ASSET_COLUMNS 一致；name 必填，host/ip 至少一个。 */
const COLUMNS = 'name,host,ip,criticality,category,owner,department,vendor,model,serial,location'

function downloadSample(sample: string) {
  // BOM 让 Excel 按 UTF-8 读中文。
  const blob = new Blob(['﻿' + COLUMNS + '\n' + sample + '\n'], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = 'rst-devices-sample.csv'
  a.click()
  URL.revokeObjectURL(url)
}

export function AssetCsvCard({ onImported }: { onImported?: () => void }) {
  const t = useT(assetsCopy)
  const [status, setStatus] = useState<AssetStatus | null>(null)
  const [busy, setBusy] = useState(false)
  const [replace, setReplace] = useState(false)
  const [result, setResult] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const replaceId = useId()

  useEffect(() => {
    assetsApi.status().then(setStatus).catch(() => {})
  }, [])

  async function onFile(file: File) {
    // 替换会先清空之前导入的全部行，清掉就回不来了。
    if (replace && !(await confirmDialog({ message: t('csvConfirmReplace', { file: file.name }), confirmLabel: t('csvReplace'), danger: true }))) return
    setBusy(true)
    setErr(null)
    setResult(null)
    try {
      const r = await assetsApi.importCsv(await file.text(), replace)
      setResult(t('csvImported', { n: r.indexed }))
      onImported?.()
    } catch (e) {
      setErr((e as ApiError).message || t('csvErrImport'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Frame dense className="flex w-full min-w-0 flex-col">
      <FrameHeader>
        <FrameTitle className="flex items-center gap-1.5 text-balance">
          {t('csvTitle')}
          <HintTip text={t('csvDesc')} />
        </FrameTitle>
      </FrameHeader>
      <FramePanel className="flex flex-col gap-3">
        {status && (
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-xs text-muted-foreground">{t('csvSources')}</span>
            {Object.entries(status.sources).map(([k, v]) => (
              <Pill key={k} tone={v ? 'blue' : 'gray'}>
                {k} {v ? t('csvAvailable') : t('csvUnavailable')}
              </Pill>
            ))}
          </div>
        )}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0 space-y-1">
            <p className="text-sm font-medium text-foreground">{t('csvLabel')}</p>
            <p className="font-mono text-xs break-all text-muted-foreground">{t('csvColumns', { cols: COLUMNS })}</p>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <Button variant="ghost" size="sm" onClick={() => downloadSample(t('csvSample'))}>
              <HugeiconsIcon icon={Download01Icon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
              {t('csvDownloadSample')}
            </Button>
            <input
              ref={fileRef}
              type="file"
              accept=".csv,text/csv"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0]
                if (f) void onFile(f)
                e.target.value = '' // 同一个文件改完可以再传
              }}
            />
            <GatedButton gate="config.manage" variant="outline" size="sm" disabled={busy} onClick={() => fileRef.current?.click()} data-testid="asset-csv-upload">
              <HugeiconsIcon
                icon={busy ? Loading03Icon : Upload01Icon}
                strokeWidth={2}
                className={busy ? 'size-3.5 animate-spin' : 'size-3.5'}
                aria-hidden="true"
              />
              {t('csvUpload')}
            </GatedButton>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Checkbox id={replaceId} checked={replace} onCheckedChange={(v) => setReplace(Boolean(v))} />
          <Label htmlFor={replaceId} className="text-sm">{t('csvReplace')}</Label>
          <HintTip text={t('csvReplaceHint')} />
        </div>
        <div aria-live="polite">
          {result && (
            <p className="inline-flex items-center gap-1 text-xs text-success">
              <HugeiconsIcon icon={CheckmarkCircle02Icon} strokeWidth={2} className="size-3.5" aria-hidden="true" /> {result}
            </p>
          )}
          {err && <p className="text-xs text-destructive">{err}</p>}
        </div>
      </FramePanel>
    </Frame>
  )
}
