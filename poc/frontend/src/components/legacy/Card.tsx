// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { HTMLAttributes } from 'react'
import { cn } from '@/lib/utils'

/*
 * Card surface — multi-layer shadow stack including the inner
 * var(--t-s1) ring that gives the card a subtle inner glow.
 * No CSS borders.
 */
export function Card({ className, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        'card-shadow-full rounded-lg bg-card',
        className,
      )}
      {...rest}
    />
  )
}

export function CardHeader({ className, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn('px-5 pt-5 pb-3', className)} {...rest} />
}

export function CardBody({ className, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn('px-5 py-3', className)} {...rest} />
}

export function CardFooter({ className, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn('px-5 pt-3 pb-5', className)} {...rest} />
}

export function CardDivider({ className }: { className?: string }) {
  return (
    <div
      className={cn('h-px w-full bg-[var(--color-line)]', className)}
      role="presentation"
    />
  )
}
