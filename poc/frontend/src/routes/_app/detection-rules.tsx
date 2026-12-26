// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { createFileRoute } from '@tanstack/react-router'

import { parseRulesSearch } from '@/lib/rulesView'
import { DetectionRulePage } from '@/pages/DetectionRulePage'

export const Route = createFileRoute('/_app/detection-rules')({
  // 对话跳进来时带：?tab=trigger|item-key|template|lld|unsupported &q=… &index=… &host=…
  validateSearch: parseRulesSearch,
  component: () => (
    <DetectionRulePage />
  ),
})
