// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { ReactNode } from 'react'

import { useT } from '@/lib/i18n'
import { shellCopy, type ShellKey } from '@/locales/shell'
import { PageHeader } from '@/components/shell/page-header'
import { PageTabs } from '@/components/shell/page-tabs'
import {
  Empty, EmptyDescription, EmptyHeader, EmptyTitle,
} from '@/components/ui/empty'

/*
 * Wave 1 只换外壳：Zabbix 版原有页面（hero 大标题 + 居中 1200px 栏）原样挂进新
 * 侧栏外壳。这层包装补上它们没有的两样东西 —— 原来的居中容器和页内标签族。
 * ponytail: wave 2 重做页面时改用 PageHeader，并去掉这层包装。
 */
export function LegacyPage({ children }: { children: ReactNode }) {
  return (
    <div className="mx-auto flex w-full max-w-[1200px] flex-col gap-6 px-2 py-6 md:py-10">
      <PageTabs />
      {children}
    </div>
  )
}

/* 还没搬过来的页面：路由、导航、标签族先就位，正文说一句「建设中」。 */
export function UnderConstruction({ title }: { title: ShellKey }) {
  const t = useT(shellCopy)
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title={t(title)} />
      <Empty className="border border-dashed">
        <EmptyHeader>
          <EmptyTitle>{t('underConstruction')}</EmptyTitle>
          <EmptyDescription>{t('underConstructionBody')}</EmptyDescription>
        </EmptyHeader>
      </Empty>
    </div>
  )
}
