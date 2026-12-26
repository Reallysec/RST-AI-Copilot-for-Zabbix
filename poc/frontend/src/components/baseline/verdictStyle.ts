// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/* 基线判定的标签、徽标色、图表色，以及概览用到的纯函数。
 *
 * 单独一个模块：组件文件同时导出常量会破坏 Fast Refresh。判定这套词汇自己拥有
 * 颜色，但颜色由 Badge 的 variant 和主题 token 给，换主题跟着走。 */

import type { BadgeProps } from '@/components/reui/badge'
import type { BaselineRunSummary } from '@/lib/api/baseline'
import { translate } from '@/lib/i18n'
import { baselineCopy, type BaselineKey } from '@/locales/baseline'

export const VERDICTS = ['fail', 'pass', 'manual_review', 'error'] as const

export const VERDICT_STYLE: Record<string, { label: BaselineKey; variant: BadgeProps['variant']; fill: string }> = {
  pass: { label: 'verdictPass', variant: 'success-light', fill: 'var(--color-success)' },
  fail: { label: 'verdictFail', variant: 'destructive-light', fill: 'var(--color-destructive)' },
  error: { label: 'verdictError', variant: 'warning-light', fill: 'var(--color-warning)' },
  manual_review: { label: 'verdictManualReview', variant: 'info-light', fill: 'var(--color-info)' },
}

/** 认识的按当前语言翻，不认识的原样返回。 */
export function verdictLabel(verdict: string): string {
  const style = VERDICT_STYLE[verdict]
  return style ? translate(baselineCopy, style.label) : verdict
}

/* 历史轮次按时间正序。没打分的轮次跳过 —— 画成 0 分会读成「那天全挂了」。 */
export function trendPoints(runs: BaselineRunSummary[]): { period: string; value: number }[] {
  return runs
    .filter((r): r is BaselineRunSummary & { score: number } => r.score != null)
    .slice()
    .sort((a, b) => (a.started_at < b.started_at ? -1 : 1))
    .map((r) => ({ period: (r.started_at || '').slice(5, 16).replace('T', ' '), value: r.score }))
}

/* 判定分布，只留非零的。 */
export function verdictSlices(s: BaselineRunSummary) {
  return (['pass', 'fail', 'manual_review', 'error'] as const)
    .map((k) => [k, s[k]] as const)
    .filter(([, n]) => n > 0)
    .map(([k, n]) => ({ key: k, name: verdictLabel(k), count: n, color: VERDICT_STYLE[k].fill }))
}
