// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { HTMLAttributes } from 'react'
import { cn } from '@/lib/utils'

type Tone =
  | 'blue'
  | 'gray'
  | 'sev-info'
  | 'sev-low'
  | 'sev-medium'
  | 'sev-high'
  | 'sev-critical'

export function Pill({
  className,
  tone = 'blue',
  children,
  ...rest
}: HTMLAttributes<HTMLSpanElement> & { tone?: Tone }) {
  const toneClass: Record<Tone, string> = {
    blue: 'pill-blue',
    gray: 'pill-gray',
    'sev-info': 'sev-info',
    'sev-low': 'sev-low',
    'sev-medium': 'sev-medium',
    'sev-high': 'sev-high',
    'sev-critical': 'sev-critical',
  }
  return (
    <span className={cn('pill', toneClass[tone], className)} {...rest}>
      {children}
    </span>
  )
}

/*
 * Mono uppercase technical label — Geist Mono 12px weight 500.
 * Used for section eyebrows ("PROMPT VERSION", "INDEX") and column headers.
 */
export function LabelMono({
  className,
  children,
  ...rest
}: HTMLAttributes<HTMLSpanElement>) {
  return (
    <span className={cn('label-mono', className)} {...rest}>
      {children}
    </span>
  )
}
