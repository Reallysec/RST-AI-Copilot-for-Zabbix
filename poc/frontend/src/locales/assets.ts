// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 设备台账页（/asset-identity）。只有资产，没有身份。 */
export type AssetsKey =
  | 'title'
  | 'secCoverage'
  | 'kpiCoverage'
  | 'coverageDetail'
  | 'coverageNoHosts'
  | 'kpiAssets'
  | 'kpiAssetsLabel'
  | 'kpiCsvOnly'
  | 'kpiCsvOnlyLabel'
  | 'kpiInventory'
  | 'kpiInventoryLabel'
  | 'secFilter'
  | 'searchPlaceholder'
  | 'searchAria'
  | 'countMatched'
  | 'countTotal'
  | 'secList'
  | 'errLoad'
  | 'emptyTitle'
  | 'emptyDesc'
  | 'emptyFilteredTitle'
  | 'emptyFilteredDesc'
  | 'colName'
  | 'colHostIp'
  | 'colDevice'
  | 'colLocation'
  | 'colCriticality'
  | 'colOwner'
  | 'colSource'
  | 'srcZabbix'
  | 'srcBoth'
  | 'srcCsv'
  | 'srcCsvHint'
  | 'loadMore'
  | 'secImport'
  | 'csvTitle'
  | 'csvDesc'
  | 'csvSources'
  | 'csvAvailable'
  | 'csvUnavailable'
  | 'csvLabel'
  | 'csvColumns'
  | 'csvDownloadSample'
  | 'csvUpload'
  | 'csvReplace'
  | 'csvReplaceHint'
  | 'csvConfirmReplace'
  | 'csvImported'
  | 'csvErrImport'
  | 'csvSample'
  | 'zabbixError'

export const assetsCopy = {
  zh: {
    title: '设备台账',
    secCoverage: '台账覆盖率',
    kpiCoverage: 'CSV 关联率',
    coverageDetail: 'Zabbix 设备 {hosts} 台，其中 {withCsv} 台关联到 CSV 行',
    coverageNoHosts: '还没有读到 Zabbix 设备',
    kpiAssets: '台账条目',
    kpiAssetsLabel: 'Zabbix {zabbix} 台 · CSV {csv} 行',
    kpiCsvOnly: '仅在 CSV 中',
    kpiCsvOnlyLabel: '通常是没加进 Zabbix 的设备',
    kpiInventory: '厂商/型号齐全',
    kpiInventoryLabel: '来自资产清单或 sysDescr',
    secFilter: '筛选',
    searchPlaceholder: '按名称、IP、厂商、型号、负责人搜索',
    searchAria: '搜索台账',
    countMatched: '匹配 {n} 条',
    countTotal: '共 {n} 条',
    secList: '台账列表',
    errLoad: '加载台账失败',
    emptyTitle: '台账是空的',
    emptyDesc: 'Zabbix 里还没有主机，也没有导入过 CSV。',
    emptyFilteredTitle: '没有匹配的设备',
    emptyFilteredDesc: '换个关键词试试；多个词之间是「并且」。',
    colName: '名称',
    colHostIp: '主机名 / IP',
    colDevice: '厂商 / 型号 / 版本',
    colLocation: '位置',
    colCriticality: '重要性',
    colOwner: '负责人 / 部门',
    colSource: '来源',
    srcZabbix: 'Zabbix',
    srcBoth: 'Zabbix + CSV',
    srcCsv: '仅 CSV',
    srcCsvHint: 'CSV 里有、Zabbix 里找不到的设备',
    loadMore: '加载更多（还有 {n} 条）',
    secImport: '导入 CSV',
    csvTitle: '从 CSV 补充台账',
    csvDesc: 'Zabbix 是「有哪些设备」的事实来源；CSV 补 Zabbix 不知道的：重要性、负责人、部门。按主机名（不分大小写，FQDN 或短名）或 IP 关联。',
    csvSources: '数据源',
    csvAvailable: '可用',
    csvUnavailable: '不可用',
    csvLabel: '设备 CSV',
    csvColumns: '列：{cols}',
    csvDownloadSample: '下载样例',
    csvUpload: '上传 CSV',
    csvReplace: '替换已有行',
    csvReplaceHint: '不勾选时按主机名 + IP 覆盖同一设备。',
    csvConfirmReplace: '先清空之前导入的所有行，再导入 {file}。清空的行无法恢复。',
    csvImported: '已导入 {n} 行',
    csvErrImport: '导入失败',
    csvSample: 'core-sw-01,core-sw-01.example.com,10.0.0.1,critical,核心交换,张三,网络部,Cisco,C9500-48Y4C,FXS2233Q1AB,机房 A-03\nbranch-rt-02,,10.20.0.1,high,分支路由,李四,网络部,Huawei,AR6280,,上海分部',
    zabbixError: '读取 Zabbix 主机失败：{error}。下面只显示 CSV 中的行。',
  },
  en: {
    title: 'Device inventory',
    secCoverage: 'Inventory coverage',
    kpiCoverage: 'CSV match rate',
    coverageDetail: '{withCsv} of {hosts} Zabbix devices matched a CSV row',
    coverageNoHosts: 'No Zabbix devices read yet',
    kpiAssets: 'Inventory entries',
    kpiAssetsLabel: '{zabbix} from Zabbix · {csv} CSV rows',
    kpiCsvOnly: 'CSV only',
    kpiCsvOnlyLabel: 'Usually devices nobody added to Zabbix',
    kpiInventory: 'Vendor/model known',
    kpiInventoryLabel: 'From inventory or sysDescr',
    secFilter: 'Filter',
    searchPlaceholder: 'Search name, IP, vendor, model, owner',
    searchAria: 'Search the inventory',
    countMatched: '{n} matched',
    countTotal: '{n} total',
    secList: 'Inventory',
    errLoad: 'Could not load the inventory',
    emptyTitle: 'The inventory is empty',
    emptyDesc: 'Zabbix has no hosts yet and no CSV has been imported.',
    emptyFilteredTitle: 'No matching devices',
    emptyFilteredDesc: 'Try other words; multiple words must all match.',
    colName: 'Name',
    colHostIp: 'Host / IP',
    colDevice: 'Vendor / model / version',
    colLocation: 'Location',
    colCriticality: 'Criticality',
    colOwner: 'Owner / department',
    colSource: 'Source',
    srcZabbix: 'Zabbix',
    srcBoth: 'Zabbix + CSV',
    srcCsv: 'CSV only',
    srcCsvHint: 'In the CSV but not found in Zabbix',
    loadMore: 'Load more ({n} left)',
    secImport: 'Import CSV',
    csvTitle: 'Enrich the inventory from CSV',
    csvDesc: 'Zabbix is the source of truth for which devices exist; the CSV adds what Zabbix doesn’t know: criticality, owner, department. Rows match on host name (case-insensitive, FQDN or short name) or IP.',
    csvSources: 'Sources',
    csvAvailable: 'available',
    csvUnavailable: 'unavailable',
    csvLabel: 'Device CSV',
    csvColumns: 'Columns: {cols}',
    csvDownloadSample: 'Download sample',
    csvUpload: 'Upload CSV',
    csvReplace: 'Replace existing rows',
    csvReplaceHint: 'Unchecked, rows for the same host + IP are overwritten.',
    csvConfirmReplace: 'Every previously imported row is cleared before {file} is imported. Cleared rows cannot be recovered.',
    csvImported: 'Imported {n} {n|row|rows}',
    csvErrImport: 'Import failed',
    csvSample: 'core-sw-01,core-sw-01.example.com,10.0.0.1,critical,core switch,Alice,Network,Cisco,C9500-48Y4C,FXS2233Q1AB,DC A-03\nbranch-rt-02,,10.20.0.1,high,branch router,Bob,Network,Huawei,AR6280,,Shanghai branch',
    zabbixError: 'Could not read Zabbix hosts: {error}. Only CSV rows are shown below.',
  },
} satisfies Bundle<AssetsKey>
