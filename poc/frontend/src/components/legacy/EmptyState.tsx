// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

/*
 * One empty-state pattern for the whole app. Round 11 retrofit — the 12
 * pages were built by different agents and each rolled its own; this
 * unifies them: faint icon chip, title, one-line description, optional CTA.
 *
 *   <EmptyState
 *     icon={Inbox}
 *     title="知识库为空"
 *     description="上传第一篇 Runbook，让 explain / investigate 引用它。"
 *     action={<Button>上传文档</Button>}
 *   />
 */
interface Props {
  icon: LucideIcon
  title: string
  description?: string
  action?: ReactNode
  /** Tighter vertical padding for in-card empties. Default false (page-level). */
  compact?: boolean
  className?: string
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
  compact = false,
  className,
}: Props) {
  return (
    <div
      className={cn(
        'flex flex-col items-center text-center',
        compact ? 'gap-2.5 py-12' : 'gap-3 py-16',
        className,
      )}
    >
      <span
        className={cn(
          'inline-flex items-center justify-center rounded-xl bg-accent',
          '[box-shadow:var(--shadow-ring-light)]',
          compact ? 'size-9' : 'size-11',
        )}
      >
        <Icon className={cn('text-[var(--t-fg-faint)]', compact ? 'size-4' : 'size-5')} />
      </span>
      <div className={cn('font-semibold text-foreground', compact ? 'text-14' : 'text-16 tracking-[-0.3px]')}>
        {title}
      </div>
      {description && (
        <p className="max-w-[400px] text-13 leading-[1.55] text-muted-foreground">
          {description}
        </p>
      )}
      {action && <div className="pt-1">{action}</div>}
    </div>
  )
}
