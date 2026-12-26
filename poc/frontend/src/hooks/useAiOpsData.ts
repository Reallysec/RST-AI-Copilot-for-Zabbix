// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useState } from 'react'

import { useCanPage } from '@/hooks/useGate'
import type { AuditSummary, Provider } from '@/components/ai/AiOpsOverview'
import { adminApi } from '@/lib/api/admin'

/**
 * 会调模型的审计动作（后端 `audit.write_event(...)` 的第一个实参，路由上挂着
 * `@llm_post` 的那几条）。「调用量」只数这些 —— 不然登录、改设置也算成了模型调用。
 * `execute` 不算：它是查询执行，只在少数自动修复时才碰模型。
 */
export const LLM_CALL_ACTIONS = [
  'generate', 'explain_log', 'explain_result', 'investigate_alert', 'detection_rule_generate',
  'triage_batch', 'incident_report', 'maintenance_draft', 'platform_interpret',
] as const

export type ProviderHealth = 'off' | 'failing' | 'untested' | 'ok'

/**
 * 一个 provider 现在的状态。一次都没调用过、也没失败过的不叫「正常」——
 * 那是「还没试过」，地址或 Key 填错了也是这个样子。
 */
export function providerHealth(p: Pick<Provider, 'enabled' | 'consec_failures' | 'total_calls' | 'last_ok_at'>): ProviderHealth {
  if (!p.enabled) return 'off'
  if ((p.consec_failures ?? 0) >= 1) return 'failing'
  if ((p.total_calls ?? 0) === 0 && p.last_ok_at == null) return 'untested'
  return 'ok'
}

/** 过去 24 小时。和调用审计页的默认窗口一致。 */
function since24h(): string {
  return new Date(Date.now() - 24 * 3600_000).toISOString()
}

/**
 * 这一页三块（指标卡、故障转移链、调用活动）共用同一份数据；hook 拉一次，
 * 页面分发，免得三块各发一遍 /api/llm/providers。
 */
export function useAiOpsData() {
  // 调用量那一路来自 GET /api/audit/events，那条要 audit.view（三员分立时管理员也没有）。非管理员拿到的是 403，
  // 而 403 被折进 `auditOff` 就成了「审计没开」——一句不真的话：审计开着，是这个
  // 账号读不到。所以这里根本不发那个请求，卡片直接说「仅管理员可见」。
  const canConfig = useCanPage('config.manage')
  const isAdmin = useCanPage('audit.view')
  const [providers, setProviders] = useState<Provider[] | null>(null)
  const [summary, setSummary] = useState<AuditSummary | null>(null)
  const [auditOff, setAuditOff] = useState(false)
  // 「保存并重载」之后模型路由变了：页面调 refresh() 让指标卡和故障转移链跟着重拉。
  const [tick, setTick] = useState(0)
  const refresh = useCallback(() => setTick((n) => n + 1), [])

  useEffect(() => {
    let alive = true
    if (canConfig) {
      void adminApi.llmProviders()
        .then((r) => { if (alive) setProviders(r.providers as Provider[]) })
        .catch(() => { if (alive) setProviders([]) })
    } else if (canConfig === false) {
      setProviders([])
    }
    // 审计可能整个是关的（系统设置里的开关）。取不到就不画调用那一路，
    // 而不是画成 0 —— 「没记」和「没有调用」是两个答案。
    if (isAdmin) {
      void adminApi.auditEvents({ from_ts: since24h(), size: 1, action: LLM_CALL_ACTIONS.join(',') })
        .then((r) => {
          if (!alive) return
          if (r.audit_enabled === false) setAuditOff(true)
          if (r.summary) setSummary(r.summary as AuditSummary)
        })
        .catch(() => { if (alive) setAuditOff(true) })
    }
    return () => { alive = false }
  }, [isAdmin, canConfig, tick])

  return { isAdmin: isAdmin === true, providers, summary, auditOff, refresh }
}
