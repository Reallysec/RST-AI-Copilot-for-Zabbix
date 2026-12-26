// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * 智能查询 —— 产品唯一的问答面（route `/`）。
 *
 * 照参考实现 pages/ChatPage.tsx 的形状：一个输入框、只增不改的回答流、每个动作
 * 挂在它所属的那条回答上。后端是 Zabbix 网关：/api/generate/stream 生成一个只读的
 * Zabbix API 调用（JSON-RPC），/api/execute 执行它。合并了旧的 QueryPage 和
 * ConversationsPage：
 *
 *   • 生成完自动执行。调用本身收在「查看生成的 API 调用」里，可改、可重跑。
 *   • 提问是**接着**当前会话问（服务端多轮会话），新话题是显式的 + 按钮。
 *   • 会话切换器读 /api/conversations；打开旧会话只回放调用，不重跑。
 *   • Zabbix 动作留在回答卡上：确认问题、转成触发器、在 Zabbix 中打开、送去分诊、
 *     调查（含事件报告）、解读结果、反馈、导出 CSV、时序结果画趋势图。
 *
 * 时间范围选择器默认「自动」：不碰它就不发窗口，模型自己写的 time_from/time_till
 * 生效；选了才覆盖（backend/time_window.py），覆盖了什么写在结果上方的 chip 里。
 */

import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import { useNavigate } from '@tanstack/react-router'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  AlertCircleIcon, Bookmark01Icon, CalendarClockIcon, ChevronDownIcon, ChevronRightIcon, Download01Icon,
  ExternalLinkIcon, ListChecksIcon, Loading03Icon, PencilIcon, PlayIcon, RefreshCwIcon, SendIcon,
  MoreHorizontalIcon, SparklesIcon, ThumbsDownIcon, ThumbsUpIcon, Tick02Icon, ZapIcon,
} from '@hugeicons/core-free-icons'
import { toast } from 'sonner'

import { ChatPanel } from '@/components/chat/panel/chat-panel'
import type { StarterGroup, ThreadSummary } from '@/components/chat/panel/types'
import { ExplainResultDialog, type ExplainResultPayload } from '@/components/chat/explain-result-dialog'
import { GenerationProgress } from '@/components/chat/generation-progress'
import { OperatingOverview } from '@/components/chat/operating-overview'
import { SetupChecklist } from '@/components/home/SetupChecklist'
import { TrendChart } from '@/components/chat/trend-chart'
import { DslPreview } from '@/components/DslPreview'
import { ExplainLogDialog } from '@/components/ExplainLogDialog'
import { IndexCombobox } from '@/components/IndexCombobox'
import { InvestigationDialog } from '@/components/InvestigationDialog'
import { ResultTable } from '@/components/ResultTable'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { TimeRangePicker } from '@/components/shared/time-range-picker'
import { ThinkingToggle } from '@/components/ThinkingToggle'
import { HintTip } from '@/components/hint-tip'
import { Button } from '@/components/ui/button'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { Pill } from '@/components/ui/Pill'
import { Textarea } from '@/components/ui/textarea'
import { useGate } from '@/hooks/useGate'
import { useThinking } from '@/hooks/useThinking'
import { api, type ExecuteResponse } from '@/lib/api'
import { chatApi, streamSuggestAngles } from '@/lib/api/chat'
import { useCan } from '@/lib/auth'
import { confirmDialog } from '@/lib/confirm'
import { GatedButton } from '@/components/gated-button'
import {
  countHits, csvFilename, generateWindow, newTurn, cachedGen, relTime, replayTurns, threadsFrom, toTrendData,
  windowNote, windowSpan, type Phase, type Turn,
} from '@/lib/chatTurns'
import { downloadCsv, hitsToCsv } from '@/lib/csv'
import { classifyError } from '@/lib/errorHelp'
import { setHandoff } from '@/lib/handoff'
import { NEW_QUERY_EVENT, pushHistory, setPending, takePending } from '@/lib/history'
import { getLang, translate, useT, type Translate, uiLocale } from '@/lib/i18n'
import { getPrefs, savePref } from '@/lib/prefs'
import { addSaved, listSavedLocal, SAVED_QUERIES_EVENT, type SavedQuery } from '@/lib/savedQueries'
import type { StreamDoneEvent } from '@/lib/streamingClient'
import { streamGenerate } from '@/lib/streamingClient'
import { ALL_TIME, resolveRange, type TimeRange } from '@/lib/timeRangePicker'
import { cn } from '@/lib/utils'
import { chatCopy, type ChatKey } from '@/locales/chat'
import { commonCopy } from '@/locales/common'

/** 一张示例卡：小白会问的那句 + 四条具体问法。每条都必须是一个 Zabbix API 调用能答的。 */
const OPENERS: Array<{ q: ChatKey; options: ChatKey[] }> = [1, 2, 3, 4, 5, 6].map((n) => ({
  q: `opener${n}` as ChatKey,
  options: [1, 2, 3, 4].map((o) => `opener${n}Opt${o}` as ChatKey),
}))

/** 切页（送去分诊 / 转成触发器）再回来时把会话接上。只存 id：回放不重跑查询。 */
const CONV_KEY = 'rst.chat.conversation'
function readConv(): string | null {
  try {
    return sessionStorage.getItem(CONV_KEY)
  } catch {
    return null
  }
}
function writeConv(id: string | null): void {
  try {
    if (id) sessionStorage.setItem(CONV_KEY, id)
    else sessionStorage.removeItem(CONV_KEY)
  } catch {
    /* private mode */
  }
}

const TRIAGE_MAX = 100
const newId = () => `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`

export function ChatPage() {
  const t = useT(chatCopy)
  const navigate = useNavigate()
  const thinking = useThinking()
  const canAck = useCan('problem.ack')
  const canTrigger = useCan('trigger.create')
  const canDeleteOwn = useCan('conversation.own')
  // 提问 / 解读 / 调查都走 ai.use 的路由；没有就别让人点了再吃 403。
  const canAi = useCan('ai.use')

  /* 主机组。Zabbix 网关没有自动路由，必须有一个：偏好里的默认值，否则取主机组
     列表里的第一个（见下面的 effect）。 */
  const [index, setIndex] = useState(() => getPrefs().defaultIndex ?? '')
  const [timeRange, setTimeRange] = useState<TimeRange>(ALL_TIME)
  const rangeRef = useRef(timeRange)
  useEffect(() => {
    rangeRef.current = timeRange
  }, [timeRange])

  const [turns, setTurns] = useState<Turn[]>([])
  const [conversationId, setConversationIdRaw] = useState<string | null>(null)
  const setConversationId = useCallback((id: string | null) => {
    setConversationIdRaw(id)
    writeConv(id)
  }, [])
  const [threadsKey, setThreadsKey] = useState(0)
  // 解读哪条、用哪条回答自己的主机组（不是页面当前选的组）。
  const [explainDoc, setExplainDoc] = useState<{ doc: Record<string, unknown>; index: string } | null>(null)
  const [investigateDoc, setInvestigateDoc] = useState<{ doc: Record<string, unknown>; index: string } | null>(null)
  const [explainResult, setExplainResult] = useState<ExplainResultPayload | null>(null)

  const ctrlRef = useRef<AbortController | null>(null)
  const requestedThreadRef = useRef<string | null>(null)
  /* 每条回答一个执行令牌：同一张卡上的两次执行重叠时，只认最后一次。 */
  const execTokens = useRef(new Map<string, number>())
  const busy = turns.some((x) => x.phase === 'generating' || x.phase === 'executing')

  /* 主机组还在路上时提交的问题：输入框已经清空了，不能丢 —— 先存着，组一到就发。
     null = 列表已有结论（有组或确实没有），没组时才报「请选主机组」。 */
  const groupsLoading = useRef(!index)
  const queuedAsk = useRef<string | null>(null)
  useEffect(() => {
    if (index) return
    let live = true
    groupsLoading.current = true
    const settle = (first?: string) => {
      if (!live) return
      groupsLoading.current = false
      if (first) setIndex((cur) => cur || first)
      else if (queuedAsk.current) {
        queuedAsk.current = null
        toast.error(translate(chatCopy, 'errNoGroup'))
      }
    }
    api
      .indices()
      .then((r) => settle(r.indices[0]?.name))
      .catch(() => settle())
    return () => {
      live = false
    }
  }, [index])

  useEffect(() => () => ctrlRef.current?.abort(), [])

  const patch = useCallback((id: string, p: Partial<Turn>) => {
    setTurns((ts) => ts.map((x) => (x.id === id ? { ...x, ...p } : x)))
  }, [])

  const runExecute = useCallback(
    async (id: string, idx: string, dsl: Record<string, unknown>, question?: string) => {
      const token = (execTokens.current.get(id) ?? 0) + 1
      execTokens.current.set(id, token)
      patch(id, { phase: 'executing', runningAt: Date.now(), error: null, errorSource: null })
      try {
        const r = await chatApi.execute({ index: idx, dsl, question, ...resolveRange(rangeRef.current) })
        if (execTokens.current.get(id) !== token) return
        setTurns((ts) =>
          ts.map((x) => {
            if (x.id !== id) return x
            // 网关自动修正过被 Zabbix 拒绝的调用 —— 预览里显示真正跑的那个。
            const gen = r._repaired && r._repaired_dsl && x.gen ? { ...x.gen, dsl: r._repaired_dsl } : x.gen
            return { ...x, result: r, gen, phase: 'done' }
          }),
        )
      } catch (e) {
        if (execTokens.current.get(id) !== token) return
        patch(id, { phase: 'error', error: (e as Error).message, errorSource: 'execute' })
      }
    },
    [patch],
  )

  /* abort() 只掐连接；被打断的那一轮收不到 onError，不主动收尾就永远停在生成中。 */
  const failRunning = useCallback((phases: Phase[], message: string) => {
    setTurns((ts) =>
      ts.map((x) =>
        phases.includes(x.phase) ? { ...x, phase: 'error' as const, errorSource: null, streamText: null, error: message } : x,
      ),
    )
  }, [])

  const send = useCallback(
    (raw: string, opts: { overrideIndex?: string; fixContext?: string } = {}) => {
      const question = raw.trim()
      const idx = (opts.overrideIndex ?? index).trim()
      if (!question) return
      if (!canAi) {
        toast.error(t('noAiHint'))
        return
      }
      if (!idx) {
        if (groupsLoading.current) queuedAsk.current = question
        else toast.error(t('errNoGroup'))
        return
      }
      // 新问题赢过还没回来的「恢复上次会话」，否则回放会把这一轮盖掉。
      requestedThreadRef.current = null
      failRunning(['generating'], t('interrupted'))
      const id = newId()
      setTurns((ts) => [...ts, newTurn(id, question, idx, 'generating')])
      ctrlRef.current?.abort()
      ctrlRef.current = streamGenerate(
        {
          index: idx,
          question: opts.fixContext
            ? t('fixContextPrompt', { question, err: opts.fixContext })
            : question,
          conversation_id: conversationId,
          reasoning: thinking,
          ...generateWindow(rangeRef.current),
        },
        {
          onMeta: (e) => {
            if (e.conversation_id) {
              setConversationId(e.conversation_id)
              setThreadsKey((k) => k + 1)
            }
            patch(id, { promptVersion: e.prompt_version ?? null })
          },
          onChunk: (e) =>
            setTurns((ts) =>
              ts.map((x) =>
                x.id === id ? { ...x, streamText: (x.streamText ?? '') + e.text, writingAt: x.writingAt ?? Date.now() } : x,
              ),
            ),
          onThinking: (e) =>
            setTurns((ts) => ts.map((x) => (x.id === id ? { ...x, thinking: x.thinking + e.text } : x))),
          onDone: (e) => {
            patch(id, { gen: e, streamText: null })
            if (e.validation_error || !e.dsl) {
              patch(id, {
                phase: 'error',
                errorSource: 'generate',
                error: e.validation_error
                  ? t('errValidation', { err: e.validation_error })
                  : e.confidence_reason || e.explanation || t('errNoDsl'),
              })
              return
            }
            pushHistory({ question, index: idx, dsl: e.dsl, confidence: e.confidence })
            setThreadsKey((k) => k + 1)
            savePref({ defaultIndex: idx })
            void runExecute(id, idx, e.dsl, question)
          },
          onError: (m) =>
            patch(id, { phase: 'error', streamText: null, errorSource: 'generate', error: m || t('errGenerate') }),
        },
      )
    },
    [canAi, conversationId, failRunning, index, patch, runExecute, setConversationId, t, thinking],
  )

  const sendRef = useRef(send)
  useEffect(() => {
    sendRef.current = send
  }, [send])

  useEffect(() => {
    const q = queuedAsk.current
    if (!index || !q) return
    queuedAsk.current = null
    send(q)
  }, [index, send])

  /* 切页回来要接上的会话只在挂载时恢复一次；有待重放的内容时让给它。 */
  const restored = useRef(false)

  /* 历史 / 我的常用 / 字段字典的重放。带调用的直接执行，不再花一次生成。 */
  useEffect(() => {
    function hydrate() {
      const p = takePending()
      if (!p?.question) return
      restored.current = true
      const idx = (p.index ?? getPrefs().defaultIndex ?? '').trim()
      if (p.index) setIndex(p.index)
      if (!p.dsl) {
        sendRef.current(p.question, { overrideIndex: idx || undefined })
        return
      }
      if (!idx) return
      const id = newId()
      const base = newTurn(id, p.question, idx, 'executing')
      setTurns((ts) => [
        ...ts,
        { ...base, cached: true, promptVersion: p.prompt_version ?? null, gen: cachedGen(p.dsl!, '', p.confidence ?? 'medium') },
      ])
      void runExecute(id, idx, p.dsl)
    }
    hydrate()
    window.addEventListener('rst-pending-changed', hydrate)
    return () => window.removeEventListener('rst-pending-changed', hydrate)
  }, [runExecute])

  const stopRun = useCallback(() => {
    ctrlRef.current?.abort()
    execTokens.current.clear()
    failRunning(['generating', 'executing'], t('stopped'))
  }, [failRunning, t])

  const onNewTopic = useCallback(() => {
    ctrlRef.current?.abort()
    execTokens.current.clear()
    requestedThreadRef.current = null
    setConversationId(null)
    setTurns([])
  }, [setConversationId])

  useEffect(() => {
    window.addEventListener(NEW_QUERY_EVENT, onNewTopic)
    return () => window.removeEventListener(NEW_QUERY_EVENT, onNewTopic)
  }, [onNewTopic])

  /* 打开旧会话：按服务端存下的调用回放，不重跑 —— 十轮的会话不该为了重画一页
     打十次 Zabbix。每条回答带「运行」，点了才跑。 */
  const openThread = useCallback(
    async (id: string, opts: { quiet?: boolean } = {}) => {
      if (id === conversationId) return
      stopRun()
      requestedThreadRef.current = id
      try {
        const c = await chatApi.conversation(id)
        if (requestedThreadRef.current !== id) return
        setConversationId(id)
        setTurns(replayTurns(id, c.turns, index, t('errNoReplayableQuery')))
      } catch (e) {
        if (requestedThreadRef.current !== id) return
        if (opts.quiet) writeConv(null)
        else toast.error(`${t('errOpenThread')}: ${(e as Error).message}`)
      }
    },
    [conversationId, index, setConversationId, stopRun, t],
  )

  useEffect(() => {
    if (restored.current) return
    restored.current = true
    const id = readConv()
    if (id) void openThread(id, { quiet: true })
  }, [openThread])

  const saveQuery = useCallback(
    async (x: Turn) => {
      const dsl = x.gen?.dsl
      if (!dsl) return
      const name = window.prompt(t('promptSaveName'), x.question.slice(0, 24))
      if (name === null) return
      const finalName = name.trim() || x.question.slice(0, 24)
      await addSaved({ name: finalName, question: x.question, index: x.index, dsl })
      toast.success(t('okSavedQuery', { name: finalName }))
    },
    [t],
  )

  const zabbixLink = useCallback(
    async (x: Turn) => {
      const dsl = x.gen?.dsl
      if (!dsl) return
      patch(x.id, { linkLoading: true, linkError: null })
      try {
        const r = await api.zabbixLink({ index: x.index, dsl })
        window.open(r.url, '_blank', 'noopener,noreferrer')
      } catch (e) {
        patch(x.id, { linkError: (e as Error).message })
      } finally {
        patch(x.id, { linkLoading: false })
      }
    },
    [patch],
  )

  const sendFeedback = useCallback(
    async (x: Turn, correct: boolean, comment?: string, suggested?: Record<string, unknown>) => {
      try {
        await api.feedback({
          question: x.question,
          index: x.index,
          dsl: x.gen?.dsl ?? null,
          correct,
          comment: comment ?? null,
          suggested_dsl: suggested ?? null,
          prompt_version: x.promptVersion,
          dsl_was_edited: x.dslEdited,
        })
        patch(x.id, { feedbackSent: correct ? 'up' : 'down', showNegFeedback: false, feedbackError: null })
      } catch (e) {
        // 自己的一格，不占回答的 error：一个悄悄失败的 👎 比没有按钮更糟。
        patch(x.id, { feedbackError: `${t('errFeedback')}: ${(e as Error).message}` })
      }
    },
    [patch, t],
  )

  const sendToTriage = useCallback(
    (x: Turn) => {
      const all = x.result?.hits?.hits ?? []
      if (all.length === 0) return
      const truncated = all.length > TRIAGE_MAX ? t('triageTruncated', { max: TRIAGE_MAX, total: all.length }) : ''
      setHandoff('triage', {
        alerts: all.slice(0, TRIAGE_MAX).map((h) => ({ _id: h._id, _source: h._source ?? {} })),
        sourceNote: t('triageSourceNote', { question: x.question, index: x.index, truncated }),
        // 带上这条回答的主机组：收敛页调查时要用（后端拒绝空主机组）。
        index: x.index,
      })
      void navigate({ to: '/triage' })
    },
    [navigate, t],
  )

  const toTrigger = useCallback(
    (x: Turn) => {
      setHandoff('detection-rule', { question: x.question, index: x.index })
      void navigate({ to: '/detection-rules' })
    },
    [navigate],
  )

  const investigate = useCallback(
    (doc: Record<string, unknown>, idx: string) => {
      setInvestigateDoc({ doc, index: idx })
    },
    [],
  )

  const ack = useCallback(async (eventids: string[], close: boolean) => {
    try {
      await api.problemAck({ eventids, close })
      return true
    } catch (e) {
      toast.error(`${translate(chatCopy, 'errAck')}: ${(e as Error).message}`)
      return false
    }
  }, [])

  const threads = useThreads(threadsKey)
  const { starters, saved } = useStarters(canAi)
  const title =
    turns[0]?.question.slice(0, 60) ??
    (conversationId ? (threads.find((x) => x.id === conversationId)?.title ?? t('currentThread')) : t('newThread'))

  /* 存下来的常用带着调用，按问句挑中时直接回放，不再花一次生成。 */
  const onComposerSend = useCallback(
    (text: string) => {
      const hit = saved.find((s) => s.question === text)
      if (hit?.dsl) {
        setPending({ question: hit.question, index: hit.index, dsl: hit.dsl })
        return
      }
      send(text)
    },
    [saved, send],
  )

  const live = turns[turns.length - 1]
  const activityLabel =
    live?.phase === 'generating'
      ? t('activityGenerating')
      : live?.phase === 'executing'
        ? t('activityExecuting', { scope: live.index })
        : t('activityIdle')

  const answers = turns.map((x) => (
    <TurnView
      key={x.id}
      turn={x}
      canAck={canAck}
      canTrigger={canTrigger}
      onRetry={() => send(x.question, { overrideIndex: x.index })}
      onRepair={() => send(x.question, { overrideIndex: x.index, fixContext: x.error ?? undefined })}
      onRun={() => x.gen?.dsl && void runExecute(x.id, x.index, x.gen.dsl)}
      onDslChange={(next) => {
        patch(x.id, { gen: x.gen ? { ...x.gen, dsl: next } : x.gen, dslEdited: true, cached: false })
        void runExecute(x.id, x.index, next)
      }}
      onExplainResult={() =>
        x.result &&
        x.gen?.dsl &&
        setExplainResult({
          index: x.index,
          question: x.question,
          dsl: x.gen.dsl,
          rows: (x.result.hits?.hits ?? []).slice(0, 50).map((h) => h._source ?? {}),
          total: countHits(x.result),
        })
      }
      canAi={canAi}
      onExplainDoc={(d) => setExplainDoc({ doc: d, index: x.index })}
      onInvestigateDoc={(d) => investigate(d, x.index)}
      onAck={ack}
      onSendToTriage={() => sendToTriage(x)}
      onToTrigger={() => toTrigger(x)}
      onExportCsv={() => downloadCsv(csvFilename(x.index, new Date()), hitsToCsv(x.result?.hits?.hits ?? []))}
      onSaveQuery={() => void saveQuery(x)}
      onZabbixLink={() => void zabbixLink(x)}
      onFeedbackUp={() => void sendFeedback(x, true)}
      onFeedbackDownToggle={() => patch(x.id, { showNegFeedback: !x.showNegFeedback })}
      onFeedbackDown={(c, d) => void sendFeedback(x, false, c, d)}
      onDismissFeedbackError={() => patch(x.id, { feedbackError: null })}
    />
  ))

  return (
    <div className="flex min-h-[calc(100svh-var(--header-height)-2rem)] flex-col">
      <h1 className="sr-only">{t('srTitle')}</h1>
      <ChatPanel
        turns={turns}
        answers={answers}
        busy={busy}
        activity={activityLabel}
        title={title}
        threads={threads}
        activeThreadId={conversationId}
        starters={starters}
        heading={t('heading')}
        overview={<div className="flex flex-col gap-3"><SetupChecklist /><OperatingOverview group={index} onAsk={send} /></div>}
        placeholder={canAi ? t('composerPlaceholder') : t('noAiComposer')}
        locked={!canAi}
        note={canAi ? undefined : t('noAiHint')}
        scope={
          <>
            <IndexCombobox
              value={index}
              onChange={(v) => {
                setIndex(v)
                if (v) savePref({ defaultIndex: v })
              }}
              placeholder={t('groupPlaceholder')}
              compact
              className="w-auto min-w-32 max-w-72"
            />
            <TimeRangePicker
              value={timeRange}
              onChange={setTimeRange}
              allLabel={t('timeAuto')}
              className="h-8 border-0 bg-transparent shadow-none"
            />
            <ThinkingToggle />
          </>
        }
        onOpenThread={(id) => void openThread(id)}
        // 删除自己的对话要 conversation.own（审计员没有）。
        onDeleteThread={
          canDeleteOwn
            ? async (id) => {
                if (!(await confirmDialog({ message: t('confirmDeleteThread'), danger: true }))) return
                void chatApi
                  .conversationDelete(id)
                  .then(() => {
                    if (id === conversationId) onNewTopic()
                    setThreadsKey((k) => k + 1)
                  })
                  .catch((e: Error) => toast.error(e.message))
              }
            : undefined
        }
        onNew={onNewTopic}
        onAsk={onComposerSend}
        onStop={stopRun}
      />

      <ExplainLogDialog
        open={!!explainDoc}
        onOpenChange={(v) => !v && setExplainDoc(null)}
        doc={explainDoc?.doc ?? null}
        index={explainDoc?.index ?? index}
        onUpgradeToInvestigate={() => {
          if (explainDoc) investigate(explainDoc.doc, explainDoc.index)
          setExplainDoc(null)
        }}
      />
      <InvestigationDialog
        open={!!investigateDoc}
        onOpenChange={(v) => !v && setInvestigateDoc(null)}
        alert={investigateDoc?.doc ?? null}
        index={investigateDoc?.index ?? index}
        windowMinutes={30}
      />
      <ExplainResultDialog
        payload={explainResult}
        onClose={() => setExplainResult(null)}
        onAsk={(q) => {
          setExplainResult(null)
          send(q)
        }}
      />
    </div>
  )
}

/** 空态的两组入口：我存的常用（带调用，挑中直接回放），和教人这个框能问什么的示例卡。 */
function useStarters(canAi: boolean): { starters: StarterGroup[]; saved: SavedQuery[] } {
  const t = useT(chatCopy)
  const [saved, setSaved] = useState<SavedQuery[]>(listSavedLocal)
  const [groups, setGroups] = useState<string[]>([])
  useEffect(() => {
    let live = true
    void api
      .indices()
      .then((r) => live && setGroups(r.indices.map((i) => i.name)))
      .catch(() => {})
    const refresh = () => setSaved(listSavedLocal())
    window.addEventListener(SAVED_QUERIES_EVENT, refresh)
    return () => {
      live = false
      window.removeEventListener(SAVED_QUERIES_EVENT, refresh)
    }
  }, [])

  const starters = useMemo<StarterGroup[]>(() => {
    const out: StarterGroup[] = []
    if (saved.length > 0)
      out.push({
        id: 'saved',
        label: t('starterSaved'),
        icon: <HugeiconsIcon icon={Bookmark01Icon} strokeWidth={2} aria-hidden="true" />,
        questions: saved.map((s) => ({ label: s.name || s.question, hint: s.index, text: s.question })),
      })
    out.push({
      id: 'samples',
      label: t('starterSamples'),
      icon: <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} aria-hidden="true" />,
      questions: OPENERS.map(({ q, options }) => ({
        label: t(q),
        hint: t(options[0]),
        text: t(q),
        angles: options.map((k) => t(k)),
        // 烧一次额度，换几条这台 Zabbix 上真能查的新角度（/api/suggest-angles 要 ai.use）。
        suggest: canAi
          ? (existing, onAngle) =>
              streamSuggestAngles({ question: t(q), indices: groups, existing, lang: getLang() }, onAngle)
          : undefined,
      })),
    })
    return out
  }, [canAi, groups, saved, t])

  return { starters, saved }
}

/** 服务端会话，整理成切换器要的形状。列表取不到不值得一个错误面：输入框照样能用。 */
function useThreads(reloadKey: number): ThreadSummary[] {
  const t = useT(chatCopy)
  const [threads, setThreads] = useState<ThreadSummary[]>([])
  useEffect(() => {
    let live = true
    chatApi
      .conversations(30)
      .then(({ conversations }) => {
        if (!live) return
        const now = Date.now()
        setThreads(
          threadsFrom(conversations, now, (ms) => relTime(ms, now, t), t('emptyThreadTitle'), (n) => t('turnCount', { n })),
        )
      })
      .catch(() => {})
    return () => {
      live = false
    }
  }, [reloadKey, t])
  return threads
}

interface TurnViewProps {
  turn: Turn
  canAck: boolean
  canTrigger: boolean
  canAi: boolean
  onRetry: () => void
  onRepair: () => void
  onRun: () => void
  onDslChange: (next: Record<string, unknown>) => void
  onExplainResult: () => void
  onExplainDoc: (d: Record<string, unknown>) => void
  onInvestigateDoc: (d: Record<string, unknown>) => void
  onAck: (eventids: string[], close: boolean) => Promise<boolean>
  onSendToTriage: () => void
  onToTrigger: () => void
  onExportCsv: () => void
  onSaveQuery: () => void
  onZabbixLink: () => void
  onFeedbackUp: () => void
  onFeedbackDownToggle: () => void
  onFeedbackDown: (comment: string, dsl?: Record<string, unknown>) => void
  onDismissFeedbackError: () => void
}

function TurnView(p: TurnViewProps) {
  const { turn } = p
  const t = useT(chatCopy)
  const [dslOpen, setDslOpen] = useState(false)
  const result = turn.result
  const hits = result?.hits?.hits ?? []
  const total = result ? countHits(result) : 0
  const dsl = turn.gen?.dsl ?? null
  const trend = useMemo(() => (result ? toTrendData(result) : null), [result])
  const running = turn.phase === 'generating' || turn.phase === 'executing'

  return (
    <Frame
      dense
      spacing="sm"
      stacked
      className="flex w-full min-w-0 flex-col dark:border-white/15 [&_[data-slot=frame-panel-header]+[data-slot=frame-panel]]:rounded-t-none"
      aria-busy={running || undefined}
    >
      <FrameHeader className="flex-row flex-wrap items-center gap-2 py-2">
        <FrameTitle className="shrink-0 text-sm">{turn.cached ? t('replay') : phaseLabel(t, turn.phase)}</FrameTitle>
        {turn.index && (
          <>
            <ChromeDot />
            <span className="min-w-0 truncate font-mono text-xs text-muted-foreground" title={t('groupTitle')}>
              {turn.index}
            </span>
          </>
        )}
        {result?._zabbix?.method && (
          <>
            <ChromeDot />
            <span className="font-mono text-xs text-muted-foreground">{result._zabbix.method}</span>
          </>
        )}
        <div className="ms-auto flex items-center gap-2">
          {result && (
            <span className="hidden items-center gap-1.5 text-xs text-muted-foreground tabular-nums sm:flex">
              <span>{t(result.truncated ? 'hitCountMore' : 'hitCount', { n: total.toLocaleString(uiLocale()) })}</span>
              {typeof result.took === 'number' && (
                <>
                  <ChromeDot />
                  <span>{result.took} ms</span>
                </>
              )}
            </span>
          )}
          {turn.gen && !turn.cached && (
            <span className="inline-flex items-center gap-1">
              <Pill tone={confidenceTone(turn.gen.confidence)}>
                {t('confidence', { level: confidenceLabel(t, turn.gen.confidence) })}
              </Pill>
              <HintTip text={t('confidenceTitle')} />
            </span>
          )}
          {dsl && <FeedbackButtons sent={turn.feedbackSent} onUp={p.onFeedbackUp} onDownClick={p.onFeedbackDownToggle} />}
        </div>
      </FrameHeader>

      <FramePanel className="space-y-4 bg-card py-4 shadow-none!">
        {running && (
          <GenerationProgress
            startedAt={turn.startedAt}
            writingAt={turn.writingAt}
            runningAt={turn.runningAt}
            thinking={turn.thinking}
            scope={turn.index}
          />
        )}

        {turn.gen?.explanation && <p className="text-15 leading-relaxed text-foreground">{turn.gen.explanation}</p>}

        {turn.cached && !result && dsl && !turn.error && !running && (
          <Button variant="outline" size="sm" onClick={p.onRun}>
            <HugeiconsIcon icon={PlayIcon} strokeWidth={2} className="size-3.5" />
            {t('runQuery')}
          </Button>
        )}

        {turn.error && (
          <TurnError message={turn.error} onRetry={p.onRetry} onRepair={turn.errorSource === 'execute' ? p.onRepair : undefined} />
        )}

        {turn.feedbackError && (
          <p className="inline-flex items-center gap-1.5 text-12 text-destructive">
            <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-3.5 shrink-0" />
            {turn.feedbackError}
            <button type="button" onClick={p.onDismissFeedbackError} className="ml-1 underline underline-offset-2 hover:opacity-80">
              {t('gotIt')}
            </button>
          </p>
        )}

        {turn.showNegFeedback && <NegFeedbackForm onCancel={p.onFeedbackDownToggle} onSubmit={p.onFeedbackDown} />}

        {result && (
          <>
            <ResultNotes result={result} />
            {trend && <TrendChart data={trend} label={t('trendLabel')} />}
            {hits.length > 0 ? (
              <ResultTable
                response={result}
                onExplain={p.canAi ? p.onExplainDoc : undefined}
                onInvestigate={p.canAi ? p.onInvestigateDoc : undefined}
                onAck={p.canAck ? (id, close) => p.onAck([id], close) : undefined}
                onAckBatch={p.canAck ? p.onAck : undefined}
              />
            ) : (
              <p className="text-13 text-muted-foreground">{t('emptyResult')}</p>
            )}
            {/* 每条回答自己的动作条：只在用得上时出现。 */}
            <div className="flex flex-wrap items-center gap-2 pt-1">
              {hits.length > 0 && (
                <GatedButton gate="ai.use" variant="outline" className="rounded-full" size="sm" onClick={p.onExplainResult}>
                  <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} className="size-3.5" />
                  {t('explainResults')}
                </GatedButton>
              )}
              {hits.length > 0 && (
                <Button variant="outline" className="rounded-full" size="sm" onClick={p.onSendToTriage}>
                  <HugeiconsIcon icon={ListChecksIcon} strokeWidth={2} className="size-3.5" />
                  {t('sendToTriage')}
                </Button>
              )}
              {/* 低频的两个（转触发器、导出 CSV）收进「更多」，动作条只留解读和送收敛。 */}
              {((dsl && p.canTrigger) || hits.length > 0) && (
                <DropdownMenu>
                  <DropdownMenuTrigger
                    render={
                      <Button variant="ghost" className="rounded-full" size="sm" data-testid="answer-more" />
                    }
                  >
                    <HugeiconsIcon icon={MoreHorizontalIcon} strokeWidth={2} className="size-3.5" aria-hidden="true" />
                    {t('moreActions')}
                  </DropdownMenuTrigger>
                  <DropdownMenuContent side="bottom" align="start" className="w-44">
                    {dsl && p.canTrigger && (
                      <DropdownMenuItem onClick={p.onToTrigger}>
                        <HugeiconsIcon icon={ZapIcon} strokeWidth={2} className="size-4" aria-hidden="true" />
                        {t('toTrigger')}
                      </DropdownMenuItem>
                    )}
                    {hits.length > 0 && (
                      <DropdownMenuItem onClick={p.onExportCsv}>
                        <HugeiconsIcon icon={Download01Icon} strokeWidth={2} className="size-4" aria-hidden="true" />
                        {t('exportCsv')}
                      </DropdownMenuItem>
                    )}
                  </DropdownMenuContent>
                </DropdownMenu>
              )}
            </div>
          </>
        )}
      </FramePanel>

      {(dsl || turn.streamText) && (
        <FramePanel className="bg-muted/40 py-3 shadow-none!">
          <div className="space-y-3">
            <button
              type="button"
              aria-expanded={dslOpen}
              onClick={() => setDslOpen((v) => !v)}
              className="inline-flex items-center gap-1 rounded-sm text-12 text-muted-foreground transition-colors hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:outline-none"
            >
              <HugeiconsIcon icon={dslOpen ? ChevronDownIcon : ChevronRightIcon} strokeWidth={2} className="size-3.5" />
              {t('showGeneratedQuery')}
              {turn.dslEdited && (
                <span className="ml-1 inline-flex items-center gap-1 text-info">
                  <HugeiconsIcon icon={PencilIcon} strokeWidth={2} className="size-3" /> {t('handEdited')}
                </span>
              )}
            </button>
            {dslOpen && (
              <div className="space-y-3">
                <DslPreview value={dsl} streamingText={turn.streamText} onChange={dsl ? p.onDslChange : undefined} />
                {dsl && (
                  <div className="flex flex-wrap items-center gap-2">
                    <Button variant="outline" className="rounded-full" size="sm" onClick={p.onZabbixLink} disabled={turn.linkLoading}>
                      <HugeiconsIcon
                        icon={turn.linkLoading ? Loading03Icon : ExternalLinkIcon}
                        strokeWidth={2}
                        className={cn('size-3.5', turn.linkLoading && 'animate-spin')}
                      />
                      {t('openInZabbix')}
                    </Button>
                    <Button variant="outline" className="rounded-full" size="sm" onClick={p.onSaveQuery}>
                      <HugeiconsIcon icon={Bookmark01Icon} strokeWidth={2} className="size-3.5" />
                      {t('saveAsQuery')}
                    </Button>
                  </div>
                )}
                {turn.linkError && <p className="text-12 text-destructive">{t('errZabbixLink', { err: turn.linkError })}</p>}
              </div>
            )}
          </div>
        </FramePanel>
      )}
    </Frame>
  )
}

function ChromeDot() {
  return <span aria-hidden="true" className="size-1 shrink-0 rounded-full bg-muted-foreground/40" />
}

/* 结果上方的几句说明：时间窗做了什么、网关自动修过调用、结果被截断、丢了哪些监控项。
   悄悄改写用户的查询比不改更糟，所以改了什么都要写出来。 */
function fmtTs(sec: number): string {
  const d = new Date(sec * 1000)
  const p = (x: number) => String(x).padStart(2, '0')
  return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}

function ResultNotes({ result }: { result: ExecuteResponse }) {
  const t = useT(chatCopy)
  // 结果渲染时的「现在」：同一条结果不会因为重渲染变成「最近 8 天」。
  const [nowSec] = useState(() => Date.now() / 1000)
  const spanText = (from: number | null, till: number | null): string => {
    const s = windowSpan(from, till, nowSec)
    if (s.kind === 'recent') return t(s.unit === 'days' ? 'spanDays' : s.unit === 'hours' ? 'spanHours' : 'spanMinutes', { n: s.n })
    return t('spanRange', { from: s.from != null ? fmtTs(s.from) : '…', till: s.till != null ? fmtTs(s.till) : t('spanOpen') })
  }
  const note = windowNote(result)
  const dropped = result._dropped_item_keys ?? []
  if (!note && !result._repaired && !result.truncated && dropped.length === 0) return null
  return (
    <div className="flex flex-wrap items-center gap-2">
      {note && (
        <Pill tone={note.kind === 'ignored' ? 'sev-medium' : 'gray'}>
          <HugeiconsIcon icon={CalendarClockIcon} strokeWidth={2} className="size-3" />
          {note.kind === 'ignored' ? t('windowIgnored') : (
            <span
              data-testid="time-window-note"
              title={note.kind === 'selector' ? t(note.mode === 'replaced' ? 'windowReplaced' : 'windowAdded') : undefined}
            >
              {t(note.kind === 'question' ? 'windowByQuestion' : 'windowBySelector', { span: spanText(note.from, note.till) })}
            </span>
          )}
        </Pill>
      )}
      {result._repaired && (
        <Pill tone="blue">
          <HugeiconsIcon icon={Tick02Icon} strokeWidth={2} className="size-3" />
          <span title={t('repairedTitle')}>{t('repaired')}</span>
        </Pill>
      )}
      {result.truncated && <Pill tone="sev-medium">{t('truncated', { n: result._max_rows ?? '' })}</Pill>}
      {dropped.length > 0 && (
        <Pill tone="sev-medium">
          <span title={dropped.join(', ')}>{t('droppedKeys', { n: dropped.length })}</span>
        </Pill>
      )}
    </div>
  )
}

function TurnError({ message, onRetry, onRepair }: { message: string; onRetry: () => void; onRepair?: () => void }) {
  const t = useT(chatCopy)
  const { hint } = classifyError(message)
  return (
    <Alert variant="destructive">
      <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
      <AlertDescription>
        <div className="flex flex-col items-start gap-2">
          <span>{message}</span>
          {hint && <span className="text-xs leading-relaxed text-muted-foreground">{hint}</span>}
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" size="sm" onClick={onRetry}>
              <HugeiconsIcon icon={RefreshCwIcon} strokeWidth={2} className="size-3.5" />
              {t('retry')}
            </Button>
            {onRepair && (
              <Button variant="outline" size="sm" onClick={onRepair}>
                <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} className="size-3.5" />
                {t('repairWithError')}
              </Button>
            )}
          </div>
        </div>
      </AlertDescription>
    </Alert>
  )
}

function FeedbackButtons({ sent, onUp, onDownClick }: { sent: 'up' | 'down' | null; onUp: () => void; onDownClick: () => void }) {
  const t = useT(chatCopy)
  const gate = useGate('view')
  const hintId = useId()
  if (sent) {
    const up = sent === 'up'
    return (
      <span
        className={cn(
          'inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-11 font-medium',
          up ? 'bg-success/10 text-success-foreground' : 'bg-destructive/10 text-destructive-foreground',
        )}
      >
        <HugeiconsIcon icon={up ? ThumbsUpIcon : ThumbsDownIcon} strokeWidth={2} className="size-3" />
        {t(up ? 'feedbackUpDone' : 'feedbackDownDone')}
      </span>
    )
  }
  const btn = 'inline-flex size-7 items-center justify-center rounded-md text-muted-foreground transition-colors focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:outline-none'
  return (
    <div className="flex items-center gap-1">
      <button
        type="button"
        aria-label={t('feedbackUpTitle')}
        aria-disabled={!gate.allowed || undefined}
        aria-describedby={gate.allowed ? undefined : hintId}
        onClick={gate.allowed ? onUp : undefined}
        className={cn(btn, 'hover:bg-success/10 hover:text-success-foreground')}
        title={gate.allowed ? t('feedbackUpTitle') : gate.reason}
      >
        <HugeiconsIcon icon={ThumbsUpIcon} strokeWidth={2} className="size-3.5" />
      </button>
      <button
        type="button"
        aria-label={t('feedbackDownTitle')}
        aria-disabled={!gate.allowed || undefined}
        aria-describedby={gate.allowed ? undefined : hintId}
        onClick={gate.allowed ? onDownClick : undefined}
        className={cn(btn, 'hover:bg-destructive/10 hover:text-destructive-foreground')}
        title={gate.allowed ? t('feedbackDownTitle') : gate.reason}
      >
        <HugeiconsIcon icon={ThumbsDownIcon} strokeWidth={2} className="size-3.5" />
      </button>
      {!gate.allowed && (
        <span id={hintId} className="sr-only">
          {gate.reason}
        </span>
      )}
    </div>
  )
}

function NegFeedbackForm({
  onCancel,
  onSubmit,
}: {
  onCancel: () => void
  onSubmit: (comment: string, suggested?: Record<string, unknown>) => void
}) {
  const t = useT(chatCopy)
  const c = useT(commonCopy)
  const [comment, setComment] = useState('')
  const [suggested, setSuggested] = useState('')
  const [jsonError, setJsonError] = useState<string | null>(null)

  function submit() {
    let parsed: Record<string, unknown> | undefined
    if (suggested.trim()) {
      try {
        parsed = JSON.parse(suggested) as Record<string, unknown>
      } catch {
        // 静默丢掉的话界面会说「反馈已记录」，人以为改好的调用送出去了 —— 停下来说一句。
        setJsonError(t('errBadJson'))
        return
      }
    }
    setJsonError(null)
    onSubmit(comment.trim(), parsed)
  }

  return (
    <div className="space-y-3 rounded-xl bg-destructive/10 px-4 py-3 ring-1 ring-destructive/20">
      <div className="flex items-center gap-2">
        <HugeiconsIcon icon={ThumbsDownIcon} strokeWidth={2} className="size-3.5 text-destructive" />
        <span className="text-13 font-medium text-destructive-foreground">{t('negHeading')}</span>
      </div>
      <Textarea
        value={comment}
        onChange={(e) => setComment(e.target.value)}
        placeholder={t('negCommentPlaceholder')}
        aria-label={t('negHeading')}
        className="min-h-[60px] text-13"
      />
      <Textarea
        value={suggested}
        onChange={(e) => {
          setSuggested(e.target.value)
          setJsonError(null)
        }}
        placeholder={t('negDslPlaceholder')}
        aria-label={t('negDslPlaceholder')}
        className="min-h-[80px] font-mono text-12"
      />
      {jsonError && <p className="text-12 text-destructive-foreground">{jsonError}</p>}
      <div className="flex items-center gap-2">
        <Button size="sm" onClick={submit}>
          <HugeiconsIcon icon={SendIcon} strokeWidth={2} className="size-3" />
          {t('submitFeedback')}
        </Button>
        <Button variant="ghost" size="sm" onClick={onCancel}>
          {c('cancel')}
        </Button>
      </div>
    </div>
  )
}

function phaseLabel(t: Translate<ChatKey>, p: Phase): string {
  return { generating: t('phaseGenerating'), executing: t('phaseExecuting'), done: t('phaseDone'), error: t('phaseError') }[p]
}

function confidenceLabel(t: Translate<ChatKey>, c: StreamDoneEvent['confidence']): string {
  return { low: t('confLow'), medium: t('confMedium'), high: t('confHigh') }[c] ?? c
}

function confidenceTone(c: StreamDoneEvent['confidence']) {
  if (c === 'high') return 'sev-info' as const
  if (c === 'medium') return 'gray' as const
  return 'sev-medium' as const
}

export default ChatPage
