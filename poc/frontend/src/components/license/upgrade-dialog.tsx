// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useState } from 'react'
import { useNavigate } from '@tanstack/react-router'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  Clock01Icon, Key01Icon, LinkSquare02Icon, SquareLock02Icon,
} from '@hugeicons/core-free-icons'

import { ProductMark } from '@/components/Logo'
import { Button } from '@/components/ui/button'
import {
  Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { UPGRADE_NEEDED_EVENT, type UpgradeNeededDetail } from '@/lib/api'
import { trialUrl } from '@/lib/entitlements'
import { useLang, useT } from '@/lib/i18n'
import { upgradeCopy, type UpgradeKey } from '@/locales/upgrade'

/*
 * 升级弹窗：说清楚要的是哪个功能，给两条路（导入许可、申请试用）。
 *
 * 全站只挂一个（AppShell 里的 <UpgradeHost/>），谁要弹就 openUpgrade(...)（lib/entitlements）；后端
 * 403 的兜底走同一个事件（lib/api.ts emitUpgradeNeeded），两条路弹出来是同一个框。
 */

/** 打开时聚焦主按钮：默认会落到第一个可聚焦的元素，也就是试用外链那一行，描一圈焦点框像被选中了。 */
const focusPrimary = () => document.querySelector<HTMLElement>('[data-upgrade-primary]')

export function UpgradeHost() {
  const t = useT(upgradeCopy)
  const lang = useLang()
  const navigate = useNavigate()
  const [detail, setDetail] = useState<UpgradeNeededDetail | null>(null)

  useEffect(() => {
    const h = (e: Event) => setDetail((e as CustomEvent<UpgradeNeededDetail>).detail)
    window.addEventListener(UPGRADE_NEEDED_EVENT, h)
    return () => window.removeEventListener(UPGRADE_NEEDED_EVENT, h)
  }, [])

  const target = detail?.feature ?? 'agentic_investigation'
  const title = t('needEnt', { feature: t(`fName_${target}` as UpgradeKey) })
  const description = t(`fDesc_${target}` as UpgradeKey)

  function go(hash?: string) {
    setDetail(null)
    void navigate({ to: '/license', hash })
  }

  return (
    <Dialog open={detail !== null} onOpenChange={(o) => !o && setDetail(null)}>
      <DialogContent className="max-h-[88vh] gap-5 overflow-y-auto sm:max-w-md" initialFocus={focusPrimary}>
        <DialogHeader className="pr-8">
          <div className="mb-1 flex items-center gap-2 text-muted-foreground" aria-hidden="true">
            <ProductMark size={20} />
            <HugeiconsIcon icon={SquareLock02Icon} strokeWidth={2} className="size-4" />
          </div>
          <DialogTitle className="leading-snug">{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>

        <ul className="divide-y rounded-lg border">
          <li className="flex gap-3 px-4 py-3">
            <HugeiconsIcon icon={Key01Icon} strokeWidth={2} aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
            <div>
              <p className="font-medium">{t('noteImport')}</p>
              <p className="text-xs leading-relaxed text-muted-foreground">{t('noteImportDesc')}</p>
            </div>
          </li>
          <li>
            <a
              href={trialUrl(lang)}
              target="_blank"
              rel="noopener noreferrer"
              data-testid="upgrade-trial-link"
              className="flex gap-3 rounded-b-lg px-4 py-3 outline-none transition-colors hover:bg-accent/40 focus-visible:ring-2 focus-visible:ring-ring"
            >
              <HugeiconsIcon icon={Clock01Icon} strokeWidth={2} aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
              <div className="flex-1">
                <p className="font-medium">{t('noteTrial')}</p>
                <p className="text-xs leading-relaxed text-muted-foreground">{t('noteTrialDesc')}</p>
              </div>
              <HugeiconsIcon icon={LinkSquare02Icon} strokeWidth={2} aria-hidden="true" className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
            </a>
          </li>
        </ul>

        <DialogFooter className="sm:items-center">
          <Button type="button" variant="link" size="sm" className="px-0 sm:mr-auto" onClick={() => go('editions')}>
            {t('compare')}
          </Button>
          <DialogClose render={<Button type="button" variant="outline" />}>{t('cancel')}</DialogClose>
          <Button type="button" data-upgrade-primary onClick={() => go()}>{t('importLicense')}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
