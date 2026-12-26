// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 维护窗口页（/maintenance）：自然语言 → 维护草稿 → 人工确认 → 创建；进行中/即将开始列表。 */
export type MaintenanceKey =
  | 'title'
  | 'refresh'
  | 'secDraft'
  | 'cardDraftTitle'
  | 'fieldIndex'
  | 'fieldIndexPlaceholder'
  | 'fieldRequest'
  | 'requestPlaceholder'
  | 'examples'
  | 'ex1'
  | 'ex2'
  | 'ex3'
  | 'draft'
  | 'drafting'
  | 'errIndexRequired'
  | 'errRequestRequired'
  | 'operatorOnly'
  | 'secPreview'
  | 'previewTitle'
  | 'notConfirmable'
  | 'pvWindow'
  | 'pvDuration'
  | 'pvRecurrence'
  | 'rec_once'
  | 'rec_daily'
  | 'rec_weekly'
  | 'everyN'
  | 'pvUntil'
  | 'pvCollect'
  | 'collectYes'
  | 'collectNo'
  | 'pvHosts'
  | 'pvGroups'
  | 'pvTags'
  | 'none'
  | 'expiresIn'
  | 'expired'
  | 'apply'
  | 'applying'
  | 'discard'
  | 'confirmNoData'
  | 'okApplied'
  | 'errApply'
  | 'secList'
  | 'listTitle'
  | 'listDesc'
  | 'colName'
  | 'colStatus'
  | 'colWindow'
  | 'colTargets'
  | 'colCollect'
  | 'colActions'
  | 'cancel'
  | 'cancelTitle'
  | 'cancelBody'
  | 'cancelOk'
  | 'cancelling'
  | 'okCancelled'
  | 'keep'
  | 'stActive'
  | 'stUpcoming'
  | 'listEmptyTitle'
  | 'listEmptyDesc'
  | 'listScopeHint'
  | 'retry'
  | 'listPickGroupTitle'
  | 'listPickGroupDesc'

export const maintenanceCopy = {
  zh: {
    title: '维护窗口',
    refresh: '刷新',
    secDraft: '起草维护',
    cardDraftTitle: '描述维护需求',
    fieldIndex: '主机组',
    fieldIndexPlaceholder: '主机组名，如 Network devices',
    fieldRequest: '维护需求',
    requestPlaceholder: '例如：今晚 23:00 到明早 2:00 核心交换机 core-sw-01 和 core-sw-02 升级固件，期间不采集数据',
    examples: '示例',
    ex1: '今晚 23:00 起维护 core-sw-01 两小时，继续采集数据',
    ex2: '每周日凌晨 2 点整个主机组维护 1 小时，持续到年底',
    ex3: '明天 9 点到 12 点机房 B 的所有设备割接，只屏蔽标签 service=uplink 的问题',
    draft: '生成预览',
    drafting: '生成中…',
    errIndexRequired: '请填写主机组',
    errRequestRequired: '请描述维护需求',
    operatorOnly: '创建维护需要 admin 或 analyst 角色；当前账号只能查看列表。',
    secPreview: '维护预览',
    previewTitle: '将创建的维护',
    notConfirmable: '没有可解析的设备或主机组，不能创建。请把设备名或主机组写清楚后重新生成。',
    pvWindow: '时间',
    pvDuration: '时长',
    pvRecurrence: '重复',
    rec_once: '一次性',
    rec_daily: '每天',
    rec_weekly: '每周',
    everyN: '每 {n} 个周期',
    pvUntil: '有效期至',
    pvCollect: '数据采集',
    collectYes: '继续采集',
    collectNo: '不采集',
    pvHosts: '设备（{n}）',
    pvGroups: '主机组（{n}）',
    pvTags: '只屏蔽这些问题标签',
    none: '无',
    expiresIn: '预览 {s} 秒后失效',
    expired: '预览已失效，请重新生成',
    apply: '确认创建',
    applying: '创建中…',
    discard: '放弃',
    confirmNoData: '维护期间不采集数据，图表会出现空洞。',
    okApplied: '维护已创建',
    errApply: '创建失败',
    secList: '进行中与即将开始',
    listTitle: '进行中与即将开始的维护',
    listDesc: '{n} 个维护',
    colName: '名称',
    colStatus: '状态',
    colWindow: '有效期',
    colTargets: '对象',
    colCollect: '数据',
    colActions: '操作',
    cancel: '取消维护',
    cancelTitle: '取消这个维护窗口？',
    cancelBody: '将从 Zabbix 删除维护「{name}」（{start} → {end}），涉及的主机会立即恢复正常告警。此操作无法撤销。',
    cancelOk: '取消维护',
    cancelling: '正在取消…',
    okCancelled: '维护已取消',
    keep: '保留',
    stActive: '进行中',
    stUpcoming: '即将开始',
    listEmptyTitle: '没有进行中或即将开始的维护',
    listEmptyDesc: '在上面描述维护需求即可起草一个。',
    listScopeHint: '只显示上面主机组的维护；清空主机组可查看全部。',
    retry: '重试',
    listPickGroupTitle: '先选一个主机组',
    listPickGroupDesc: '已启用主机组白名单，维护窗口要按主机组查看，选择主机组后显示。',
  },
  en: {
    title: 'Maintenance',
    refresh: 'Refresh',
    secDraft: 'Draft maintenance',
    cardDraftTitle: 'Describe the maintenance',
    fieldIndex: 'Host group',
    fieldIndexPlaceholder: 'Host group name, e.g. Network devices',
    fieldRequest: 'Request',
    requestPlaceholder: 'e.g. firmware upgrade on core-sw-01 and core-sw-02 tonight 23:00 to 02:00, stop data collection meanwhile',
    examples: 'Examples',
    ex1: 'Maintain core-sw-01 for two hours from 23:00 tonight, keep collecting data',
    ex2: 'Whole host group every Sunday at 02:00 for one hour until the end of the year',
    ex3: 'All devices in room B tomorrow 09:00–12:00, only suppress problems tagged service=uplink',
    draft: 'Preview',
    drafting: 'Drafting…',
    errIndexRequired: 'Enter a host group',
    errRequestRequired: 'Describe the maintenance',
    operatorOnly: 'Creating maintenance needs the admin or analyst role; this account can only view the list.',
    secPreview: 'Maintenance preview',
    previewTitle: 'Maintenance to create',
    notConfirmable: 'No device or host group could be resolved, so this cannot be created. Name them clearly and preview again.',
    pvWindow: 'Window',
    pvDuration: 'Duration',
    pvRecurrence: 'Repeats',
    rec_once: 'Once',
    rec_daily: 'Daily',
    rec_weekly: 'Weekly',
    everyN: 'every {n} {n|period|periods}',
    pvUntil: 'Active until',
    pvCollect: 'Data collection',
    collectYes: 'Continues',
    collectNo: 'Stopped',
    pvHosts: 'Devices ({n})',
    pvGroups: 'Host groups ({n})',
    pvTags: 'Only suppress problems tagged',
    none: 'None',
    expiresIn: 'Preview expires in {s}s',
    expired: 'The preview has expired. Generate it again',
    apply: 'Create',
    applying: 'Creating…',
    discard: 'Discard',
    confirmNoData: 'Data is not collected during the window, so graphs will have gaps.',
    okApplied: 'Maintenance created',
    errApply: 'Create failed',
    secList: 'Active and upcoming',
    listTitle: 'Active and upcoming maintenance',
    listDesc: '{n} maintenance periods',
    colName: 'Name',
    colStatus: 'Status',
    colWindow: 'Active period',
    colTargets: 'Targets',
    colCollect: 'Data',
    colActions: 'Actions',
    cancel: 'Cancel maintenance',
    cancelTitle: 'Cancel this maintenance window?',
    cancelBody: 'Maintenance "{name}" ({start} → {end}) will be deleted from Zabbix and its hosts alert normally again right away. This cannot be undone.',
    cancelOk: 'Cancel maintenance',
    cancelling: 'Cancelling…',
    okCancelled: 'Maintenance cancelled',
    keep: 'Keep',
    stActive: 'Active',
    stUpcoming: 'Upcoming',
    listEmptyTitle: 'No active or upcoming maintenance',
    listEmptyDesc: 'Describe one above to draft it.',
    listScopeHint: 'Showing maintenance for the host group above; clear it to see all.',
    retry: 'Retry',
    listPickGroupTitle: 'Choose a host group first',
    listPickGroupDesc: 'A host-group whitelist is active, so maintenance windows are listed per host group. Choose one to see them.',
  },
} satisfies Bundle<MaintenanceKey>
