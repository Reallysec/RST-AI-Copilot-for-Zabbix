// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useRef, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { ArrowLeft01Icon, ChevronRightIcon } from '@hugeicons/core-free-icons'

import type { ApiError } from '@/lib/api'
import { baselineApi, type BaselineResult, type BaselineRunSummary } from '@/lib/api/baseline'
import { useT, uiLocale } from '@/lib/i18n'
import { baselineCopy } from '@/locales/baseline'
import { BlockError, BlockLoading } from '@/components/shared/block-states'
import { Frame, FramePanel } from '@/components/reui/frame'
import { Button } from '@/components/ui/button'
import { BaselineResultsTable } from './BaselineResultsTable'

function formatTs(ts: string): string {
  if (!ts) return '—'
  const d = new Date(ts)
  return Number.isNaN(d.getTime()) ? ts : d.toLocaleString(uiLocale())
}

export function BaselineRunsTab() {
  const t = useT(baselineCopy)
  const [runs, setRuns] = useState<BaselineRunSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<BaselineRunSummary | null>(null)
  const [results, setResults] = useState<BaselineResult[]>([])
  const [loadingResults, setLoadingResults] = useState(false)

  async function loadRuns() {
    setLoading(true)
    setError(null)
    try {
      setRuns((await baselineApi.runs(50)).runs)
    } catch (e) {
      setError((e as ApiError).message || t('errLoadRuns'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadRuns()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // 代次守卫：先点 A 再点 B（或点了就返回），A 的慢响应不能把结果填进 B / 列表视图。
  const runGen = useRef(0)

  async function openRun(run: BaselineRunSummary) {
    const gen = ++runGen.current
    setSelected(run)
    setResults([])
    setLoadingResults(true)
    setError(null)
    try {
      const r = (await baselineApi.results({ run_id: run.run_id })).results
      if (gen === runGen.current) setResults(r)
    } catch (e) {
      if (gen === runGen.current) setError((e as ApiError).message || t('errLoadResults'))
    } finally {
      if (gen === runGen.current) setLoadingResults(false)
    }
  }

  // 错误条和视图并排，不替换视图：下钻失败时「返回轮次列表」还在。
  const banner = error ? (
    <BlockError
      message={error}
      className="mb-4"
      onRetry={() => (selected ? void openRun(selected) : void loadRuns())}
      onDismiss={() => setError(null)}
    />
  ) : null

  if (selected) {
    return (
      <div>
        {banner}
        <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
          <Button
            variant="secondary"
            size="sm"
            onClick={() => {
              runGen.current++
              setSelected(null)
              setResults([])
              setLoadingResults(false)
            }}
          >
            <HugeiconsIcon icon={ArrowLeft01Icon} strokeWidth={2} className="size-3.5" aria-hidden="true" /> {t('backToRuns')}
          </Button>
          <span className="font-mono text-xs text-muted-foreground">{selected.run_id}</span>
          <span className="ml-auto text-xs text-muted-foreground">
            {t('runSummary', {
              score: selected.score ?? t('notScored'),
              pass: selected.pass,
              fail: selected.fail,
              results: results.length,
            })}
          </span>
        </div>
        {loadingResults ? <BlockLoading /> : <BaselineResultsTable results={results} />}
      </div>
    )
  }

  return (
    <div>
      {banner}
      {loading ? (
        <BlockLoading />
      ) : (
        <Frame dense spacing="sm" className="overflow-hidden">
          <FramePanel className="p-0 shadow-none">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-border text-xs text-muted-foreground">
                  <tr>
                    <th scope="col" className="px-3 py-2 font-medium">{t('colFinishedAt')}</th>
                    <th scope="col" className="px-3 py-2 font-medium">{t('colRunId')}</th>
                    <th scope="col" className="px-3 py-2 font-medium">{t('colTrigger')}</th>
                    <th scope="col" className="px-3 py-2 font-medium">{t('colScore')}</th>
                    <th scope="col" className="px-3 py-2 font-medium">{t('colPassFail')}</th>
                    <th scope="col" className="px-3 py-2 font-medium">{t('colHostsRules')}</th>
                    <th scope="col" className="w-8 px-2 py-2" />
                  </tr>
                </thead>
                <tbody>
                  {runs.map((run) => (
                    <tr
                      key={run.run_id}
                      onClick={() => void openRun(run)}
                      className="cursor-pointer border-b border-border hover:bg-muted/50"
                    >
                      <td className="px-3 py-2 text-xs">{formatTs(run.finished_at)}</td>
                      <td className="px-3 py-2 font-mono text-10 text-muted-foreground">{run.run_id}</td>
                      <td className="px-3 py-2 text-xs text-muted-foreground">{run.trigger}</td>
                      <td className="px-3 py-2 font-semibold tabular-nums">{run.score ?? t('notScored')}</td>
                      <td className="px-3 py-2 text-xs tabular-nums">
                        <span className="text-success">{run.pass}</span>
                        {' / '}
                        <span className="text-destructive">{run.fail}</span>
                      </td>
                      <td className="px-3 py-2 text-xs text-muted-foreground tabular-nums">
                        {run.host_count} × {run.rule_count}
                      </td>
                      <td className="px-2 py-2 text-muted-foreground">
                        {/* 整行可点是给鼠标的；键盘走这个按钮。 */}
                        <button
                          type="button"
                          aria-label={t('openRun', { id: run.run_id })}
                          onClick={(e) => {
                            e.stopPropagation()
                            void openRun(run)
                          }}
                          className="flex rounded p-0.5 hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                        >
                          <HugeiconsIcon icon={ChevronRightIcon} strokeWidth={2} className="size-4" />
                        </button>
                      </td>
                    </tr>
                  ))}
                  {runs.length === 0 && (
                    <tr>
                      <td colSpan={7} className="px-3 py-10 text-center text-sm text-muted-foreground">
                        {t('runsEmpty')}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </FramePanel>
        </Frame>
      )}
    </div>
  )
}
