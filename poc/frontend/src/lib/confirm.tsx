// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useState, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { Dialog, DialogContent, DialogBody, DialogFooter } from '@/components/legacy/Dialog'
import { Button } from '@/components/legacy/Button'
import { translate } from '@/lib/i18n'
import { commonCopy } from '@/locales/common'

/*
 * Promise-based in-app confirm — a themed replacement for window.confirm().
 * Native confirm() blocks the renderer (bad UX + freezes automation) and looks
 * nothing like the rest of the app. This mounts a Geist-skinned Dialog and
 * resolves true/false. Esc / overlay click / cancel all resolve false.
 *
 *   if (!(await confirmDialog({ message: '删除？', danger: true }))) return
 */

interface ConfirmOptions {
  title?: string
  message: string
  /** 说明下面的补充内容，太长时自己滚动。 */
  detail?: ReactNode
  confirmLabel?: string
  cancelLabel?: string
  /** Red confirm button for destructive actions. */
  danger?: boolean
}

export function confirmDialog(opts: ConfirmOptions | string): Promise<boolean> {
  const options: ConfirmOptions = typeof opts === 'string' ? { message: opts } : opts
  return new Promise((resolve) => {
    const host = document.createElement('div')
    document.body.appendChild(host)
    const root = createRoot(host)
    const cleanup = () => {
      root.unmount()
      host.remove()
    }

    function ConfirmHost() {
      const [open, setOpen] = useState(true)
      const title = options.title ?? translate(commonCopy, 'confirmTitle')
      const finish = (value: boolean) => {
        setOpen(false)
        resolve(value)
        // Let the Radix exit animation play before tearing the tree down.
        setTimeout(cleanup, 220)
      }
      return (
        <Dialog
          open={open}
          onOpenChange={(next) => {
            if (!next) finish(false)
          }}
        >
          <DialogContent width={options.detail ? 560 : 420} title={title} hideClose>
            <DialogBody>
              <h3 className="text-16 font-semibold tracking-[-0.3px] text-foreground">
                {title}
              </h3>
              <p className="text-14 leading-relaxed text-[var(--t-fg-muted)]">{options.message}</p>
              {options.detail && <div className="max-h-[45vh] overflow-y-auto">{options.detail}</div>}
            </DialogBody>
            <DialogFooter>
              <Button variant="ghost" size="md" onClick={() => finish(false)}>
                {options.cancelLabel ?? translate(commonCopy, 'cancel')}
              </Button>
              <Button
                variant="pill"
                size="md"
                onClick={() => finish(true)}
                className={
                  options.danger
                    ? 'bg-destructive-foreground text-white hover:opacity-90'
                    : undefined
                }
              >
                {options.confirmLabel ?? translate(commonCopy, 'ok')}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )
    }

    root.render(<ConfirmHost />)
  })
}
