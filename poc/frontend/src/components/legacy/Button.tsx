// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { forwardRef, type ButtonHTMLAttributes } from 'react'
import { cn } from '@/lib/utils'

type Variant = 'primary' | 'secondary' | 'ghost' | 'pill' | 'pill-secondary'
type Size = 'sm' | 'md' | 'lg'

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant
  size?: Size
}

/*
 * Geist button.
 * - primary: black surface, white text — main CTA
 * - secondary: white surface with shadow-as-border ring — neutral action
 * - ghost: transparent until hover — sub-actions inside cards
 * No border CSS anywhere; everything is shadow-driven.
 */
export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { className, variant = 'secondary', size = 'md', disabled, ...rest },
  ref,
) {
  const sizeClass = {
    sm: 'h-7 px-3 text-13',
    md: 'h-9 px-4 text-14',
    lg: 'h-11 px-5 text-14',
  }[size]

  const variantClass = {
    primary:
      'bg-foreground text-primary-foreground hover:opacity-90 active:opacity-85 disabled:opacity-40 rounded-md',
    secondary:
      'bg-card text-foreground hover:bg-accent disabled:opacity-40 [box-shadow:var(--shadow-ring-light)] rounded-md',
    ghost:
      'bg-transparent text-foreground hover:bg-[var(--t-s3)] disabled:opacity-40 rounded-md',
    pill:
      'bg-foreground text-primary-foreground hover:opacity-90 disabled:opacity-40 rounded-full',
    'pill-secondary':
      'bg-card text-foreground hover:bg-accent disabled:opacity-40 [box-shadow:var(--shadow-ring-light)] rounded-full',
  }[variant]

  return (
    <button
      ref={ref}
      disabled={disabled}
      className={cn(
        'inline-flex items-center justify-center gap-1.5',
        'font-medium leading-none',
        'transition-all duration-100 active:scale-[0.98]',
        'focus-visible:outline-none focus-visible:[box-shadow:var(--shadow-focus)]',
        'disabled:cursor-not-allowed',
        sizeClass,
        variantClass,
        className,
      )}
      {...rest}
    />
  )
})
