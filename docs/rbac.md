# 权限模型（RBAC）设计（2026-10-06）

## 1. 参考的成熟产品

| 产品 | 模型 | 借鉴点 |
|---|---|---|
| **Zabbix 7.0**（本产品的宿主） | 用户类型 User / Admin / Super admin；User role 按「UI 元素 + API 方法 + 动作」细分；数据范围由用户组的主机组权限（读/读写/拒绝）决定 | 动作级权限的划分，比如确认问题、关闭问题、执行脚本、编辑维护、管理 SLA 各自单独授权；**「功能权限」和「数据范围」分成两个维度** |
| **Grafana** | Viewer / Editor / Admin，另有 Server Admin | 三档基础角色，大多数客户用这三档就够 |
| **Datadog** | Read Only / Standard / Admin 三个托管角色，可再自定义角色 | 前端按后端下发的权限列表控制界面，后端是唯一来源 |
| **PagerDuty** | Observer / Responder / Manager / Admin / Owner | 「响应者」可以确认和处理事件，但不能改配置 |
| **Elastic / Kibana**（Elastic 版） | 按功能授权（all / read） | 本产品沿用 Elastic 版的 admin / analyst / viewer 三档 |
| **等保 2.0（国内政企客户）** | 三员分立：系统管理员、安全管理员、审计管理员 | 审计要由独立角色查看，系统管理员不能删改审计 |

**结论**
1. 基础角色定三档：查看者、分析员、管理员。
2. 增加一个可选的「审计员」，满足国内三员分立的要求。
3. 功能权限和数据范围分开：数据范围沿用主机组白名单。
4. 后端维护唯一的权限表，`/api/me` 把当前用户的权限列表下发给前端。
5. 对 Zabbix 有写入的动作（维护、远程脚本、确认问题）可以由管理员按角色关闭。

## 2. 角色

| 角色 | 对标 | 定位 |
|---|---|---|
| `viewer` 查看者 | Grafana Viewer / PagerDuty Observer | 值班旁观、领导查看：只读 |
| `analyst` 分析员 | PagerDuty Responder / Grafana Editor | 网络运维工程师：查询、排障、处置 |
| `admin` 管理员 | Zabbix Super admin / Grafana Admin | 系统配置、用户、许可证 |
| `auditor` 审计员（可选） | 等保「审计管理员」 | 只能看审计日志和导出，看不到业务配置 |

开启三员分立（`RST_SEPARATION_OF_DUTIES=1`）时，审计日志只有审计员能看，管理员看不到。默认关闭，此时管理员可以看审计。

## 3. 权限矩阵

| 权限 key | 操作 | viewer | analyst | admin | auditor |
|---|---|:-:|:-:|:-:|:-:|
| `view` | 查询、浏览所有业务页面、导出 CSV | ✓ | ✓ | ✓ | ✗ |
| `conversation.own` | 删除自己的对话 | ✓ | ✓ | ✓ | ✗ |
| `ai.use` | 调查、告警收敛、解释、问题拆解、监控配置助手 | ✓¹ | ✓ | ✓ | ✗ |
| `problem.ack` | 确认 / 关闭 Zabbix 问题 | ✗ | ✓² | ✓ | ✗ |
| `notify.push` | 推送调查结论、升级值班、报告推飞书 | ✗ | ✓ | ✓ | ✗ |
| `trigger.create` | 在 Zabbix 创建触发器 | ✗ | ✓² | ✓ | ✗ |
| `maintenance.apply` | 创建维护窗口、取消本产品创建的维护窗口 | ✗ | ✓² | ✓ | ✗ |
| `script.execute` | 远程 ping / traceroute | ✗ | ✓² | ✓ | ✗ |
| `job.run` | 手动跑基线和巡检 | ✗ | ✓ | ✓ | ✗ |
| `library.write` | 团队触发器库、常用查询（读是 `view`） | ✗ | ✓ | ✓ | ✗ |
| `kb.manage` | 知识库上传、删除 | ✗ | ✗ | ✓ | ✗ |
| `config.manage` | 设置、Zabbix 连接、巡检配置、通知渠道、AI 与 Embedding、在线更新、内容包 | ✗ | ✗ | ✓ | ✗ |
| `user.manage` | 用户与角色 | ✗ | ✗ | ✓ | ✗ |
| `license.manage` | 许可证 | ✗ | ✗ | ✓ | ✗ |
| `audit.view` | 审计日志查看与导出 | ✗ | ✗ | ✓³ | ✓ |

¹ 查看者能用只读的 AI 分析（与 Elastic 版一致），但要计入限流。如需关闭，管理员可以把 `ai.use` 从 viewer 里拿掉。
² 写入 Zabbix 的动作，参考 Zabbix User role 的做法，管理员可以在设置里按角色关闭（配置项 `role_overrides`，只允许**收紧**，不允许放宽）。
³ 开启三员分立时，管理员不能查看审计。

## 4. 数据范围（与角色正交）

- 当前做法：全局主机组白名单 `RST_INDEX_WHITELIST`，所有角色都受它约束。读接口超出范围返回 404，不暴露对象是否存在。
- 第二步（待定）：参照 Zabbix 用户组的主机组权限，按 SSO 组或本地用户配置各自可见的主机组。需要时另行立项。

## 5. 实现约定

- 后端在 `permissions.py` 维护唯一的权限表（角色 → 权限集合），路由统一用 `require(perm)`，替换零散的 `is_admin`、`require_operator` 和只读中间件里的特判。
- `/api/me` 返回 `permissions: string[]`。前端的 `useCan(perm)` 只读这个列表，不在前端再写一份角色逻辑。
- 所有写入 Zabbix 的动作都进审计，记录操作人、角色、对象和结果。
- SSO 组映射扩展为 `RST_RBAC_{ADMIN,ANALYST,AUDITOR}_GROUPS`。
