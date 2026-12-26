// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/* 触发器与监控配置页的纯函数：路由参数、置信度色调、导出文件名。单测在 rulesView.test.ts。 */

export const RULES_TABS = ['trigger', 'item-key', 'template', 'lld', 'unsupported'] as const
export type RulesTab = (typeof RULES_TABS)[number]

export interface RulesSearch {
  tab?: RulesTab
  /** 从对话带过来的意图 / 问题，填进当前标签页的输入框。 */
  q?: string
  /** 主机组 */
  index?: string
  host?: string
}

function str(v: unknown, max: number): string | undefined {
  return typeof v === 'string' && v.trim() ? v.trim().slice(0, max) : undefined
}

/** TanStack `validateSearch`：只收认识的键，未知 tab 丢掉。 */
export function parseRulesSearch(search: Record<string, unknown>): RulesSearch {
  const tab = RULES_TABS.find((x) => x === search.tab)
  const out: RulesSearch = {}
  if (tab) out.tab = tab
  const q = str(search.q, 2000)
  if (q) out.q = q
  const index = str(search.index, 255)
  if (index) out.index = index
  const host = str(search.host, 255)
  if (host) out.host = host
  return out
}

export function confidenceTone(c: string | null | undefined): 'sev-info' | 'gray' | 'sev-medium' {
  if (c === 'high') return 'sev-info'
  if (c === 'medium') return 'gray'
  return 'sev-medium'
}

/** 下载文件名：去掉 Windows/URL 不认的字符，截 48 字。 */
export function safeFileName(name: unknown, fallback: string): string {
  const s = String(name ?? '').replace(/[\\/<>:"|?*]+/g, '_').trim().slice(0, 48)
  return s || fallback
}

export function downloadJson(filename: string, data: unknown): void {
  const blob = new Blob([JSON.stringify(data, null, 2) + '\n'], { type: 'application/json;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
