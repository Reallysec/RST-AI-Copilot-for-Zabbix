// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 监控项字典页。样板见 `shell.ts` 开头。 */
export type FieldDictKey =
  | 'title'
  | 'indexPlaceholder'
  | 'scan'
  | 'scanning'
  | 'errIndexRequired'
  | 'errScan'
  | 'copied'
  | 'errCopy'
  | 'stagedToQuery'
  | 'aggQuestion'
  | 'pickIndexTitle'
  | 'pickIndexDesc'
  | 'secOverview'
  | 'typeMix'
  | 'unitFields'
  | 'noUsableFields'
  | 'secTable'
  | 'gridEmpty'
  | 'cardTitle'
  | 'cardDesc'
  | 'filterByName'
  | 'clearFilter'
  | 'filterByType'
  | 'typeAll'
  | 'typeNumeric'
  | 'typeCharacter'
  | 'typeText'
  | 'typeLog'
  | 'typeOther'
  | 'countFields'
  | 'paginationInfo'
  | 'indexCount'
  | 'kpiDocs'
  | 'kpiScannedLabel'
  | 'kpiScanned'
  | 'kpiTruncated'
  | 'kpiEmptyLabel'
  | 'kpiEmpty'
  | 'kpiTopNone'
  | 'kpiTop'
  | 'colField'
  | 'colCardinality'
  | 'colSamples'
  | 'copyFieldName'
  | 'insertIntoQuery'
  | 'copySample'

export const fieldDictCopy = {
  zh: {
    title: '监控项字典',
    indexPlaceholder: '主机组名（支持 * 通配，如 Linux *）',
    scan: '扫描主机组',
    scanning: '扫描中…',
    errIndexRequired: '请填写主机组名',
    errScan: '扫描失败',
    copied: '已复制 {text}',
    errCopy: '复制失败',
    stagedToQuery: '已暂存到智能问答，打开问答页即可发送',
    aggQuestion: '查询 {field} 最近 1 小时的历史数据',
    pickIndexTitle: '先选一个主机组',
    pickIndexDesc: '从这几个开始：',
    secOverview: '扫描概览',
    typeMix: '值类型分布',
    unitFields: '监控项',
    noUsableFields: '这个主机组下没有已启用的监控项',
    secTable: '监控项表',
    gridEmpty: '没有匹配的监控项。换个关键词，或把类型筛选放开。',
    cardTitle: '监控项',
    cardDesc: '最新取值按出现的主机数倒序，点一下复制成 `key:"值"`，可以直接贴进问题里',
    filterByName: '按 key 或名称过滤',
    clearFilter: '清空过滤',
    filterByType: '按值类型筛选',
    typeAll: '类型：全部',
    typeNumeric: '数值',
    typeCharacter: '字符',
    typeText: '文本',
    typeLog: '日志',
    typeOther: '其他',
    countFields: '{shown} / {total} 个监控项',
    paginationInfo: '{from} - {to} / 共 {count} 个监控项',
    indexCount: '{n} 个主机组',
    kpiDocs: '主机',
    kpiScannedLabel: '组内共 {n} 个 key',
    kpiScanned: '扫到的监控项',
    kpiTruncated: '只列了前一批',
    kpiEmptyLabel: '扫到的 {n} 个监控项里',
    kpiEmpty: '无最新值',
    kpiTopNone: '没有可统计取值的监控项',
    kpiTop: '取值最分散的监控项',
    colField: '监控项',
    colCardinality: '不同取值数',
    colSamples: '最新取值',
    copyFieldName: '复制 key',
    insertIntoQuery: '插入到查询',
    copySample: '点击复制 {text}',
  },
  en: {
    title: 'Item dictionary',
    indexPlaceholder: 'Host group (wildcards allowed, e.g. Linux *)',
    scan: 'Scan host group',
    scanning: 'Scanning…',
    errIndexRequired: 'Enter a host group',
    errScan: 'Scan failed',
    copied: 'Copied {text}',
    errCopy: 'Could not copy',
    stagedToQuery: 'Staged for the copilot — open the chat to send it',
    aggQuestion: 'Show the history of {field} over the last hour',
    pickIndexTitle: 'Pick a host group first',
    pickIndexDesc: 'Start with one of these:',
    secOverview: 'Scan overview',
    typeMix: 'Value types',
    unitFields: 'items',
    noUsableFields: 'This host group has no enabled items',
    secTable: 'Items',
    gridEmpty: 'No item matches. Try another keyword, or widen the type filter.',
    cardTitle: 'Items',
    cardDesc: 'Latest values are ordered by how many hosts report them. Click one to copy it as `key:"value"`, ready to paste into a question.',
    filterByName: 'Filter by key or name',
    clearFilter: 'Clear filter',
    filterByType: 'Filter by value type',
    typeAll: 'Type: all',
    typeNumeric: 'numeric',
    typeCharacter: 'character',
    typeText: 'text',
    typeLog: 'log',
    typeOther: 'other',
    countFields: '{shown} / {total} {total|item|items}',
    paginationInfo: '{from} - {to} of {count} {count|item|items}',
    indexCount: '{n} {n|host group|host groups}',
    kpiDocs: 'Hosts',
    kpiScannedLabel: '{n} {n|key|keys} in the group',
    kpiScanned: 'Items scanned',
    kpiTruncated: 'First batch only',
    kpiEmptyLabel: 'of the {n} {n|item|items} scanned',
    kpiEmpty: 'No latest value',
    kpiTopNone: 'No item has values to count',
    kpiTop: 'Most varied item',
    colField: 'Item',
    colCardinality: 'Distinct values',
    colSamples: 'Latest values',
    copyFieldName: 'Copy key',
    insertIntoQuery: 'Insert into a query',
    copySample: 'Click to copy {text}',
  },
} satisfies Bundle<FieldDictKey>
