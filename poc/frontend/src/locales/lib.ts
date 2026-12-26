// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/*
 * `src/lib/*` 里那些会直接显示给人看的字符串：Zabbix / 网关报错的人话解释、
 * admin token 的输入提示、审计筛选的校验。
 *
 * 它们不属于任何一个页面 —— 同一句报错解释在智能查询、批量分诊、故障调查
 * 三处都会冒出来。
 */
export type LibKey =
  // 杂项：通用失败/保存提示
  | 'loadFailed'
  | 'settingsSavedReloaded'
  // errorHelp：Zabbix / 网关报错的人话解释
  | 'errReadOnly'
  | 'errMethodParams'
  | 'errInvalidParams'
  | 'errPermission'
  | 'errSession'
  | 'errHostGroup'
  | 'errCallShape'
  | 'errRateLimited'
  | 'errTimeout'
  | 'errLicense'
  | 'errUnreachable'
  // api：admin token 提示
  | 'adminTokenPrompt'
  // auditFilters
  | 'afNeedOneBound'
  | 'afStartAfterEnd'
  | 'streamEndedEarly'

export const libCopy = {
  zh: {
    loadFailed: '读取失败',
    settingsSavedReloaded: '已保存 · 模块已自动重载',

    errReadOnly: '只读校验未通过（可能生成了写操作或非 *.get 方法）。本产品只允许只读查询。',
    errMethodParams: '方法与参数不匹配（常见：problem.get 不支持 selectHosts，应改用 event.get）。可让 AI 带着报错重修。',
    errInvalidParams: '调用参数或方法名不合法（常见：output / select 字段非法、参数名拼错）。可让 AI 带着报错重修。',
    errPermission: '权限不足：该 API token 无权访问所引用的主机 / 对象。检查 token 的权限范围。',
    errSession: 'Zabbix 会话过期。网关会自动重登重试；若持续失败，检查「设置」里的 Zabbix 连接配置。',
    errHostGroup: '主机组 / 主机范围问题。确认主机组名拼写正确、组下确有主机。',
    errCallShape: '生成的调用结构有误（缺 method、params 类型不对或嵌套过深）。可让 AI 带着报错重修。',
    errRateLimited: '触发限流或配额上限。稍后重试，或在「产品激活」页查看 / 提升配额。',
    errTimeout: '请求超时。可能是 Zabbix 负载高或查询太重，缩小时间窗 / 范围后重试。',
    errLicense: '许可问题。去「产品激活」页检查授权状态。',
    errUnreachable: '网关或后端不可达。确认服务在运行、网络可达后重试。',

    adminTokenPrompt:
      '管理操作需要 RST_ADMIN_TOKEN。\n\n请粘贴 token（部署机器的 .env 文件里 RST_ADMIN_TOKEN= 那一行）。\nToken 只留在这个标签页的内存里，本次会话内的 admin 操作会自动复用；刷新页面要重输一次。',

    afNeedOneBound: '自定义时间范围：请至少填写开始或结束时间。',
    afStartAfterEnd: '自定义时间范围：开始时间不能晚于结束时间。',
    streamEndedEarly: '连接中断：服务端没有返回结果就结束了，请重试。',
  },
  en: {
    loadFailed: 'Could not load',
    settingsSavedReloaded: 'Saved · the module reloaded itself',

    errReadOnly:
      'The read-only check failed (a write operation or a method other than *.get was generated). This product only allows read-only queries.',
    errMethodParams:
      'The method and its parameters do not match (often: problem.get has no selectHosts; use event.get). You can let the AI repair it with the error.',
    errInvalidParams:
      'Invalid parameters or method name (often: an invalid output / select field, or a misspelled parameter). You can let the AI repair it with the error.',
    errPermission: 'Permission denied: the API token cannot access the referenced hosts / objects. Check the token’s scope.',
    errSession: 'The Zabbix session expired. The gateway signs in again and retries; if it keeps failing, check the Zabbix connection under Settings.',
    errHostGroup: 'A host group / host scope problem. Check that the host group name is spelled right and the group has hosts.',
    errCallShape:
      'The generated call is malformed (missing method, wrong params type, or nested too deep). You can let the AI repair it with the error.',
    errRateLimited: 'A rate limit or quota was hit. Retry shortly, or check / raise the quota on the License page.',
    errTimeout: 'The request timed out. Zabbix may be under load or the query is heavy — narrow the time window / scope and retry.',
    errLicense: 'A license problem. Check the activation status on the License page.',
    errUnreachable: 'The gateway or backend is unreachable. Make sure it is running and reachable, then retry.',

    adminTokenPrompt:
      'Administrative actions need RST_ADMIN_TOKEN.\n\nPaste the token (the RST_ADMIN_TOKEN= line in the .env on the deployment host).\nIt is held in this tab’s memory only and reused for the rest of the session; a page reload asks again.',

    afNeedOneBound: 'Custom range: fill in at least a start or an end.',
    afStartAfterEnd: 'Custom range: the start cannot be later than the end.',
    streamEndedEarly: 'The connection ended before the server returned a result. Please retry.',
  },
} satisfies Bundle<LibKey>
