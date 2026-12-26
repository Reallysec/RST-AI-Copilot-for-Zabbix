// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { ReactNode } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { SquareLock02Icon } from '@hugeicons/core-free-icons'

import { Alert, AlertAction, AlertDescription } from '@/components/reui/alert'
import { Button } from '@/components/ui/button'
import type { PaidFeature } from '@/lib/api'
import { openUpgrade } from '@/lib/entitlements'
import { useT } from '@/lib/i18n'
import { upgradeCopy } from '@/locales/upgrade'

/* 页面里说明「这一块要企业版」的一条提示。页面本身照常可用，只有这一块不生效。 */
export function EnterpriseNotice({ feature, children }: { feature: PaidFeature; children: ReactNode }) {
  const t = useT(upgradeCopy)
  return (
    <Alert variant="info" role="note" data-testid={`enterprise-notice-${feature}`}>
      <HugeiconsIcon icon={SquareLock02Icon} strokeWidth={2} aria-hidden="true" />
      <AlertDescription>{children}</AlertDescription>
      <AlertAction>
        <Button variant="outline" size="sm" onClick={() => openUpgrade(feature)}>{t('aboutEnterprise')}</Button>
      </AlertAction>
    </Alert>
  )
}
