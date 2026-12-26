// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { createFileRoute } from '@tanstack/react-router'

import { RealtimeAlertsPage } from '@/pages/RealtimeAlertsPage'

/** 告警页的两个深链参数：`?alert=<alert_id>` 打开那一条的详情，`?rule=<关键字>`
 *  把列表预过滤到某个触发器 —— 网络态势的「最新告警」「最吵的触发器」发过来的。 */
export interface AlertsSearch {
  alert?: string
  rule?: string
}

export const Route = createFileRoute('/_app/alerts')({
  validateSearch: (search: Record<string, unknown>): AlertsSearch => ({
    alert: typeof search.alert === 'string' && search.alert ? search.alert : undefined,
    rule: typeof search.rule === 'string' && search.rule ? search.rule : undefined,
  }),
  component: RealtimeAlertsPage,
})
