// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from '@tanstack/react-router'
import { HugeiconsIcon, type IconSvgElement } from '@hugeicons/react'
import { ArrowRight01Icon, CornerDownLeftIcon, Search01Icon } from '@hugeicons/core-free-icons'
import { Dialog, DialogContent } from '@/components/ui/dialog'
import { useT } from '@/lib/i18n'
import { shellCopy } from '@/locales/shell'
import { ALL_NAV, navAllowed } from '@/components/shell/data'
import { requestNewQuery } from '@/lib/history'
import { useMe } from '@/lib/auth'
import { cn } from '@/lib/utils'
import { componentsCopy } from '@/locales/components'
import { filterCommands } from '@/lib/commandFilter'

/*
 * Global ⌘K / Ctrl+K command palette.
 *
 * Searches across every route + a few quick actions. Pure keyboard:
 * up/down to move, Enter to run, Esc to close. Fuzzy-ish match — a
 * lowercase substring test over label + keywords (good enough for ~15
 * entries; no need for a fuzzy lib).
 *
 * Mounted once in AppShell. Listens for the keydown on window.
 */

interface Command {
  id: string
  label: string
  hint?: string
  keywords: string
  icon?: IconSvgElement
  run: (nav: ReturnType<typeof useNavigate>) => void
}

/*
 * 面板里的目的地 = 侧栏里的目的地，同一份 `ALL_NAV`，同一个顺序。
 *
 * 原来这里自己抄了一份 12 条的表，于是两边慢慢对不上：面板里写「查询」「报告」
 * 「审计日志」「AI 配置管理」，侧栏写「智能查询」「运维报告」「调用审计」
 * 「AI 配置」；平台体检和分析记录压根没进面板。名字只在 data.tsx 里写一次。
 *
 * 这里只补一样东西：搜索用的关键词（拼音/英文/同义词），按路径挂。
 */
const KEYWORDS: Record<string, string> = {
  '/': 'query chaxun nl chat duihua 自然语言 对话 zabbix api',
  '/analysis': 'analysis jilu 分析记录 归档 调查 分诊',
  '/alerts': 'alerts problems realtime shishi guzhang 故障 告警 webhook',
  '/triage': 'triage shoulian alert storm 告警 收敛 风暴 根因 分诊',
  '/detection-rules': 'trigger item chufaqi jiankong zabbix 触发器 监控项 模板 lld',
  '/field-dictionary': 'item key dictionary jiankongxiang 监控项 字典',
  '/knowledge-base': 'kb knowledge rag zhishiku runbook',
  '/baseline': 'baseline health jiankang 监控健康度 覆盖 eol 固件',
  '/reports': 'report baogao daily weekly 日报 周报 月报',
  '/platform': 'platform checkup tijian 体检 zabbix server 队列 poller proxy ha 在线更新 升级',
  '/users': 'users yonghu 用户 账号 角色 权限 admin analyst viewer',
  '/asset-identity': 'asset device inventory shebei taizhang 设备 台账 资产 csv 导入 责任人',
  '/notify': 'notify feishu email smtp slack teams 投递 通知 渠道 对外通道 webhook',
  '/ai-settings': 'ai settings provider llm 模型 配置 embedding',
  '/audit': 'audit shenji log 日志 调用',
  '/settings': 'settings shezhi config gateway zabbix 连接 系统 脱敏',
  '/license': 'license activate jihuo 授权 产品激活',
  '/inspection': 'inspection xunjian 巡检 定期 模板 飞书',
  '/maintenance': 'maintenance weihu 维护窗口 变更',
  '/topology': 'topology tuopu 拓扑 lldp cdp 影响面',
  '/posture': 'posture taishi 网络态势 看板 dashboard',
}


export function CommandPalette() {
  const t = useT(componentsCopy)
  /* 导航项的名字归外壳那份文案（侧栏、面包屑、命令面板三处同名），这一页自己
     的说法归 components。 */
  const sh = useT(shellCopy)
  const perms = useMe()?.permissions
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [cursor, setCursor] = useState(0)
  const navigate = useNavigate()
  const inputRef = useRef<HTMLInputElement>(null)
  const listRef = useRef<HTMLDivElement>(null)


  // Build the command list. Routes + a couple of quick actions.
  const commands = useMemo<Command[]>(() => {
    const routeCmds: Command[] = ALL_NAV.filter((item) => navAllowed(item, perms ?? [])).map((item) => ({
      id: `route:${item.href}`,
      label: sh(item.label),
      // 路径只用来搜（输 /triage 也能找到），不再显示在每一行上。
      keywords: `${KEYWORDS[item.href] ?? ''} ${item.href}`,
      icon: ArrowRight01Icon,
      run: (nav) => nav({ to: item.href }),
    }))
    const actions: Command[] = [
      {
        id: 'action:new-query',
        label: t('newThread'),
        hint: t('newThreadHint'),
        keywords: 'new query xinjian 新建 会话',
        icon: Search01Icon,
        run: (nav) => {
          nav({ to: '/' })
          // Navigating to `/` only resets when 查询页 (ChatPage) actually remounts. Fired
          // from the query page itself — the common case — the route is already
          // `/`, so the command did nothing at all. The event resets a page that
          // is already mounted; a fresh mount ignores it and starts clean anyway.
          requestNewQuery()
        },
      },
    ]
    return [...routeCmds, ...(perms?.includes('view') ? actions : [])]
  }, [t, perms])

  const filtered = useMemo(() => filterCommands(commands, query), [commands, query])

  // Global hotkey.
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && (e.key === 'k' || e.key === 'K')) {
        e.preventDefault()
        setOpen((v) => !v)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // Reset state each time it opens.
  useEffect(() => {
    if (open) {
      // eslint-disable-next-line react-hooks/set-state-in-effect -- one-shot reset when the palette opens
      setQuery('')
      setCursor(0)
      setTimeout(() => inputRef.current?.focus(), 40)
    }
  }, [open])

  // Clamp the cursor to the current list during render instead of in an
  // effect — avoids a cascading re-render when `filtered` shrinks.
  const safeCursor = Math.min(cursor, Math.max(0, filtered.length - 1))

  const runAt = useCallback(
    (idx: number) => {
      const cmd = filtered[idx]
      if (!cmd) return
      setOpen(false)
      cmd.run(navigate)
    },
    [filtered, navigate],
  )

  function onInputKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setCursor(Math.min(filtered.length - 1, safeCursor + 1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setCursor(Math.max(0, safeCursor - 1))
    } else if (e.key === 'Enter') {
      e.preventDefault()
      runAt(safeCursor)
    }
  }

  // Scroll the active row into view.
  useEffect(() => {
    const el = listRef.current?.querySelector<HTMLElement>(`[data-idx="${safeCursor}"]`)
    el?.scrollIntoView({ block: 'nearest' })
  }, [safeCursor])

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent showCloseButton={false} className="flex flex-col gap-0 overflow-hidden p-0 sm:max-w-[560px] max-h-[70vh] !p-0">
        <div className="flex items-center gap-3 px-4 py-3 [box-shadow:0_1px_0_var(--color-line)_inset]">
          <HugeiconsIcon icon={Search01Icon} strokeWidth={2} className="size-4 shrink-0 text-fg-faint" />
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value)
              setCursor(0)
            }}
            onKeyDown={onInputKeyDown}
            placeholder={t('palettePlaceholder')}
            aria-label={t('paletteSearchAria')}
            role="combobox"
            aria-expanded
            aria-controls="cmdk-list"
            aria-autocomplete="list"
            aria-activedescendant={filtered.length ? `cmdk-opt-${safeCursor}` : undefined}
            className="flex-1 bg-transparent text-15 text-foreground outline-none placeholder:text-fg-faint"
          />
        </div>

        <div
          ref={listRef}
          id="cmdk-list"
          role="listbox"
          aria-label={t('commandsAria')}
          className="max-h-[calc(70vh-110px)] overflow-y-auto p-1.5"
        >
          {filtered.length === 0 ? (
            <div role="status" className="px-3 py-8 text-center text-13 text-fg-faint">
              {t('noMatchingCommand', { q: query })}
            </div>
          ) : (
            filtered.map((c, i) => (
              <button
                key={c.id}
                id={`cmdk-opt-${i}`}
                role="option"
                aria-selected={i === safeCursor}
                tabIndex={-1}
                data-idx={i}
                onMouseEnter={() => setCursor(i)}
                onClick={() => runAt(i)}
                className={cn(
                  'flex w-full items-center gap-3 rounded-md px-3 py-2 text-left',
                  'transition-colors',
                  i === safeCursor ? 'bg-secondary' : 'hover:bg-accent',
                )}
              >
                {c.icon ? (
                  <HugeiconsIcon icon={c.icon} strokeWidth={2} className="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
                ) : (
                  <span className="size-3.5" aria-hidden="true" />
                )}
                <span className="flex-1 text-14 font-medium text-foreground">
                  {c.label}
                </span>
                {c.hint && (
                  <span className="font-mono text-11 text-fg-faint">{c.hint}</span>
                )}
                {i === safeCursor && (
                  <HugeiconsIcon icon={CornerDownLeftIcon} strokeWidth={2} className="size-3.5 text-muted-foreground" />
                )}
              </button>
            ))
          )}
        </div>

        <div className="flex items-center gap-4 px-4 py-2.5 [box-shadow:0_-1px_0_var(--color-line)_inset]">
          <Hint k="↑↓" label={t('hintMove')} />
          <Hint k="↵" label={t('hintRun')} />
          <Hint k="esc" label={t('hintClose')} />
          <span className="ml-auto font-mono text-11 text-fg-faint">
            {t('nItems', { n: filtered.length })}
          </span>
        </div>
      </DialogContent>
    </Dialog>
  )
}


function Hint({ k, label }: { k: string; label: string }) {
  return (
    <span className="flex items-center gap-1.5">
      <kbd className="rounded bg-secondary px-1.5 py-0.5 font-mono text-10 text-muted-foreground">
        {k}
      </kbd>
      <span className="text-11 text-fg-faint">{label}</span>
    </span>
  )
}
