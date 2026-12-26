// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useMemo, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  CheckmarkCircle02Icon, HelpCircleIcon, Loading03Icon, RefreshIcon,
  SparklesIcon, TriangleAlertIcon,
} from '@hugeicons/core-free-icons'

import type { ApiError } from '@/lib/api'
import {
  platformApi, type PlatformInterpretation, type PlatformReport, type PlatformVerdict,
} from '@/lib/api/platform'
import { useT } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { platformCopy, type PlatformKey } from '@/locales/platform'
import { MetricGrid, type MetricCardData } from '@/components/metric-grid'
import { CheckGroups } from '@/components/platform/CheckGroups'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { PageHeader } from '@/components/shell/page-header'
import { Button } from '@/components/ui/button'

/*
 * Zabbix 自身体检 —— 队列、poller/syncer 忙碌度、缓存、proxy、HA 节点、不支持的监控项。
 *
 * 判定全在后端，是确定性规则、不调 LLM，所以进页就跑。每条给出结论 + 可粘贴的
 * 处置建议：产品只读，不代客户改 zabbix_server.conf。
 *
 * 版式：顶上三张指标卡，AI 解读，下面按「需处理 / 查不了 /
 * 通过」折叠分组。
 */

const OVERALL_KEY: Record<PlatformVerdict, PlatformKey> = {
  ok: 'overallOk',
  warn: 'overallWarn',
  fail: 'overallFail',
  unknown: 'overallUnknown',
}

function formatTime(iso: string) {
  const d = new Date(iso)
  return Number.isNaN(d.getTime())
    ? '—'
    : `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

export function PlatformPage() {
  const t = useT(platformCopy)
  const [report, setReport] = useState<PlatformReport | null>(null)
  const [reading, setReading] = useState<PlatformInterpretation | null>(null)
  const [loading, setLoading] = useState(true)
  const [explaining, setExplaining] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [readError, setReadError] = useState<string | null>(null)

  const explain = useCallback(async () => {
    setExplaining(true)
    setReadError(null)
    try {
      const r = await platformApi.interpret()
      setReport(r.report)
      setReading(r.interpretation)
    } catch (e) {
      setReadError((e as ApiError)?.message || t('errInterpret'))
    } finally {
      setExplaining(false)
    }
  }, [t])

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    setReading(null)
    setReadError(null)
    try {
      const r = await platformApi.checkup()
      setReport(r)
      // 真有异常时不等用户点：坏掉的 server 不该还要多点一下才看得到该先做什么。
      if (r.verdict === 'fail') void explain()
    } catch (e) {
      setError((e as ApiError)?.message || t('errCheckup'))
    } finally {
      setLoading(false)
    }
  }, [explain, t])

  useEffect(() => {
    void load()
    // 只在进页时跑一次；切语言不重跑体检（结论文案由后端给）。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const overall = (report?.verdict ?? 'unknown') as PlatformVerdict

  /* 通过 / 需处理（fail+warn）/ 查不了。fail 和 warn 合成一格：这一屏要回答的是
   * 「今天要做几件事」。 */
  const cards = useMemo<MetricCardData[]>(() => {
    if (!report) return []
    const c = report.counts ?? {}
    const fail = c.fail ?? 0
    const todo = fail + (c.warn ?? 0)
    return [
      {
        title: t('kpiOk'),
        detail: t('kpiOkLabel', { n: report.checks.length }),
        value: String(c.ok ?? 0),
        tone: 'success',
        icon: <HugeiconsIcon icon={CheckmarkCircle02Icon} strokeWidth={2} aria-hidden="true" />,
      },
      {
        title: t('kpiTodo'),
        detail: t('kpiTodoLabel', { fail, warn: c.warn ?? 0 }),
        value: String(todo),
        tone: fail > 0 ? 'destructive' : todo > 0 ? 'warning' : undefined,
        badge:
          fail > 0
            ? { label: t('verdictFail'), tone: 'destructive' }
            : todo > 0
              ? { label: t('verdictWarn'), tone: 'warning' }
              : undefined,
        icon: <HugeiconsIcon icon={TriangleAlertIcon} strokeWidth={2} aria-hidden="true" />,
      },
      {
        title: t('kpiUnknown'),
        detail: t('kpiUnknownLabel'),
        value: String(c.unknown ?? 0),
        icon: <HugeiconsIcon icon={HelpCircleIcon} strokeWidth={2} aria-hidden="true" />,
      },
    ]
  }, [report, t])

  return (
    <div className="@container flex w-full flex-col gap-5">
      <PageHeader
        title={t('title')}
        actions={
          <div className="flex items-center gap-2">
            {report && report.verdict !== 'ok' && !reading && (
              <Button variant="outline" onClick={() => void explain()} disabled={explaining}>
                <HugeiconsIcon
                  icon={explaining ? Loading03Icon : SparklesIcon}
                  strokeWidth={2}
                  className={cn('size-4', explaining && 'animate-spin')}
                  aria-hidden="true"
                />
                {explaining ? t('aiReading') : t('aiRead')}
              </Button>
            )}
            <Button onClick={() => void load()} disabled={loading || explaining}>
              <HugeiconsIcon
                icon={loading ? Loading03Icon : RefreshIcon}
                strokeWidth={2}
                className={cn('size-4', loading && 'animate-spin')}
                aria-hidden="true"
              />
              {loading ? t('checking') : t('recheck')}
            </Button>
          </div>
        }
      />

      {error && (
        <Alert variant="destructive">
          <HugeiconsIcon icon={TriangleAlertIcon} strokeWidth={2} className="size-4" aria-hidden="true" />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {report && (
        <>
          <p className="-mb-2 text-xs text-muted-foreground">
            {t('descDone', {
              overall: t(OVERALL_KEY[overall]),
              server: report.server_host,
              time: formatTime(report.generated_at),
            })}
          </p>
          <section aria-label={t('secOverview')}>
            <MetricGrid cards={cards} />
          </section>

          {(reading || explaining || readError) && (
            <section aria-label={t('secAiRead')}>
              <ReadingCard reading={reading} busy={explaining} error={readError} />
            </section>
          )}

          <section aria-label={t('secChecks')}>
            <CheckGroups checks={report.checks} />
          </section>
        </>
      )}

      {!report && loading && (
        <Frame spacing="sm">
          <FramePanel role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
            <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-4 animate-spin" aria-hidden="true" />
            {t('checkingServer')}
          </FramePanel>
        </Frame>
      )}
    </div>
  )
}

function ReadingCard({
  reading,
  busy,
  error,
}: {
  reading: PlatformInterpretation | null
  busy: boolean
  error: string | null
}) {
  const t = useT(platformCopy)
  return (
    <Frame spacing="sm">
      <FrameHeader>
        <FrameTitle className="flex items-center gap-2 text-xs">
          <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
          {t('aiRead')}
          {reading?.rag_used && <span className="font-normal text-muted-foreground">{t('aiRagUsed')}</span>}
          {reading?.degraded && <span className="font-normal text-muted-foreground">{t('aiDegraded')}</span>}
        </FrameTitle>
      </FrameHeader>
      <FramePanel className="flex flex-col gap-3" aria-live="polite">
        {busy && !reading && (
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-4 animate-spin" aria-hidden="true" />
            {t('aiThinking')}
          </div>
        )}
        {error && <div role="alert" className="text-sm text-destructive">{error}</div>}

        {reading && (
          <>
            <p className="text-sm leading-relaxed">{reading.conclusion}</p>
            {reading.actions.length > 0 && (
              <ol className="flex flex-col gap-2.5">
                {reading.actions.map((a, i) => (
                  <li key={i} className="flex gap-2.5">
                    <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full bg-primary font-mono text-11 text-primary-foreground">
                      {i + 1}
                    </span>
                    <div className="flex min-w-0 flex-col gap-1">
                      <div className="text-sm font-medium">{a.title}</div>
                      {a.why && <p className="text-sm leading-relaxed text-muted-foreground">{a.why}</p>}
                      {a.how && (
                        <pre className="overflow-x-auto rounded-lg bg-muted/50 px-3 py-2 font-mono text-11 leading-[1.5] whitespace-pre-wrap">
                          {a.how}
                        </pre>
                      )}
                    </div>
                  </li>
                ))}
              </ol>
            )}
          </>
        )}
      </FramePanel>
    </Frame>
  )
}
