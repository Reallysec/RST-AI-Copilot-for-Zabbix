// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { ArrowRight01Icon, ChevronDownIcon } from '@hugeicons/core-free-icons'

import type { PlatformCheck, PlatformVerdict } from '@/lib/api/platform'
import { useT } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { platformCopy, type PlatformKey } from '@/locales/platform'
import { Badge, type BadgeProps } from '@/components/reui/badge'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Item, ItemActions, ItemContent, ItemDescription, ItemTitle } from '@/components/ui/item'
import { Separator } from '@/components/ui/separator'
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from '@/components/ui/table'
import { groupChecks, splitDetail, type GroupId } from './checkDetail'

/*
 * 检查项分组列表，可折叠：需处理 / 查不了 / 通过。
 * 需处理默认展开，通过那组默认收起，全过时才展开。每行标题 + 判定徽标 + 一句
 * 说明，行尾箭头展开处置建议和明细表。产品只读：建议是给运维粘贴的配置参数或
 * 命令，不代客户改 Zabbix。
 */

const VERDICT: Record<PlatformVerdict, { label: PlatformKey; badge: BadgeProps['variant'] }> = {
  ok: { label: 'verdictOk', badge: 'success-light' },
  warn: { label: 'verdictWarn', badge: 'warning-light' },
  fail: { label: 'verdictFail', badge: 'destructive-light' },
  // 查不了 ≠ 没问题：API 权限不足或缺内部监控项时是这个，中性刻意区别于 warn。
  unknown: { label: 'verdictUnknown', badge: 'secondary' },
}

const GROUP_LABEL: Record<GroupId, PlatformKey> = {
  todo: 'groupTodo',
  ok: 'groupOk',
  unknown: 'groupUnknown',
}

function VerdictBadge({ verdict }: { verdict: string }) {
  const t = useT(platformCopy)
  const v = VERDICT[verdict as PlatformVerdict] ?? VERDICT.unknown
  return <Badge variant={v.badge} size="sm">{t(v.label)}</Badge>
}

export function CheckGroups({ checks }: { checks: PlatformCheck[] }) {
  const t = useT(platformCopy)
  const groups = groupChecks(checks)
  const nothingTodo = groups.todo.length === 0 && groups.unknown.length === 0

  return (
    <div className="flex flex-col gap-3">
      {(['todo', 'unknown', 'ok'] as const).map((id) => {
        const items = groups[id]
        if (items.length === 0) return null
        return (
          <Frame key={id} stacked dense spacing="sm">
            <Collapsible defaultOpen={id !== 'ok' || nothingTodo}>
              <CollapsibleTrigger className="flex w-full rounded-lg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
                <FrameHeader className="flex grow flex-row items-center justify-between gap-2 px-4 py-2">
                  <FrameTitle className="flex items-center gap-2">
                    {t(GROUP_LABEL[id])}
                    <span className="font-normal text-muted-foreground tabular-nums">{items.length}</span>
                  </FrameTitle>
                  <HugeiconsIcon
                    icon={ArrowRight01Icon}
                    strokeWidth={2}
                    className="mr-2 size-4 text-muted-foreground transition-transform in-data-open:rotate-90"
                    aria-hidden="true"
                  />
                </FrameHeader>
              </CollapsibleTrigger>
              <CollapsibleContent>
                <FramePanel className="p-0!">
                  {items.map((c, i) => (
                    <div key={c.id}>
                      {i > 0 && <Separator />}
                      <CheckRow check={c} />
                    </div>
                  ))}
                </FramePanel>
              </CollapsibleContent>
            </Collapsible>
          </Frame>
        )
      })}
    </div>
  )
}

function CheckRow({ check }: { check: PlatformCheck }) {
  const t = useT(platformCopy)
  // 异常项默认展开：需要处理的东西不该再多点一次才能看见。
  const [open, setOpen] = useState(check.verdict === 'fail')
  const hasDetail = check.detail && Object.keys(check.detail).length > 0
  const expandable = Boolean(hasDetail || check.advice)

  return (
    <Collapsible open={open} onOpenChange={setOpen}>
      <Item className="px-4">
        <ItemContent>
          <ItemTitle className="gap-2">
            {check.title}
            <VerdictBadge verdict={check.verdict} />
          </ItemTitle>
          <ItemDescription>{check.summary}</ItemDescription>
        </ItemContent>
        {expandable && (
          <ItemActions>
            <CollapsibleTrigger
              render={<Button variant="ghost" size="icon-sm" aria-label={open ? t('collapse') : t('expand')} />}
              className="text-muted-foreground"
            >
              <HugeiconsIcon
                icon={ChevronDownIcon}
                strokeWidth={2}
                className={cn('size-4 transition-transform', open && 'rotate-180')}
              />
            </CollapsibleTrigger>
          </ItemActions>
        )}
      </Item>
      <CollapsibleContent className="flex flex-col gap-2 px-4 pb-3">
        {check.advice && (
          <div className="rounded-lg bg-muted/50 px-3 py-2.5 text-sm leading-relaxed whitespace-pre-wrap">
            {check.advice}
          </div>
        )}
        {hasDetail && <CheckDetail detail={check.detail} />}
      </CollapsibleContent>
    </Collapsible>
  )
}

/*
 * 一条检查的证据。形状按检查项而定，但长的那些都是扁平对象数组（每个 proxy、
 * 每类进程一行）：画成表。键名保持原样不翻译 —— 那是 Zabbix 的字段/参数名，
 * 看的人是照着它去 zabbix_server.conf 或前端里查的。
 */
function CheckDetail({ detail }: { detail: Record<string, unknown> }) {
  const { scalars, tables, rest } = splitDetail(detail)
  return (
    <div className="flex flex-col gap-2">
      {scalars.length > 0 && (
        <div className="flex flex-wrap gap-x-5 gap-y-1 rounded-lg bg-muted/50 px-3 py-2.5">
          {scalars.map(([k, v]) => (
            <span key={k} className="font-mono text-11 text-muted-foreground">
              {k} <span className="text-foreground">{v == null ? '—' : String(v)}</span>
            </span>
          ))}
        </div>
      )}

      {tables.map(([key, items]) => {
        const cols = [...new Set(items.flatMap((it) => Object.keys(it)))]
        return (
          <div key={key} className="overflow-x-auto rounded-lg border">
            <Table>
              <TableHeader>
                <TableRow>
                  {cols.map((c) => (
                    <TableHead key={c} className="font-mono text-11">{c}</TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {items.map((it, i) => (
                  <TableRow key={i}>
                    {cols.map((c) => (
                      <TableCell key={c} className="font-mono text-11 whitespace-nowrap">
                        {it[c] == null ? '—' : String(it[c])}
                      </TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )
      })}

      {Object.keys(rest).length > 0 && (
        <pre className="overflow-x-auto rounded-lg bg-muted/50 px-3 py-2.5 font-mono text-11 leading-[1.5]">
          {JSON.stringify(rest, null, 2)}
        </pre>
      )}
    </div>
  )
}
