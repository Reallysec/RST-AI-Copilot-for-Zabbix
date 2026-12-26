// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { createFileRoute, redirect } from '@tanstack/react-router'

/* 会话列表并进了智能查询页的会话切换器；老链接跳过去。 */
export const Route = createFileRoute('/_app/conversations')({
  beforeLoad: () => {
    throw redirect({ to: '/' })
  },
})
