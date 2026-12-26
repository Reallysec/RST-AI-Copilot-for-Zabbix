// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/*
 * 跨页共用的部件文案：时间区间选择器、结果表、主机组选择器、查询历史抽屉、
 * 命令面板、API 调用预览、错误边界。
 *
 * 它们跟页面不是一对一的（时间选择器在四个页面上、结果表在两个），所以不跟着
 * 任何一页的文件走；但也不属于 `common.ts` —— 那里放的是「改一处该影响所有页」
 * 的词，这里是具体部件自己的说法。
 */
export type ComponentsKey =
  // 时间区间选择器
  | 'unitMinute'
  | 'unitHour'
  | 'unitDay'
  | 'recentN'
  | 'allTime'
  | 'now'
  | 'pickOnCalendar'
  | 'errPickDay'
  | 'errEndBeforeStart'
  | 'presets'
  | 'startTime'
  | 'endTime'
  | 'apply'
  // 结果表
  | 'noRows'
  | 'truncated'
  | 'timeRangeIgnored'
  | 'droppedKeys'
  | 'droppedKeysAfter'
  | 'listSep'
  | 'selectedProblems'
  | 'ackSelected'
  | 'ackCloseSelected'
  | 'cancel'
  | 'selectAllOnPage'
  | 'clickToSort'
  | 'colActions'
  | 'selectRow'
  | 'acked'
  | 'closed'
  | 'ackTitle'
  | 'ack'
  | 'closeTitle'
  | 'closeArmed'
  | 'close'
  | 'explainTitle'
  | 'explain'
  | 'investigateTitle'
  | 'investigate'
  | 'columnsCount'
  | 'filterFields'
  | 'noMatchingField'
  | 'selectAll'
  | 'restoreDefault'
  | 'prevPage'
  | 'nextPage'
  | 'collapse'
  | 'sev0'
  | 'sev1'
  | 'sev2'
  | 'sev3'
  | 'sev4'
  | 'sev5'
  // 查询历史
  | 'queryHistory'
  | 'recentLocal'
  | 'confirmClearHistory'
  | 'clearHistory'
  | 'historyEmpty'
  | 'replay'
  | 'replayTitle'
  | 'deleteEntry'
  // API 调用预览
  | 'errJsonParse'
  | 'errJsonParseDetail'
  | 'errNotObject'
  | 'editCallTitle'
  | 'edit'
  | 'copy'
  | 'copied'
  | 'save'
  | 'saveHint'
  // 主机组选择器
  | 'filterPlaceholder'
  | 'hgPlaceholder'
  | 'hgRefresh'
  | 'hgLoading'
  | 'hgNone'
  | 'hgNoMatch'
  | 'hgEmptyTitle'
  | 'hgEmptyShort'
  | 'hgHosts'
  | 'hgKind'
  | 'asWildcard'
  | 'nTargets'
  // 命令面板
  | 'newThread'
  | 'newThreadHint'
  | 'palettePlaceholder'
  | 'paletteSearchAria'
  | 'commandsAria'
  | 'noMatchingCommand'
  | 'hintMove'
  | 'hintRun'
  | 'hintClose'
  | 'nItems'
  // 图表块
  | 'chartEmpty'
  | 'donutTotalAria'
  // 会话列表 / 输入框
  | 'threadToday'
  | 'threadEarlier'
  | 'newThreadAria'
  | 'noThreads'
  | 'inProgress'
  | 'recentThreads'
  | 'deleteThreadAria'
  | 'starterOptionsTitle'
  | 'starterOptionsClose'
  | 'starterOptionsCustom'
  | 'starterMoreAngles'
  | 'starterMoreAnglesBusy'
  | 'starterMoreAnglesNone'
  | 'starterAngleJoin'
  | 'askCopilot'
  | 'stopGenerating'
  | 'send'
  // 错误边界
  | 'boundaryTitle'
  | 'boundaryBody'
  | 'retryRender'
  | 'reloadPage'
  // 首页「初始配置」
  | 'setupTitle'
  | 'setupProgress'
  | 'setupLater'
  | 'setupDone'
  | 'setupTodo'
  | 'setupOptional'
  | 'setupZabbixTitle'
  | 'setupZabbixDesc'
  | 'setupLlmTitle'
  | 'setupLlmDesc'
  | 'setupLicTitle'
  | 'setupLicDesc'
  | 'historyEmptyLabel'
  | 'dslStreamingLabel'

export const componentsCopy = {
  zh: {
    unitMinute: '分钟',
    unitHour: '小时',
    unitDay: '天',
    recentN: '近 {n} {unit}',
    allTime: '全部时间',
    now: '现在',
    pickOnCalendar: '在日历上点一天，或点两天选一段',
    errPickDay: '请先在日历上选一天',
    errEndBeforeStart: '结束时间要晚于开始时间',
    presets: '快捷',
    startTime: '开始时间',
    endTime: '结束时间',
    apply: '应用',

    noRows: '没有匹配的记录',
    truncated: '结果已截断至 {n} 条，更多记录未返回。下方的排序、分页与列统计仅基于这部分数据 —— 如需精确的 top-N，请在问题里加上筛选条件或更小的时间范围。',
    timeRangeIgnored: '该查询方法返回的是当前状态，未应用上方选择的时间范围。',
    droppedKeys: '这些监控项的值类型与其它项不同，未包含在本次历史结果中：',
    droppedKeysAfter: '。请单独查询它们。',
    listSep: '、',
    selectedProblems: '已选 {n} 条问题',
    ackSelected: '确认所选',
    ackCloseSelected: '确认并关闭所选',
    cancel: '取消',
    selectAllOnPage: '全选本页',
    clickToSort: '点击排序',
    colActions: '操作',
    selectRow: '选择此行',
    acked: '已确认',
    closed: '已关闭',
    ackTitle: '确认这条问题',
    ack: '确认',
    closeTitle: '确认并关闭这条问题（需触发器允许手动关闭）',
    closeArmed: '确认关闭?',
    close: '关闭',
    explainTitle: '用 AI 解读这条记录',
    explain: '解读',
    investigateTitle: '把这条当作故障调查',
    investigate: '调查',
    columnsCount: '列 {shown}/{total}',
    filterFields: '过滤字段…',
    noMatchingField: '无匹配字段',
    selectAll: '全选',
    restoreDefault: '恢复默认',
    prevPage: '上一页',
    nextPage: '下一页',
    collapse: '收起',
    sev0: '未分类',
    sev1: '信息',
    sev2: '警告',
    sev3: '一般严重',
    sev4: '严重',
    sev5: '灾难',

    queryHistory: '查询历史',
    recentLocal: '本机最近 {n} 条',
    confirmClearHistory: '清空所有历史？',
    clearHistory: '清空',
    historyEmpty: '历史是空的。运行一次查询后，问题、主机组和 API 调用会自动落到这里，方便你回放。',
    replay: '重放',
    replayTitle: '把这条问题填回查询页',
    deleteEntry: '删除',

    errJsonParse: 'JSON 解析失败',
    errJsonParseDetail: 'JSON 解析失败：{msg}',
    errNotObject: 'API 调用必须是 JSON 对象（不能是数组或基本类型）',
    editCallTitle: '手动编辑这段 API 调用（执行前会自动校验）',
    edit: '编辑',
    copy: '复制',
    copied: '已复制',
    save: '保存',
    saveHint: '保存后将替换当前查询语句，执行的是你修改后的版本。',

    filterPlaceholder: '过滤…',
    hgPlaceholder: '主机组名（支持 * 通配）',
    hgRefresh: '从 Zabbix 刷新',
    hgLoading: '正在拉取主机组列表…',
    hgNone: '没有可用主机组，请检查 Zabbix 连接与主机组白名单配置。',
    hgNoMatch: '没有匹配 "{q}" 的主机组',
    hgEmptyTitle: '该主机组下没有主机 / 监控项',
    hgEmptyShort: '空 · 无主机',
    hgHosts: '{n} 台主机',
    hgKind: '组',
    asWildcard: '作为通配符',
    nTargets: '{n} 个目标',

    newThread: '新建会话',
    newThreadHint: '清空并回到智能查询',
    palettePlaceholder: '跳转页面或执行操作…',
    paletteSearchAria: '命令面板搜索',
    commandsAria: '命令',
    noMatchingCommand: '没有匹配 “{q}” 的命令',
    hintMove: '移动',
    hintRun: '执行',
    hintClose: '关闭',
    nItems: '{n} 项',

    chartEmpty: '这个时间窗里没有记录',
    donutTotalAria: '{title}：共 {total}',

    threadToday: '今天',
    threadEarlier: '更早',
    newThreadAria: '新会话',
    noThreads: '还没有会话',
    inProgress: '进行中',
    recentThreads: '最近的会话',
    deleteThreadAria: '删除会话「{title}」',
    starterOptionsTitle: '{question} 可以从这几个角度看：',
    starterOptionsClose: '收起',
    starterOptionsCustom: '都不是我想问的，自己写一句…',
    starterMoreAngles: '让 AI 再想几个角度',
    starterMoreAnglesBusy: '在想…',
    starterMoreAnglesNone: '没想出新的了',
    starterAngleJoin: '',
    askCopilot: '向 Copilot 提问',
    stopGenerating: '停止生成',
    send: '发送',

    boundaryTitle: '这个页面出了点问题',
    boundaryBody: '页面在渲染时抛了异常。其他页面不受影响，可以切换导航继续使用，或重载本页。',
    retryRender: '重试渲染',
    reloadPage: '重载整页',

    setupTitle: '初始配置',
    setupProgress: '已完成 {done}/{total}',
    setupLater: '稍后',
    setupDone: '已完成',
    setupTodo: '待配置',
    setupOptional: '可选',
    setupZabbixTitle: 'Zabbix 连接',
    setupZabbixDesc: '填写 Zabbix 地址和 API token，测试通过后保存，查询、故障和分析才有数据。',
    setupLlmTitle: '大模型',
    setupLlmDesc: '添加一个大模型（地址、key、模型），AI 分析和问答才能用。',
    setupLicTitle: '产品激活',
    setupLicDesc: '导入 license 解锁企业版；不导入就是社区版。',
    historyEmptyLabel: '空',
    dslStreamingLabel: '生成中',
  },
  en: {
    unitMinute: 'min',
    unitHour: 'h',
    unitDay: 'd',
    recentN: 'Last {n}{unit}',
    allTime: 'All time',
    now: 'now',
    pickOnCalendar: 'Click a day, or two days for a range',
    errPickDay: 'Pick a day on the calendar first',
    errEndBeforeStart: 'The end has to be after the start',
    presets: 'Presets',
    startTime: 'Start',
    endTime: 'End',
    apply: 'Apply',

    noRows: 'No matching records',
    truncated:
      'Results were cut off at {n} {n|row|rows}; the rest were not returned. Sorting, paging and column counts below cover only these rows — for an exact top-N, add a filter to the question or narrow the time range.',
    timeRangeIgnored: 'This query method returns the current state; the time range selected above was not applied.',
    droppedKeys: 'These items have a different value type from the rest and were left out of this history result: ',
    droppedKeysAfter: '. Query them separately.',
    listSep: ', ',
    selectedProblems: '{n} {n|problem|problems} selected',
    ackSelected: 'Acknowledge selected',
    ackCloseSelected: 'Acknowledge and close selected',
    cancel: 'Cancel',
    selectAllOnPage: 'Select every row on this page',
    clickToSort: 'Click to sort',
    colActions: 'Actions',
    selectRow: 'Select this row',
    acked: 'Acknowledged',
    closed: 'Closed',
    ackTitle: 'Acknowledge this problem',
    ack: 'Ack',
    closeTitle: 'Acknowledge and close this problem (the trigger must allow manual close)',
    closeArmed: 'Close it?',
    close: 'Close',
    explainTitle: 'Explain this record with AI',
    explain: 'Explain',
    investigateTitle: 'Investigate this as a problem',
    investigate: 'Investigate',
    columnsCount: 'Columns {shown}/{total}',
    filterFields: 'Filter fields…',
    noMatchingField: 'No field matches',
    selectAll: 'Select all',
    restoreDefault: 'Restore defaults',
    prevPage: 'Previous page',
    nextPage: 'Next page',
    collapse: 'Collapse',
    sev0: 'Not classified',
    sev1: 'Information',
    sev2: 'Warning',
    sev3: 'Average',
    sev4: 'High',
    sev5: 'Disaster',

    queryHistory: 'Query history',
    recentLocal: 'Last {n} on this machine',
    confirmClearHistory: 'Clear the whole history?',
    clearHistory: 'Clear',
    historyEmpty: 'The history is empty. Run a query and its question, host group and API call land here for replay.',
    replay: 'Replay',
    replayTitle: 'Put this question back in the query box',
    deleteEntry: 'Delete',

    errJsonParse: 'The JSON does not parse',
    errJsonParseDetail: 'The JSON does not parse: {msg}',
    errNotObject: 'The API call has to be a JSON object (not an array or a primitive)',
    editCallTitle: 'Edit this API call by hand (it is validated before it runs)',
    edit: 'Edit',
    copy: 'Copy',
    copied: 'Copied',
    save: 'Save',
    saveHint: 'Saving replaces the current query; your edited version is what runs.',

    filterPlaceholder: 'Filter…',
    hgPlaceholder: 'Host group name (* wildcards allowed)',
    hgRefresh: 'Refresh from Zabbix',
    hgLoading: 'Fetching the host group list…',
    hgNone: 'No host group available. Check the Zabbix connection and the host-group whitelist.',
    hgNoMatch: 'No host group matches "{q}"',
    hgEmptyTitle: 'This host group has no hosts / items',
    hgEmptyShort: 'empty · no hosts',
    hgHosts: '{n} {n|host|hosts}',
    hgKind: 'GRP',
    asWildcard: 'as a wildcard',
    nTargets: '{n} {n|target|targets}',

    newThread: 'New conversation',
    newThreadHint: 'Clear and go back to Ask',
    palettePlaceholder: 'Go to a page or run an action…',
    paletteSearchAria: 'Command palette search',
    commandsAria: 'Commands',
    noMatchingCommand: 'No command matches "{q}"',
    hintMove: 'move',
    hintRun: 'run',
    hintClose: 'close',
    nItems: '{n} {n|item|items}',

    chartEmpty: 'Nothing in this window',
    donutTotalAria: '{title}: {total} total',

    threadToday: 'Today',
    threadEarlier: 'Earlier',
    newThreadAria: 'New conversation',
    noThreads: 'No conversations yet',
    inProgress: 'In progress',
    recentThreads: 'Recent conversations',
    deleteThreadAria: 'Delete conversation “{title}”',
    starterOptionsTitle: '{question} A few ways to look at it:',
    starterOptionsClose: 'Close',
    starterOptionsCustom: 'None of these. Let me write my own…',
    starterMoreAngles: 'Ask AI for a few more angles',
    starterMoreAnglesBusy: 'Thinking…',
    starterMoreAnglesNone: 'Nothing new came up',
    starterAngleJoin: ' ',
    askCopilot: 'Ask the copilot',
    stopGenerating: 'Stop',
    send: 'Send',

    boundaryTitle: 'This page hit a problem',
    boundaryBody:
      'The page threw while rendering. Other pages are unaffected — navigate away and keep working, or reload this one.',
    retryRender: 'Render again',
    reloadPage: 'Reload the page',

    setupTitle: 'Initial setup',
    setupProgress: '{done} of {total} done',
    setupLater: 'Later',
    setupDone: 'Done',
    setupTodo: 'To do',
    setupOptional: 'Optional',
    setupZabbixTitle: 'Zabbix connection',
    setupZabbixDesc: 'Enter the Zabbix URL and API token, test, and save; queries, problems and analysis need it.',
    setupLlmTitle: 'Model',
    setupLlmDesc: 'Add a language model (endpoint, key, model) to use AI analysis and chat.',
    setupLicTitle: 'License',
    setupLicDesc: 'Import a license to unlock Enterprise; without one it runs as Community.',
    historyEmptyLabel: 'EMPTY',
    dslStreamingLabel: 'STREAMING',
  },
} satisfies Bundle<ComponentsKey>
