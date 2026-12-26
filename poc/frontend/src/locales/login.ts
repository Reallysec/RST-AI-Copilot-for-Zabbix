// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * 登录页的文案。
 *
 * 这一屏在 AppShell 之外（还没登录，拿不到 per-user prefs），语言按
 * `lib/i18n` 的回落走 —— 在这里切成英文，进去之后整站都是英文。
 *
 * 原先这张表内联在 LoginPage 里，早于 `lib/i18n` 存在；形状本来就是一个
 * Bundle，只是没走 useT。搬过来之后全站文案只有 locales/ 一个去处。
 */
import type { Bundle } from '@/lib/i18n'

export type LoginKey =
  | 'language'
  | 'title'
  | 'username'
  | 'password'
  | 'submit'
  | 'validation'
  | 'failed'
  | 'forgot'
  | 'resetTitle'
  | 'resetBody1'
  | 'resetBody2'
  | 'resetBody3'
  | 'resetBody4'
  | 'themeLight'
  | 'themeDark'
  | 'showPassword'
  | 'hidePassword'
  | 'sideHeadline'
  | 'sideLede'
  | 'hlTriageTitle'
  | 'hlTriageDesc'
  | 'hlInvestigateTitle'
  | 'hlInvestigateDesc'
  | 'hlInspectTitle'
  | 'hlInspectDesc'
  | 'sourceLink'

export const loginCopy: Bundle<LoginKey> = {
  zh: {

    language: '切换到英文',
    title: '登录 RST AI Copilot for Zabbix',
    username: '账号',
    password: '密码',
    submit: '登录',
    validation: '请填写账号和密码。',
    failed: '登录失败，请重试。',
    forgot: '忘记密码？',
    resetTitle: '找回密码',
    resetBody1: '本产品部署在你自己的服务器上，没有找回密码用的邮箱通道，所以密码只能由人来重置：',
    resetBody2: '① 多账号部署：请管理员在「用户」页给你重置密码。',
    resetBody3: '② 单账号部署（只有 admin）：需要运维在网关主机上改登录密码的环境变量并重启网关，具体见 docs/DEPLOYMENT.md。',
    resetBody4: '登录之后可以在账号菜单里自己改密码。',
    themeLight: '切换到浅色',
    themeDark: '切换到深色',
    showPassword: '显示密码',
    hidePassword: '隐藏密码',
    sideHeadline: '让 AI 和你一起值守 Zabbix',
    sideLede: '只读接入现有的 Zabbix，告警来了先分诊、再查根因，结论有据可查。',
    hlTriageTitle: '告警分诊',
    hlTriageDesc: '告警风暴按根因设备收敛，先处理真正要紧的那一条。',
    hlInvestigateTitle: 'AI 根因调查',
    hlInvestigateDesc: '自动查历史数据、拓扑和变更记录，给出可复核的结论。',
    hlInspectTitle: '巡检与报告',
    hlInspectDesc: '定时巡检，报告推送到飞书群、个人私信或写成飞书文档。',
    sourceLink: '开源软件（AGPL-3.0）· 获取源码',
  },
  en: {

    language: 'Switch to Chinese',
    title: 'Sign in to RST AI Copilot for Zabbix',
    username: 'Account',
    password: 'Password',
    submit: 'Sign in',
    validation: 'Enter both account and password.',
    failed: 'Sign-in failed, try again.',
    forgot: 'Forgot password?',
    resetTitle: 'Password reset',
    resetBody1: 'This product runs on your own servers and has no email channel for resets, so a password can only be reset by a person:',
    resetBody2: '① Multi-account deployment: ask an administrator to reset it on the Users page.',
    resetBody3: '② Single-account deployment (admin only): ops changes the login password environment variable on the gateway host and restarts it; see docs/DEPLOYMENT.md.',
    resetBody4: 'Once signed in you can change your own password from the account menu.',
    themeLight: 'Switch to light theme',
    themeDark: 'Switch to dark theme',
    showPassword: 'Show password',
    hidePassword: 'Hide password',
    sideHeadline: 'An AI teammate on watch with you in Zabbix',
    sideLede: 'Read-only on your existing Zabbix: when alerts arrive it triages first, then digs for the root cause, with evidence you can check.',
    hlTriageTitle: 'Alert triage',
    hlTriageDesc: 'Alert storms collapse onto the root device, so the one that matters comes first.',
    hlInvestigateTitle: 'AI root-cause investigation',
    hlInvestigateDesc: 'Pulls history, topology and change records on its own and gives a conclusion you can verify.',
    hlInspectTitle: 'Inspections and reports',
    hlInspectDesc: 'Scheduled inspections, with reports sent to Feishu groups, personal DMs or Feishu docs.',
    sourceLink: 'Open source (AGPL-3.0) · Get the source code',
  },
}
