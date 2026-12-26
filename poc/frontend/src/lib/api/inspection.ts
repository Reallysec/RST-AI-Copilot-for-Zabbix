// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { request } from '@/lib/api'

/*
 * 巡检页要的通知目标。巡检任务的 `channels` 里既可以是巡检自带的飞书 webhook
 * （config.channels 的 id），也可以是「通知」页里配的任意目标 id
 * （backend/inspection/notify.py `_resolve_targets`）。这里只读目标列表，
 * 管理目标在通知页。
 */
export interface NotifyTargetSummary {
  id: string
  name: string
  /** feishu / dingtalk / wecom / teams / slack / email */
  channel: string
  enabled?: boolean
}

export interface NotifyTargetsResult {
  targets: NotifyTargetSummary[]
  channels?: Array<{ kind: string; label: string }>
}

export function fetchNotifyTargets(): Promise<NotifyTargetsResult> {
  return request<NotifyTargetsResult>('/api/notify/config')
}
