// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type {
  InspectionChannel, InspectionCheck, InspectionConfig, InspectionTask,
} from '@/lib/api'
import type { NotifyTargetSummary } from '@/lib/api/inspection'

/* 巡检页的纯逻辑。页面只管画。 */

export function newId(prefix: string): string {
  const rand = typeof crypto !== 'undefined' && crypto.randomUUID
    ? crypto.randomUUID()
    : Math.random().toString(36).slice(2)
  return `${prefix}-${rand.replace(/-/g, '').slice(0, 8)}`
}

export function toggleIn(arr: string[], id: string): string[] {
  return arr.includes(id) ? arr.filter((x) => x !== id) : [...arr, id]
}

export function isDirty(draft: InspectionConfig | null, saved: InspectionConfig | null): boolean {
  return draft !== null && saved !== null && JSON.stringify(draft) !== JSON.stringify(saved)
}

/** 「立即巡检」跑的是服务端已保存的任务；还没保存的新任务会 404。 */
export function isTaskSaved(saved: InspectionConfig | null, taskId: string): boolean {
  return !!saved?.tasks.some((t) => t.id === taskId)
}

export interface NotifyOption {
  id: string
  label: string
  /** feishu / dingtalk / …；巡检自带的 webhook 恒为 feishu。 */
  channel: string
  /** 'target' = 通知页的目标；'inline' = 巡检自带的飞书 webhook。 */
  source: 'target' | 'inline'
  enabled: boolean
}

/**
 * 任务可选的通知去向：通知页的目标在前（新的正路），巡检自带 webhook 在后（兼容）。
 * 任务里引用了、但两边都已经找不到的 id 也列出来（enabled=false），否则它会从
 * 界面上消失却还留在配置里，谁也删不掉。
 */
export function notifyOptions(
  targets: NotifyTargetSummary[],
  inline: InspectionChannel[],
  referenced: string[] = [],
): NotifyOption[] {
  const out: NotifyOption[] = []
  const seen = new Set<string>()
  for (const t of targets) {
    if (seen.has(t.id)) continue
    seen.add(t.id)
    out.push({ id: t.id, label: t.name || t.id, channel: t.channel, source: 'target', enabled: t.enabled !== false })
  }
  for (const c of inline) {
    if (seen.has(c.id)) continue
    seen.add(c.id)
    out.push({ id: c.id, label: c.id, channel: c.type, source: 'inline', enabled: true })
  }
  for (const id of referenced) {
    if (seen.has(id)) continue
    seen.add(id)
    out.push({ id, label: id, channel: '', source: 'target', enabled: false })
  }
  return out
}

export function newTask(templateId: string): InspectionTask {
  return {
    id: newId('task'),
    name: '',
    cron: '0 8 * * *',
    enabled: true,
    host_group: '',
    checks: [],
    template: templateId,
    channels: [],
  }
}

export type CheckDraftError = 'idRequired' | 'idExists' | 'itemKeyRequired' | 'thresholdNaN'

/** 新增检查项的校验，和 backend/inspection/config.py `_validate_check` 对齐。 */
export function validateCheck(c: InspectionCheck, existingIds: string[]): CheckDraftError | null {
  if (!c.id.trim()) return 'idRequired'
  if (existingIds.includes(c.id.trim())) return 'idExists'
  if (c.type === 'metric_threshold' && !c.item_key.trim()) return 'itemKeyRequired'
  if (!Number.isFinite(c.threshold)) return 'thresholdNaN'
  return null
}

/** cron 只校验段数（后端也只校验这个）；空 = 不自动跑。 */
export function cronValid(cron: string): boolean {
  const s = cron.trim()
  return s === '' || s.split(/\s+/).length === 5
}

export function reportFilename(taskId: string, createdAt: string): string {
  const ts = (createdAt || new Date().toISOString()).replace(/[:.]/g, '-').slice(0, 19)
  return `inspection-${taskId}-${ts}.md`
}
