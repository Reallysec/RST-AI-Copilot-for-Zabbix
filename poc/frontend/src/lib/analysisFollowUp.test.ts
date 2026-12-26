// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { beforeEach, describe, expect, it } from 'vitest'

import { setLang } from '@/lib/i18n'
import { followUpQuestion, kindLabel, recordTitle } from './analysisFollowUp'

/* 断言比的是中文文案，先把语言钉死（node 环境里默认回落到 en）。 */
beforeEach(() => setLang('zh'))

describe('followUpQuestion', () => {
  it('调查记录：拿受影响设备接出一句问题', () => {
    expect(followUpQuestion({ kind: 'investigation', subject: { type: 'host', value: 'core-sw-01' } }))
      .toBe('core-sw-01 最近 24 小时有哪些问题')
  })

  it('收敛记录接不出问题', () => {
    expect(followUpQuestion({ kind: 'triage', subject: { type: 'triage', value: '9 clusters' } })).toBeNull()
  })

  it('主体缺失或空白时不给按钮', () => {
    expect(followUpQuestion({ kind: 'investigation' })).toBeNull()
    expect(followUpQuestion({ kind: 'investigation', subject: { type: 'host', value: '  ' } })).toBeNull()
  })
})

describe('recordTitle', () => {
  it('有标题就用标题', () => {
    expect(recordTitle({ kind: 'investigation', title: '接口 down' })).toBe('接口 down')
  })

  it('"unknown" 不是标题 —— 退回设备', () => {
    expect(recordTitle({ kind: 'investigation', title: 'unknown', subject: { type: 'host', value: 'core-sw-01' } }))
      .toBe('core-sw-01')
  })

  it('收敛记录的主体是「N clusters」，不拿它当标题', () => {
    expect(recordTitle({ kind: 'triage', title: 'unknown', subject: { type: 'triage', value: '9 clusters' } }))
      .toBe('告警收敛')
  })
})

describe('kindLabel', () => {
  it('names the two listed kinds and does not pass unknown kinds off as an investigation', () => {
    expect(kindLabel('triage')).toBe('告警收敛')
    expect(kindLabel('investigation')).toBe('故障调查')
    expect(kindLabel('result_explain')).toBe('结果解读')
    expect(kindLabel('something_new')).toBe('其他分析')
    expect(recordTitle({ kind: 'something_new', title: '' })).toBe('其他分析')
  })
})
