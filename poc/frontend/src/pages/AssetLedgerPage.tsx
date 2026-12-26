// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useRef, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { AlertCircleIcon, Loading03Icon, Search01Icon, ServerStack01Icon, Upload01Icon } from '@hugeicons/core-free-icons'

import type { ApiError } from '@/lib/api'
import { assetsApi, type AssetEntry, type AssetSource, type AssetStatus, type AssetSummary } from '@/lib/api/assets'
import { useT } from '@/lib/i18n'
import { assetsCopy, type AssetsKey } from '@/locales/assets'
import { AssetCsvCard } from '@/components/assets/AssetCsvCard'
import { MetricGrid } from '@/components/metric-grid'
import { AdminOnlyView } from '@/components/gated-button'
import { BlockLoading } from '@/components/shared/block-states'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Frame, FramePanel } from '@/components/reui/frame'
import { PageHeader } from '@/components/shell/page-header'
import { useCanPage } from '@/hooks/useGate'
import { Button } from '@/components/ui/button'
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
import { InputGroup, InputGroupAddon, InputGroupInput } from '@/components/ui/input-group'
import { Pill } from '@/components/ui/Pill'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'

/*
 * 设备台账 —— Zabbix 主机（资产清单 + sysDescr 解析出的厂商/型号/版本）合并 CSV
 * 补充的重要性、负责人、部门。只有资产，没有身份（产品定位：网络运维）。
 *
 * 第一块是覆盖率，不是导入：列写错、主机名带域名后缀都会让关联全部落空，而界面
 * 上一切正常。接口整组只给管理员（台账含负责人信息），非管理员不挂载数据视图。
 */

const PAGE = 50

const CRIT_TONE: Record<string, 'gray' | 'sev-medium' | 'sev-high' | 'sev-critical'> = {
  low: 'gray', medium: 'sev-medium', high: 'sev-high', critical: 'sev-critical',
}

const SOURCE: Record<AssetSource, { label: AssetsKey; tone: 'gray' | 'blue' | 'sev-medium' }> = {
  zabbix: { label: 'srcZabbix', tone: 'gray' },
  'zabbix+csv': { label: 'srcBoth', tone: 'blue' },
  csv: { label: 'srcCsv', tone: 'sev-medium' },
}

export function AssetLedgerPage() {
  const t = useT(assetsCopy)
  const isAdmin = useCanPage('config.manage')
  if (isAdmin === null) return null // /api/me 未回：先不挂载，免得发出注定 403 的请求
  if (!isAdmin) return <AdminOnlyView title={t('title')} />
  return <AssetLedgerView />
}

function AssetLedgerView() {
  const t = useT(assetsCopy)
  const [summary, setSummary] = useState<AssetSummary | null>(null)
  const [status, setStatus] = useState<AssetStatus | null>(null)
  const [term, setTerm] = useState('')
  const [q, setQ] = useState('')
  const [rows, setRows] = useState<AssetEntry[]>([])
  const [total, setTotal] = useState(0)
  const [next, setNext] = useState<number | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadingMore, setLoadingMore] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const importRef = useRef<HTMLElement>(null)

  // 空台账的下一步就是导入：滚到导入卡片并直接打开它的文件选择框。
  const startImport = () => {
    const section = importRef.current
    section?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    section?.querySelector<HTMLButtonElement>('[data-testid="asset-csv-upload"]')?.click()
  }

  // 输入框和真正发出去的关键词隔一层 300ms 防抖。
  useEffect(() => {
    const id = setTimeout(() => setQ(term.trim()), 300)
    return () => clearTimeout(id)
  }, [term])

  const loadSummary = useCallback(async () => {
    // 覆盖率 / 数据源读不出来不该挡住列表。
    const [s, st] = await Promise.all([
      assetsApi.summary().catch(() => null),
      assetsApi.status().catch(() => null),
    ])
    setSummary(s)
    setStatus(st)
  }, [])

  /* 代次守卫：防抖搜索连打时只认最后一次发出的请求，翻页在飞时改关键词也不会把
     旧页 append 到新结果后面。 */
  const reqRef = useRef(0)

  const load = useCallback(async () => {
    const reqId = ++reqRef.current
    setLoading(true)
    setError(null)
    try {
      const r = await assetsApi.entries({ q: q || undefined, limit: PAGE })
      if (reqId !== reqRef.current) return
      setRows(r.rows)
      setTotal(r.total)
      setNext(r.next)
    } catch (e) {
      if (reqId !== reqRef.current) return
      setError((e as ApiError).message || t('errLoad'))
    } finally {
      // 旧请求晚回来时别把新请求的 loading 关掉。
      if (reqId === reqRef.current) setLoading(false)
    }
  }, [q, t])

  useEffect(() => {
    void load()
  }, [load])

  useEffect(() => {
    void loadSummary()
  }, [loadSummary])

  const loadMore = async () => {
    if (next == null) return
    const reqId = ++reqRef.current
    setLoadingMore(true)
    try {
      const r = await assetsApi.entries({ q: q || undefined, limit: PAGE, after: next })
      if (reqId !== reqRef.current) return
      setRows((prev) => [...prev, ...r.rows])
      setTotal(r.total)
      setNext(r.next)
    } catch (e) {
      if (reqId !== reqRef.current) return
      setError((e as ApiError).message || t('errLoad'))
    } finally {
      setLoadingMore(false)
    }
  }

  const afterImport = () => {
    void load()
    void loadSummary()
  }

  const cov = summary?.coverage
  const counts = summary?.counts

  return (
    <div className="@container flex w-full flex-col gap-5">
      <PageHeader title={t('title')} />

      <section aria-label={t('secCoverage')} className="flex min-w-0 flex-col gap-3">
        <MetricGrid
          cards={[
            {
              title: t('kpiCoverage'),
              value: cov ? (cov.ratio == null ? '—' : `${Math.round(cov.ratio * 100)}%`) : '—',
              detail: cov && cov.hosts > 0
                ? t('coverageDetail', { hosts: cov.hosts, withCsv: cov.with_csv })
                : t('coverageNoHosts'),
            },
            {
              title: t('kpiAssets'),
              value: counts ? String(counts.assets) : '—',
              detail: counts ? t('kpiAssetsLabel', { zabbix: counts.zabbix, csv: counts.csv }) : '—',
            },
            {
              title: t('kpiInventory'),
              value: cov ? String(cov.with_vendor_model) : '—',
              detail: t('kpiInventoryLabel'),
            },
            {
              title: t('kpiCsvOnly'),
              value: counts ? String(counts.csv_only) : '—',
              detail: t('kpiCsvOnlyLabel'),
              tone: counts && counts.csv_only > 0 ? 'warning' : undefined,
            },
          ]}
        />
      </section>

      {status?.zabbix_error && (
        <Alert variant="warning">
          <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" aria-hidden="true" />
          <AlertDescription>{t('zabbixError', { error: status.zabbix_error })}</AlertDescription>
        </Alert>
      )}

      <section aria-label={t('secFilter')} className="flex flex-wrap items-center gap-3">
        <InputGroup className="w-full sm:w-80">
          <InputGroupAddon align="inline-start">
            <HugeiconsIcon icon={Search01Icon} strokeWidth={2} aria-hidden="true" className="size-4" />
          </InputGroupAddon>
          <InputGroupInput
            type="search"
            placeholder={t('searchPlaceholder')}
            aria-label={t('searchAria')}
            value={term}
            onChange={(e) => setTerm(e.target.value)}
          />
        </InputGroup>
        <span className="font-mono text-xs text-muted-foreground">
          {q ? t('countMatched', { n: total }) : t('countTotal', { n: total })}
        </span>
      </section>

      {error && (
        <Alert variant="destructive">
          <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" aria-hidden="true" />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      <section aria-label={t('secList')} className="flex min-w-0 flex-col gap-5">
        <Frame className="w-full min-w-0">
          <FramePanel className="p-0!">
            {loading ? (
              <BlockLoading />
            ) : rows.length === 0 ? (
              <Empty>
                <EmptyHeader>
                  <EmptyMedia variant="icon">
                    <HugeiconsIcon icon={ServerStack01Icon} strokeWidth={2} />
                  </EmptyMedia>
                  <EmptyTitle>{q ? t('emptyFilteredTitle') : t('emptyTitle')}</EmptyTitle>
                  <EmptyDescription>{q ? t('emptyFilteredDesc') : t('emptyDesc')}</EmptyDescription>
                </EmptyHeader>
                {!q && (
                  <EmptyContent>
                    <Button size="sm" onClick={startImport} data-testid="asset-empty-import">
                      <HugeiconsIcon icon={Upload01Icon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
                      {t('csvUpload')}
                    </Button>
                  </EmptyContent>
                )}
              </Empty>
            ) : (
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{t('colName')}</TableHead>
                      <TableHead>{t('colHostIp')}</TableHead>
                      <TableHead>{t('colDevice')}</TableHead>
                      <TableHead>{t('colLocation')}</TableHead>
                      <TableHead className="w-[110px]">{t('colCriticality')}</TableHead>
                      <TableHead>{t('colOwner')}</TableHead>
                      <TableHead className="w-[120px]">{t('colSource')}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {rows.map((r) => {
                      const src = SOURCE[r.source] ?? SOURCE.zabbix
                      return (
                        <TableRow key={r.id}>
                          <TableCell className="font-medium">{r.name || '—'}</TableCell>
                          <TableCell className="font-mono text-xs">
                            {[r.host !== r.name ? r.host : '', r.ip].filter(Boolean).join(' · ') || '—'}
                          </TableCell>
                          <TableCell className="text-xs">
                            {[r.vendor, r.model, r.version].filter(Boolean).join(' · ') || '—'}
                          </TableCell>
                          <TableCell className="text-xs">{r.location || '—'}</TableCell>
                          <TableCell>
                            {r.criticality
                              ? <Pill tone={CRIT_TONE[r.criticality.toLowerCase()] ?? 'gray'}>{r.criticality}</Pill>
                              : '—'}
                          </TableCell>
                          <TableCell className="text-xs">
                            {[r.owner, r.department].filter(Boolean).join(' · ') || '—'}
                          </TableCell>
                          <TableCell>
                            <span title={r.source === 'csv' ? t('srcCsvHint') : undefined}>
                              <Pill tone={src.tone}>{t(src.label)}</Pill>
                            </span>
                          </TableCell>
                        </TableRow>
                      )
                    })}
                  </TableBody>
                </Table>
              </div>
            )}
          </FramePanel>
        </Frame>

        {next != null && (
          <Button variant="outline" className="self-center" disabled={loadingMore || loading} onClick={() => void loadMore()}>
            {loadingMore && <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-4 animate-spin" aria-hidden="true" />}
            {t('loadMore', { n: total - rows.length })}
          </Button>
        )}
      </section>

      {/* 导入沉到最下面：一次性动作，上面两块才是天天看的。 */}
      <section ref={importRef} aria-label={t('secImport')}>
        <AssetCsvCard onImported={afterImport} />
      </section>
    </div>
  )
}
