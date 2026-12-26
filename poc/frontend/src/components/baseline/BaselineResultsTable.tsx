// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { Fragment, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { ChevronDownIcon, ChevronRightIcon, Wrench01Icon } from '@hugeicons/core-free-icons'

import { ruleTitle, type BaselineResult } from '@/lib/api/baseline'
import { useLang, useT } from '@/lib/i18n'
import { severityLabel } from '@/lib/severity'
import { cn } from '@/lib/utils'
import { baselineCopy } from '@/locales/baseline'
import { Badge } from '@/components/reui/badge'
import { Frame, FramePanel } from '@/components/reui/frame'
import { VERDICT_STYLE, verdictLabel } from './verdictStyle'

/**
 * 基线结果表，行可展开看整改建议。检查结果 tab 和历史轮次下钻共用。
 * 后端只在未通过 / 待人工时给 remediation，所以只有那些行可展开。
 */
export function BaselineResultsTable({ results }: { results: BaselineResult[] }) {
  const t = useT(baselineCopy)
  const lang = useLang()
  const [expanded, setExpanded] = useState<string | null>(null)
  return (
    <Frame dense spacing="sm" className="overflow-hidden">
      <FramePanel className="p-0 shadow-none">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-border text-xs text-muted-foreground">
              <tr>
                <th scope="col" className="w-8 px-2 py-2"><span className="sr-only">{t('expandRow')}</span></th>
                <th scope="col" className="px-3 py-2 font-medium">{t('colHost')}</th>
                <th scope="col" className="px-3 py-2 font-medium">{t('colRule')}</th>
                <th scope="col" className="px-3 py-2 font-medium">{t('colCategory')}</th>
                <th scope="col" className="px-3 py-2 font-medium">{t('colSeverity')}</th>
                <th scope="col" className="px-3 py-2 font-medium">{t('colVerdict')}</th>
                <th scope="col" className="px-3 py-2 font-medium">{t('colActual')}</th>
              </tr>
            </thead>
            <tbody>
              {results.map((r) => {
                const key = `${r.hostid}:${r.rule_id}`
                const open = expanded === key
                const hasDetail = !!r.remediation
                const st = VERDICT_STYLE[r.verdict] ?? VERDICT_STYLE.error
                return (
                  <Fragment key={key}>
                    <tr className={cn('border-b border-border hover:bg-muted/50', open && 'bg-muted/50')}>
                      <td className="px-2 py-2 text-muted-foreground">
                        {hasDetail && (
                          <button
                            type="button"
                            aria-expanded={open}
                            aria-label={t('expandRow')}
                            onClick={() => setExpanded(open ? null : key)}
                            className="flex rounded p-0.5 hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                          >
                            <HugeiconsIcon
                              icon={open ? ChevronDownIcon : ChevronRightIcon}
                              strokeWidth={2}
                              className="size-4"
                            />
                          </button>
                        )}
                      </td>
                      <td className="px-3 py-2 font-mono text-xs">{r.host}</td>
                      <td className="px-3 py-2">
                        <div className="font-medium">{ruleTitle(r, lang)}</div>
                        <div className="font-mono text-10 text-muted-foreground">{r.rule_id}</div>
                      </td>
                      <td className="px-3 py-2 text-xs text-muted-foreground">{r.category}</td>
                      <td className="px-3 py-2 text-xs">{severityLabel(r.severity)}</td>
                      <td className="px-3 py-2">
                        <Badge size="sm" variant={st.variant}>{verdictLabel(r.verdict)}</Badge>
                      </td>
                      <td className={cn('px-3 py-2 text-xs', r.verdict === 'fail' ? 'text-destructive' : 'text-muted-foreground')}>
                        {r.actual}
                      </td>
                    </tr>
                    {open && hasDetail && (
                      <tr className="border-b border-border bg-muted/50">
                        <td />
                        <td colSpan={6} className="px-3 pt-1 pb-4">
                          <div className="flex items-start gap-2 rounded-lg bg-background px-3 py-2">
                            <HugeiconsIcon icon={Wrench01Icon} strokeWidth={2} className="mt-0.5 size-4 shrink-0 text-info" aria-hidden="true" />
                            <div>
                              <div className="text-xs font-medium text-info">{t('fieldRemediation')}</div>
                              <div className="mt-0.5 text-xs whitespace-pre-wrap text-foreground">{r.remediation}</div>
                            </div>
                          </div>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                )
              })}
              {results.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-3 py-10 text-center text-sm text-muted-foreground">
                    {t('emptyFiltered')}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </FramePanel>
    </Frame>
  )
}
