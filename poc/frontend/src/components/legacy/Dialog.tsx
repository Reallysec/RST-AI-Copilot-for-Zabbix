// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { Dialog as RD } from '@base-ui/react/dialog'
import { X } from 'lucide-react'
import type { ReactNode } from 'react'
import { useT } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { commonCopy } from '@/locales/common'

/*
 * Geist-skinned Base UI Dialog (was Radix; same API for open/onOpenChange). Same shadow-as-border + Geist tokens as the
 * rest of the app. The overlay is a subtle white-tinted scrim (matches
 * --ds-overlay-backdrop-color from the brief). The content card uses the
 * full multi-layer card shadow with the inner var(--t-s1) glow.
 *
 * Composition mirrors Radix's:
 *   <Dialog open={x} onOpenChange={setX}>
 *     <DialogContent title="..." description="...">...</DialogContent>
 *   </Dialog>
 *
 * Or for trigger-driven flows:
 *   <Dialog>
 *     <DialogTrigger render={<button />} />
 *     <DialogContent>...</DialogContent>
 *   </Dialog>
 */

export const Dialog = RD.Root
export const DialogTrigger = RD.Trigger
export const DialogClose = RD.Close

interface ContentProps {
  children: ReactNode
  /** Width in px. Defaults to 720 (Geist hero width). */
  width?: number | string
  /** Allow tall content; default 86vh. */
  maxHeight?: string
  className?: string
  title?: string
  description?: string
  /** Hide the default close X button (e.g., when you provide your own). */
  hideClose?: boolean
}

export function DialogContent({
  children,
  width = 720,
  maxHeight = '86vh',
  className,
  title,
  description,
  hideClose,
}: ContentProps) {
  const t = useT(commonCopy)
  return (
    <RD.Portal>
      <RD.Backdrop
        className={cn(
          'fixed inset-0 z-40',
          'bg-white/70 backdrop-blur-sm dark:bg-black/60',
          'data-open:animate-in data-closed:animate-out',
          'data-open:fade-in-0 data-closed:fade-out-0',
        )}
        style={{
          animation: 'dialog-overlay-in 200ms cubic-bezier(0.16, 1, 0.3, 1)',
        }}
      />
      <RD.Popup
        className={cn(
          'fixed left-1/2 top-1/2 z-50 -translate-x-1/2 -translate-y-1/2',
          'w-[calc(100vw-32px)] rounded-2xl bg-card outline-none',
          'flex flex-col overflow-hidden',
          className,
        )}
        style={{
          width,
          maxWidth: 'calc(100vw - 32px)',
          maxHeight,
          boxShadow: 'var(--shadow-pop)',
          animation: 'dialog-content-in 240ms cubic-bezier(0.16, 1, 0.3, 1)',
        }}
      >
        {title ? (
          <RD.Title className="sr-only">{title}</RD.Title>
        ) : (
          <RD.Title className="sr-only">Dialog</RD.Title>
        )}
        {description && <RD.Description className="sr-only">{description}</RD.Description>}

        {!hideClose && (
          <RD.Close
            className={cn(
              'absolute right-3 top-3 z-10 inline-flex size-7 items-center justify-center',
              'rounded-md text-[var(--t-fg-muted)] transition-colors',
              'hover:bg-[var(--t-s3)] hover:text-foreground',
              'focus-visible:outline-none focus-visible:[box-shadow:var(--shadow-focus)]',
            )}
            aria-label={t('close')}
          >
            <X className="size-4" />
          </RD.Close>
        )}

        {children}
      </RD.Popup>
    </RD.Portal>
  )
}

/*
 * Convenience header: title + optional sub-line + a meta row on the right
 * for badges/pills. Most consumer dialogs use this shape.
 */
export function DialogHeader({
  title,
  eyebrow,
  meta,
  className,
}: {
  title: string
  eyebrow?: string
  meta?: ReactNode
  className?: string
}) {
  return (
    <header
      className={cn(
        'flex items-start justify-between gap-4 px-6 pt-5 pb-4',
        '[box-shadow:0_1px_0_var(--color-line)_inset]',
        className,
      )}
    >
      <div className="flex flex-col gap-1">
        {eyebrow && <span className="label-mono">{eyebrow}</span>}
        <h3 className="text-[20px] font-semibold tracking-[-0.6px] text-foreground">{title}</h3>
      </div>
      {meta && <div className="flex shrink-0 items-center gap-2 pt-1">{meta}</div>}
    </header>
  )
}

/* Scrollable body. With DialogContent now `flex flex-col`, `flex-1` actually
 * shrinks/grows correctly within the bounded content height, so we no longer
 * need a hard-coded `calc(86vh - 130px)` that didn't account for header height
 * variance. The inner scroll keeps long forms (Dashboards panel editor) usable
 * without clipping the top title row off the viewport.
 */
export function DialogBody({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div
      className={cn(
        'flex-1 min-h-0 overflow-auto px-6 py-5 space-y-4',
        className,
      )}
    >
      {children}
    </div>
  )
}

export function DialogFooter({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <footer
      className={cn(
        'flex items-center justify-end gap-2 px-6 py-4',
        '[box-shadow:0_-1px_0_var(--color-line)_inset]',
        className,
      )}
    >
      {children}
    </footer>
  )
}
