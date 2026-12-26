// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * Frontend error classifier (A#6). The gateway passes through Zabbix
 * JSON-RPC / validation errors, but a raw "Invalid params." or "-32602"
 * means little to an analyst. This maps common substrings to a short
 * hint (in the UI language, `locales/lib.ts`) + whether an AI "repair with the
 * error" retry makes sense.
 *
 * It never changes the original message — it only adds guidance beside it.
 * Rules are adapted for Zabbix (JSON-RPC *.get calls), not Elastic DSL.
 */

import { translate } from '@/lib/i18n'
import { type LibKey, libCopy } from '@/locales/lib'

export interface ErrorHelp {
  /** One-line cause/advice in the UI language, or null when we have nothing to add. */
  hint: string | null
  /** True when re-running generation with the error fed back is likely to help. */
  retryable: boolean
}

interface Rule {
  test: RegExp
  hint: LibKey
  retryable?: boolean
}

// Ordered — first match wins, so put the specific patterns before the generic.
const RULES: Rule[] = [
  {
    test: /只允许只读|禁止的写操作|read[- ]?only|forbidden/i,
    hint: 'errReadOnly',
    retryable: true,
  },
  {
    test: /selectHosts|不支持.*参数|problem\.get|event\.get/i,
    hint: 'errMethodParams',
    retryable: true,
  },
  {
    test: /invalid params|incorrect .*method|-32602|参数.*非法|拼写|unknown|无效/i,
    hint: 'errInvalidParams',
    retryable: true,
  },
  {
    test: /no permission|not authori[sz]ed|permission denied|无权|权限/i,
    hint: 'errPermission',
    retryable: false,
  },
  {
    test: /session terminated|re-?login|token.*expir|会话.*过期|未登录/i,
    hint: 'errSession',
    retryable: false,
  },
  {
    test: /host group.*not found|主机组.*没有主机|不在该主机组|没有主机/i,
    hint: 'errHostGroup',
    retryable: false,
  },
  {
    test: /缺少 method|params 必须是|嵌套过深|不是.*JSON|json_?parse|failed to parse/i,
    hint: 'errCallShape',
    retryable: true,
  },
  {
    test: /\b429\b|rate.?limit|too many requests|quota|配额/i,
    hint: 'errRateLimited',
    retryable: false,
  },
  {
    test: /timed? ?out|timeout|deadline/i,
    hint: 'errTimeout',
    retryable: false,
  },
  {
    test: /revoked|FeatureLocked|license|未激活|expired/i,
    hint: 'errLicense',
    retryable: false,
  },
  {
    test: /failed to fetch|networkerror|econnrefused|502|503|504|gateway/i,
    hint: 'errUnreachable',
    retryable: false,
  },
]

export function classifyError(message: string | null | undefined): ErrorHelp {
  const msg = (message ?? '').toString()
  if (!msg.trim()) return { hint: null, retryable: false }
  for (const r of RULES) {
    if (r.test.test(msg)) return { hint: translate(libCopy, r.hint), retryable: !!r.retryable }
  }
  return { hint: null, retryable: false }
}
