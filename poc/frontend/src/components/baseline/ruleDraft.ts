// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/* 规则编辑器的纯逻辑。参数形状对应 backend/baseline/rules.py 的 CHECKS。 */

const DEFAULTS: Record<string, Record<string, unknown>> = {
  item_present: { key_prefix: 'icmpping' },
  lld_present: { key_prefix: 'net.if' },
  template_linked: { patterns: { network: '(?i)snmp', server: '(?i)agent' } },
  unsupported_items: { days: 3 },
  no_data: { hours: 6 },
  disabled_triggers: { max: 0 },
  trigger_dependency: {},
  duplicate_host: {},
  inventory_fields: { fields: ['vendor', 'model', 'serialno_a', 'location'] },
  eol: {},
}

/** 新建规则时按所选检查预填参数；不认识的检查给空对象，交给后端 400 说清楚。 */
export function defaultParams(check: string): Record<string, unknown> {
  return structuredClone(DEFAULTS[check] ?? {})
}

/** 文本框里的 JSON → 参数对象；不是对象（数组、标量、语法错）时返回 null。 */
export function parseParams(text: string): Record<string, unknown> | null {
  try {
    const v: unknown = JSON.parse(text.trim() || '{}')
    return v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null
  } catch {
    return null
  }
}
