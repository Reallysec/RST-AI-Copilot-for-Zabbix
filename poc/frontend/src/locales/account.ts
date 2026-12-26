// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 个人资料 / 偏好设置页 + 侧栏底部账号菜单。样板见 `shell.ts` 开头。 */
export type AccountKey =
  | 'title'
  | 'tabProfile'
  | 'tabPreferences'
  | 'menuOpen'
  | 'themeSystem'
  | 'cardProfile'
  | 'fieldAvatar'
  | 'fieldAccount'
  | 'fieldRole'
  | 'fieldSource'
  | 'sourcePassword'
  | 'sourceSso'
  | 'sourceProxy'
  | 'sourceToken'
  | 'cardPassword'
  | 'cardUi'
  | 'fieldLanguage'
  | 'fieldLanguageDesc'
  | 'fieldTheme'
  | 'cardQuery'
  | 'fieldDefaultIndex'
  | 'fieldDefaultIndexDesc'
  | 'fieldPageSize'
  | 'fieldColumns'
  | 'fieldColumnsDesc'
  | 'columnsCount'
  | 'columnsNone'
  | 'columnsReset'
  | 'columnsResetOk'
  | 'savedHint'

export const accountCopy = {
  zh: {
    title: '账号',
    tabProfile: '个人资料',
    tabPreferences: '偏好设置',
    menuOpen: '打开账号菜单',
    themeSystem: '跟随系统',

    cardProfile: '个人资料',
    fieldAvatar: '头像',
    fieldAccount: '账号',
    fieldRole: '角色',
    fieldSource: '登录方式',
    sourcePassword: '密码登录',
    sourceSso: '单点登录',
    sourceProxy: '反向代理身份',
    sourceToken: '运维令牌',

    cardPassword: '修改密码',

    cardUi: '界面',
    fieldLanguage: '语言',
    fieldLanguageDesc: '界面文案的语言；AI 生成的分析也会跟着用这种语言。',
    fieldTheme: '主题',

    cardQuery: '查询',
    fieldDefaultIndex: '默认主机组',
    fieldDefaultIndexDesc: '进入对话查询、触发器等页面时预选的主机组；留空则每次自己选。',
    fieldPageSize: '每页行数',
    fieldColumns: '记住的列集',
    fieldColumnsDesc: '结果表里你为各主机组挑过的列，按主机组记着。',
    columnsCount: '{n} 个主机组',
    columnsNone: '还没有',
    columnsReset: '全部重置',
    columnsResetOk: '列集已重置',
    savedHint: '改动即时保存。',
  },
  en: {
    title: 'Account',
    tabProfile: 'Profile',
    tabPreferences: 'Preferences',
    menuOpen: 'Open account menu',
    themeSystem: 'System',

    cardProfile: 'Profile',
    fieldAvatar: 'Avatar',
    fieldAccount: 'Account',
    fieldRole: 'Role',
    fieldSource: 'Sign-in method',
    sourcePassword: 'Password',
    sourceSso: 'Single sign-on',
    sourceProxy: 'Reverse-proxy identity',
    sourceToken: 'Ops token',

    cardPassword: 'Change password',

    cardUi: 'Interface',
    fieldLanguage: 'Language',
    fieldLanguageDesc: 'Language of the interface; AI-generated analysis follows it too.',
    fieldTheme: 'Theme',

    cardQuery: 'Query',
    fieldDefaultIndex: 'Default host group',
    fieldDefaultIndexDesc: 'Preselected on chat, triggers and other host-group pages; leave empty to pick each time.',
    fieldPageSize: 'Rows per page',
    fieldColumns: 'Remembered columns',
    fieldColumnsDesc: 'The columns you picked in result tables, kept per host group.',
    columnsCount: '{n} {n|host group|host groups}',
    columnsNone: 'None yet',
    columnsReset: 'Reset all',
    columnsResetOk: 'Column sets reset',
    savedHint: 'Changes are saved immediately.',
  },
} satisfies Bundle<AccountKey>
