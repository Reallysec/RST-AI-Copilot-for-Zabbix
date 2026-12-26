// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { forwardRef, type InputHTMLAttributes, type TextareaHTMLAttributes } from 'react'
import { cn } from '@/lib/utils'

const fieldBase = cn(
  'w-full rounded-md bg-card px-3 py-2',
  'text-14 leading-[1.43] text-foreground',
  'placeholder:text-[var(--t-fg-faint)]',
  '[box-shadow:var(--shadow-ring-light)]',
  'transition-shadow duration-100',
  'hover:[box-shadow:var(--shadow-ring)]',
  'focus-visible:outline-none focus-visible:[box-shadow:var(--shadow-focus)]',
  'disabled:bg-accent disabled:text-[var(--t-fg-faint)] disabled:cursor-not-allowed',
)

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(
  function Input({ className, ...rest }, ref) {
    return (
      <input
        ref={ref}
        className={cn(fieldBase, 'h-9 font-[var(--font-sans)]', className)}
        {...rest}
      />
    )
  },
)

export const Textarea = forwardRef<
  HTMLTextAreaElement,
  TextareaHTMLAttributes<HTMLTextAreaElement>
>(function Textarea({ className, ...rest }, ref) {
  return (
    <textarea
      ref={ref}
      className={cn(
        fieldBase,
        'min-h-[88px] resize-y font-[var(--font-sans)]',
        className,
      )}
      {...rest}
    />
  )
})
