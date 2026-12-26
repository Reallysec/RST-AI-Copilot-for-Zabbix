// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useMemo } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { Activity02Icon, AlertCircleIcon } from '@hugeicons/core-free-icons'

import { useT, uiLocale } from '@/lib/i18n'
import { aiSettingsCopy } from '@/locales/aiSettings'
import { AiOpsOverview } from '@/components/ai/AiOpsOverview'
import { useAiOpsData } from '@/hooks/useAiOpsData'
import { useCanPage } from '@/hooks/useGate'
import { AdminOnlyView } from '@/components/gated-button'
import { FailoverChain } from '@/components/ai/FailoverChain'
import { ProvidersCard } from '@/components/ai/ProvidersCard'
import { EmbeddingCard } from '@/components/ai/EmbeddingCard'
import { TrendCard, type TrendStat } from '@/components/charts/trend-card'
import { PageHeader } from '@/components/shell/page-header'
import { FeedbackTab } from '@/components/ai/FeedbackTab'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

/*
 * AI 配置 — 模型接入、路由和 RAG 向量配置的总入口。
 *
 * 版式：指标卡一排 → 左「故障转移链」右「调用活动」
 * → 路由表（这里是可编辑的 ProvidersCard）→ Embedding。
 * 调用活动不画 token：审计事件里没有 token 用量，画的是调用 / 失败两条线。
 *
 * 「反馈」tab（仅管理员）：原来的失败用例独立页并进来（§0 决策）。
 * 整页要 config.manage；调用活动那一块另要 audit.view（三员分立时管理员没有）。
 */
export function AiSettingsPage() {
  const t = useT(aiSettingsCopy)
  const data = useAiOpsData()
  const { summary, auditOff, isAdmin } = data
  // 模型与 Embedding 配置读写都是 config.manage（§0 决策），整页按它挂。
  const canConfig = useCanPage('config.manage')

  const points = useMemo(
    () => (summary?.over_time ?? []).map((b) => ({ period: hourLabel(b.ts), value: b.count })),
    [summary],
  )
  const stats = useMemo<TrendStat[]>(() => {
    const calls = summary?.over_time.reduce((n, b) => n + b.count, 0) ?? 0
    const failed = summary?.over_time.reduce((n, b) => n + b.failed, 0) ?? 0
    return [
      { id: 'calls', label: t('actCalls'), value: calls.toLocaleString(uiLocale()), note: t('actCallsUnit'),
        icon: <HugeiconsIcon icon={Activity02Icon} strokeWidth={2} aria-hidden="true" /> },
      { id: 'failed', label: t('actFailed'), value: failed.toLocaleString(uiLocale()),
        note: calls > 0 ? `${((failed / calls) * 100).toFixed(1)}%` : '—',
        icon: <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} aria-hidden="true" /> },
    ]
  }, [summary, t])

  const overview = (
    <div className="flex flex-col gap-5">
      <section aria-label={t('secOverview')}>
        <AiOpsOverview data={data} />
      </section>
      <section aria-label={t('secChain')} className="grid auto-rows-fr items-stretch gap-5 @4xl:grid-cols-3">
        <div className="min-w-0">
          <FailoverChain providers={data.providers ?? []} />
        </div>
        <div className="min-w-0 @4xl:col-span-2">
          <TrendCard
            className="h-full min-w-0"
            title={t('actTitle')}
            stats={stats}
            points={points}
            valueLabel={t('actCallsUnit')}
            empty={!isAdmin ? t('actAdminOnly') : auditOff ? t('actAuditOff') : t('actNoCalls')}
          />
        </div>
      </section>
      <section aria-label={t('secRouting')}>
        <ProvidersCard onChanged={data.refresh} />
      </section>
      <section aria-label={t('secEmbedding')}>
        <EmbeddingCard />
      </section>
    </div>
  )

  if (canConfig === null) return null
  if (!canConfig) return <AdminOnlyView title={t('title')} />

  return (
    <div className="@container flex w-full flex-col gap-5">
      <PageHeader title={t('title')} />
      <Tabs defaultValue="overview" className="w-full gap-5">
        <TabsList>
          <TabsTrigger value="overview">{t('tabOverview')}</TabsTrigger>
          <TabsTrigger value="feedback">{t('tabFeedback')}</TabsTrigger>
        </TabsList>
        <TabsContent value="overview">{overview}</TabsContent>
        <TabsContent value="feedback">
          <FeedbackTab />
        </TabsContent>
      </Tabs>
    </div>
  )
}

function hourLabel(ts: string): string {
  const d = new Date(ts)
  return Number.isNaN(d.getTime()) ? ts : `${String(d.getHours()).padStart(2, '0')}:00`
}
