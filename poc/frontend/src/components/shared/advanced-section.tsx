// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * 表单里默认收起的「高级」区：主任务用不到、但偶尔要调的参数放这里，
 * 默认视图只留完成任务必需的字段。各页共用这一个，不再各写一份折叠按钮。
 */
import type { ReactNode } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { ArrowRight01Icon } from '@hugeicons/core-free-icons'

import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { useT } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { commonCopy } from '@/locales/common'

export function AdvancedSection({
  children,
  defaultOpen = false,
  label,
  className,
  testId,
  open,
  onOpenChange,
}: {
  children: ReactNode
  /** 已有非默认值时传 true，免得用户看不到自己改过的东西。 */
  defaultOpen?: boolean
  label?: string
  className?: string
  testId?: string
  /** 受控模式：区里的字段校验失败时由页面把它展开。 */
  open?: boolean
  onOpenChange?: (open: boolean) => void
}) {
  const c = useT(commonCopy)
  return (
    <Collapsible
      {...(open === undefined ? { defaultOpen } : { open, onOpenChange: (v: boolean) => onOpenChange?.(v) })}
      className={className}
      data-testid={testId}
    >
      <CollapsibleTrigger className="-ml-1 inline-flex items-center gap-1 rounded-md px-1 py-0.5 text-sm text-muted-foreground transition-colors outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50">
        <HugeiconsIcon
          icon={ArrowRight01Icon}
          strokeWidth={2}
          className="size-3.5 transition-transform in-data-open:rotate-90"
          aria-hidden="true"
        />
        {label ?? c('advanced')}
      </CollapsibleTrigger>
      <CollapsibleContent className={cn('pt-3')}>
        <div className="space-y-4">{children}</div>
      </CollapsibleContent>
    </Collapsible>
  )
}
