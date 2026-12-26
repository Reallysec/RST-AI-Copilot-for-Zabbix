// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { createFileRoute, redirect } from '@tanstack/react-router'

/*
 * 旧版 react-router 时代的地址 → 新地址。后端报错文案（"在 /v2/activate 调高
 * provider 的 timeout"）、书签和已经发出去的链接里都还有这些路径。
 * 其余未知路径回到首页。
 */
const LEGACY: Record<string, string> = {
  '/activate': '/license',
  '/detection-rule': '/detection-rules',
  '/field-dict': '/field-dictionary',
  '/kb': '/knowledge-base',
  '/feedback': '/ai-settings',
  '/dashboards': '/posture',
}

export const Route = createFileRoute('/$')({
  beforeLoad: ({ params }) => {
    const path = '/' + (params._splat ?? '').replace(/\/+$/, '')
    throw redirect({ to: (LEGACY[path] ?? '/') as never, replace: true })
  },
})
