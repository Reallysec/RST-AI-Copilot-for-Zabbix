# RST AI Copilot for Zabbix — 安全模型（v1.0.x）

写给客户安全官 / 等保审查 / 合规团队。如实陈述当前能力边界,不藏不夸。

## 1. 架构与数据流

```
用户浏览器
   │  HTTPS（443）
   ▼
Caddy 反向代理            ← TLS 终结（登录由网关自带的账号体系完成）
   │  HTTP（内部网络）+ 注入 X-RST-Gateway-Token
   ▼
AI 网关（FastAPI）
   ┌──────────────────────────────────────┐
   │ ③ 共享密钥校验   ④ 主机组白名单        │
   │ ⑤ 字段脱敏（进 LLM 前）  ⑥ License 门控 │
   │ ⑦ 只读 API 校验  ⑧ 速率限制            │
   └──────────────┬───────────────┬────────┘
                  │ HTTPS         │ JSON-RPC(只读)
                  ▼               ▼
            大模型端点        客户 Zabbix
        （火山方舟 / 自建）   problem/event/item/history/trigger.get …
   │
   └─ 审计写本地 SQLite(gateway_state 卷 /app/state/audit.db)
```

企业版许可证在线激活后,网关另与 `license.reallysec.com`(HTTPS)通信:激活 + 每日心跳。
更新检查默认只访问 GitHub,可关闭。全部出站见 §6。
**审计不写客户 Zabbix** —— 落网关自己的卷。

## 2. 安全控制清单（✅ 已实现 / ⚠️ 部分 / ❌ 未实现）

| 控制项 | 状态 | 说明 |
|---|---|---|
| 传输加密 TLS/HTTPS | ✅ | Caddy 终结 TLS;内网到网关为 HTTP |
| 用户登录认证 | ✅ | 网关自带账号密码登录(PBKDF2-SHA256 哈希,会话 cookie);或企业 SSO |
| 共享密钥(浏览器→网关 API) | ✅ | Caddy 注入 `X-RST-Gateway-Token` |
| 主机组白名单 | ✅ | `RST_INDEX_WHITELIST`,非白名单主机组 403 |
| 审计日志 | ✅ | 本地 SQLite(`/app/state/audit.db`):动作/目标/用户/时间/耗时/成败 |
| 审计多路转发 | ✅ | 可选 syslog(RFC 5424)/ webhook,送客户 SIEM |
| 字段脱敏(3 档) | ✅ | cloud / private / airgapped,进 LLM 前过滤 |
| 只读 API 校验 | ✅ | 仅放行 `*.get` 白名单;触发器创建强制 `status=disabled` |
| 速率限制 | ✅ | 进程内 token-bucket,按来源 IP |
| License 在线门控 | ✅ | 见 §3 |
| License 模块代码混淆 | ✅ | 强制模块编译为原生 .so,见 §3.1 |
| 监控指标 | ✅ | Prometheus `/metrics`(错误率/延迟/license 状态) |
| 数据备份方案 | ✅ | 单卷备份,见 `docs/BACKUP.md` |
| 企业 SSO(OIDC / SAML / LDAP) | ✅ | oauth2-proxy forward-auth(`docker-compose.sso.yml`):OIDC 直连、AD/LDAP 用户联邦、SAML 2.0 身份代理(自带 Keycloak 演示),见 `docs/SSO.md`。Basic Auth 仍是默认形态 |
| RBAC 用户角色 | ⚠️ | 管理员组 RBAC 已实现:`RST_RBAC_ADMIN_GROUPS` 列出的 IdP 组,其 SSO 用户放行管理端点(仅 SSO 启用时)。按功能/主机组的细粒度 RBAC 为后续 |
| Prompt injection 防护 | ⚠️ | 不可信数据(告警/事件)进 LLM 前每请求随机标记围栏 + 提示内声明"数据区指令不可执行";输出做 schema 校验。非绝对防护 |
| 国密 SM3 / SM4 | ❌ | 暂无规划 |

## 2.1 管理员鉴权模型(必读)

"谁是管理员"按部署形态自动判定,**不要求人类把 `RST_ADMIN_TOKEN` 粘进 UI**:

| 部署形态 | 管理员判定 | 管理操作(改 LLM provider / settings)体验 |
|---|---|---|
| **账号密码登录(标准部署)** | 角色为 admin 的账号 = 管理员 | 管理员点保存成功;其他角色按权限表 403 |
| **SSO(OIDC / SAML / LDAP)** | 只有 IdP 组属于 `RST_RBAC_ADMIN_GROUPS` 的用户 = 管理员 | 管理员点保存成功;普通用户 403 "您不在管理员组" |
| **Demo / dev(无任何认证)** | **所有请求都是管理员** —— 整个 gateway 本就无鉴权 | 直接成功;启动日志大字告警 "DEMO MODE — NEVER expose" |

`RST_ADMIN_TOKEN` 仅作 **ops 旁路凭据**(curl / CI / 脚本用),不是给人类管理员。
角色分离:标准部署用本地账号(角色 admin / analyst / viewer / auditor),或
**SSO + `RST_RBAC_{ADMIN,ANALYST,AUDITOR,VIEWER}_GROUPS`**(见 `docs/SSO.md`)。

各角色能做什么见 `docs/rbac.md`;后端唯一的权限表在 `backend/permissions.py`,每条
`/api/*` 路由都声明了所需权限(`tests/test_permissions.py` 逐条核对)。管理员可以在
「系统设置 → 角色权限」里收紧分析员 / 查看者的 Zabbix 写操作(只能收紧);
`RST_SEPARATION_OF_DUTIES=1`(或设置页开关)开启三员分立,审计日志只有审计员能看。
SSO 组映射不到任何角色的用户按查看者处理。

## 2.2 受信任代理(`RST_TRUSTED_PROXIES`)

转发头(`X-Forwarded-For` / `X-Real-IP` / `Forwarded`)和 SSO 身份/组头只在 TCP 对端
属于受信任代理时生效,默认 `127.0.0.0/8,::1/128,172.16.0.0/12`(本机 + docker 内网)。
其余来源带这些头一律忽略,客户端 IP 取 TCP 对端。客户端 IP 取法:从
`X-Forwarded-For` 右侧往左跳过受信任的跳点,第一个不受信任的地址即客户端。
「本机请求」(默认密码只允许本机登录)要求 TCP 对端和真实客户端都是回环地址。
网关必须部署在 Caddy 之后且不对外发布端口,见 `docs/INSTALL.md`。

## 3. License 安全模型

- **令牌完整性**:license / 会话令牌均 RSA-PSS / SHA-256 签名。私钥只在 license
  服务器,客户端只持公钥,无法伪造。
- **在线激活 + 硬件指纹绑定**:激活钉死 `(license_id, 主机指纹)`,拷到第二台即失效。
- **心跳 HMAC**:每日心跳用每激活独立 `session_secret` 做 HMAC-SHA256,±5 分钟容差 +
  防重放。
- **远程吊销**:服务端可一键吊销。
- **短令牌 + 离线宽限**:token TTL 24h,license server 不可达时有离线宽限。

**诚实声明**:校验代码运行在客户机器上(私有化固有)。有逆向能力者理论上可 patch
绕过——所有 on-prem 软件的物理极限。缓解:① 在线心跳使"绕过"服务端可侦测;②
强制模块编译为原生机器码(§3.1)。**不承诺"绝对不可破"**。

### 3.1 License 强制执行完整性(代码混淆)

交付镜像里,企业版模块(`poc/backend/ee/`,含许可证校验、激活和心跳)和下列核心模块以
**Cython 编译的原生扩展**(`.cpython-313-*.so`)发布,`.py` 源码已从镜像移除:`main.py`、
`license_state.py`、`heartbeat.py`、`signed_token.py`、`content_store.py`、`release_store.py`。

企业功能能不能用只由 `ee/` 判断:各功能的入口会再查一次许可证,改动核心代码绕不过去。
许可证公钥编译在 `ee/licensing.py`,更新包和内容包的公钥编译在 `signed_token.py`;正式镜像
不接受用环境变量或 PEM 文件换公钥。

**边界**:编译抬高的是"patch 掉强制执行"的成本,**不改变加密信任根**(私钥始终只在
license 服务器)。其余业务模块(zabbix 客户端、LLM 调用等)仍是明文 Python,不参与
license 判定,可读性不影响授权安全。

排障可构建明文镜像:`docker build --build-arg BACKEND_STAGE=backend-plain -t <tag> .`
(仅调试用,不可正式交付)。

## 4. 数据出境

默认 cloud 大模型(火山方舟北京区)时,发送到模型端点的内容:
- 用户的自然语言问题
- 监控项字典的字段名 + 类型(item key / value type)
- 调 `/api/explain`、`/api/investigate`、`/api/triage`、`/api/report` 等:**经脱敏的**
  Zabbix 事件 / 问题文档

**不发送**:Zabbix 原始批量数据(仅在查询内使用,结果回客户浏览器)、Zabbix 凭据、
license 私钥。

**金融 / 政府 / 等保 3 级以上强烈建议**:大模型本地自建(Ollama / vLLM 部署在客户内网)
+ `RST_MASKING_MODE=airgapped`,数据不出客户网络。

## 5. 字段脱敏覆盖范围

`RST_MASKING_MODE` 决定强度(实现见 `backend/field_masking.py`):

| 字段 | cloud（默认） | private | airgapped |
|---|---|---|---|
| IP 地址 | /24 掩码 | /16 掩码 | 不脱 |
| 邮箱 / 用户名 | 部分掩码 | 更强掩码 | 不脱 |
| auth / cookie / password / token / API key | `[REDACTED]` | `[REDACTED]` | 不脱 |
| 手机号 / 身份证 / 信用卡 | 全 REDACT | 全 / 部分 | 不脱 |

**已知盲点**:自由文本里的 PII 用正则识别,有漏检风险;自定义业务敏感字段需客户补规则;
非结构化中文 PII 当前不识别。合规审查应自带样本实测。

## 6. 网络出站清单

| 目标 | 频率 | 内容 | 可关闭 |
|---|---|---|---|
| 大模型端点 | 每次用户请求 | 见 §4 | 私有化 LLM 后可不出网 |
| 客户 Zabbix | 每次查询 | 只读 JSON-RPC(`*.get`) | 否(核心功能) |
| `license.reallysec.com` | 仅在线激活的企业版:激活时 + 每 24h 心跳(失败后每 5 分钟重试) | 许可证编号、产品名和版本、随机生成的安装编号、主机指纹(哈希)、Zabbix API 版本、时间戳、随机数 | 改用离线激活;连不上超过 7 天回退到社区版 |
| `license.reallysec.com` | 仅在线激活的企业版:下载的更新包或内容包验签失败时 | 许可证编号、产品名、版本、失败原因 | 同上 |
| GitHub Releases | 启动时 + 每 24h,以及管理员手动检查、下载时(新版本和内容包) | User-Agent 里的产品名和版本 | `RST_UPDATE_CHECK=0` |
| `updates.reallysec.com` | 默认不访问。`RST_ZABBIX_UPDATE_URL` 指到它时,一键更新改走这里,频率同上 | 同上 | 同上 |

以上都不含监控数据。收到请求的服务器会看到来源 IP。离线激活的安装不会自动检查更新。

完全离线:大模型本地自建,设 `RST_UPDATE_CHECK=0`;企业版许可证走离线激活。

## 7. 数据保留

- 审计日志:本地 SQLite(`/app/state/audit.db`),随 `gateway_state` 卷备份;等保通常
  要求 ≥ 6 个月。要更长/外部归档,开审计转发到 SIEM。
- 网关可写状态(配置 / license / server_guid / 知识库):`gateway_state` 卷。⚠️ 卷内
  `llm_providers.yml` 含**明文 LLM API Key** —— 宿主机与该卷应做访问控制,勿随意拷出。
- 会话上下文:仅进程内存,1 小时 TTL。
- 备份与恢复:见 `docs/BACKUP.md`。

## 8. 已知风险 + 缓解

| 风险 | 当前缓解 | 完整修复 |
|---|---|---|
| 单一 Zabbix 账号 → 跨用户权限边界弱 | 主机组白名单 + 全量审计 + 只读 API | SSO + 细粒度 RBAC(计划中) |
| License 客户端可被逆向 patch | 入口 + license 模块编译为原生 .so(§3.1)+ 在线心跳侦测 + 合同约束 | 私有化部署物理极限,无"完整修复" |
| Prompt injection | 不可信数据围栏隔离 + 注入防护指令 + 输出 schema 校验 | LLM 本质无法 100% 免疫 |
| 单进程内存态(配额/限流) | 单 worker 部署 | 多 worker 时迁 Redis |

## 9. 卸载即清

`docker compose -f docker-compose.prod.yml down -v` —— 停容器 + 删卷,完全清除。本产品
**不修改客户 Zabbix 原有数据**,卸载不影响客户既有环境。
