# RST AI Copilot for Zabbix — 部署手册（v2.0.x）

读者：客户运维 / 实施工程师。

开源核心以 AGPL-3.0 授权（交付包内 `LICENSE`），企业版模块适用商业许可（`LICENSE-COMMERCIAL.md`，激活企业版许可证时
在页面上确认）；社区版不需要同意任何协议。
第三方组件许可见交付包根目录的 `THIRD-PARTY-NOTICES.md`。

**网关必须部署在 Caddy 反向代理后面**:主机上只有 Caddy 对外监听,网关不发布端口,
转发头和身份头只采信来自受信任代理的请求。威胁模型与边界见 [SECURITY.md](SECURITY.md)。

本产品是一个**独立 Web 应用**——自带 v2 操作界面,通过 Docker 部署。它在客户
现有的 **Zabbix** 之上提供 AI 能力(自然语言查询 / 事件研判 / 触发器生成 / 巡检),
**不修改客户 Zabbix 的数据,不安装 Zabbix 前端插件**——只通过 Zabbix JSON-RPC API
只读访问。

---

## 1. 部署形态

绝大多数客户已经在跑 Zabbix,**A = 标准**;B 只在客户没 Zabbix 或做 PoC 时用。

| 形态 | 说明 | 何时用 | 启动命令 |
|---|---|---|---|
| **A. 网关 + Caddy(标准)** | 连客户**已有的** Zabbix | 客户已有 Zabbix | 交付包内 `./deploy.sh`(或 `docker compose -f docker-compose.prod.yml up -d`) |
| **B. 自带 Zabbix(PoC)** | 一并拉起 Zabbix 7.0 + PG + agent(**无认证 demo**) | 客户没 Zabbix / 内部 PoC | `docker compose up -d --build` |

**正式交付用 prod 栈(形态 A)**——只连客户已有 Zabbix(装完后在网页「设置 → Zabbix 连接」里填),
不内置 Zabbix。形态 B 的自带 Zabbix 仅用于内部 PoC,**无认证、勿对外**(源码目录里 `./deploy.sh --poc`)。

> 一条命令装完形态 A,全程不需要输入(加载镜像 + 生成内部密钥 + 随机管理员初始密码 + machine-id,
> 自动探测访问地址,写 `.env` 并启动):解压交付包 `RST-AI-Copilot-for-Zabbix-<版本>.tar.gz`,在解压目录跑
> `./deploy.sh`。也可以 `curl -fsSL https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/releases/latest/download/install.sh | sudo bash`
> 一键下载(校验签名清单)、解压到 `/opt/rst-ai-copilot-for-zabbix` 并运行 `deploy.sh`。
>
> **企业 SSO(OIDC / SAML / LDAP)**:需分析师用企业账号登录、审计可追溯到人、按
> IdP 组做管理员 RBAC —— 改用 `docker-compose.sso.yml`(oauth2-proxy forward-auth +
> 可选自带 Keycloak),见 `docs/SSO.md`。默认形态是产品自带的账号密码登录。

---

## 2. 主机规格

| 形态 | 推荐 | 最低 |
|---|---|---|
| A. 仅网关 | 2 vCPU / 4 GB / 20 GB SSD | 1 vCPU / 2 GB / 10 GB |
| B. 自带全栈 | 4 vCPU / 8 GB / 50 GB SSD | 2 vCPU / 4 GB / 30 GB |

- 网关本身很轻(I/O 密集,单 worker 异步)。形态 B 的资源主要被 Zabbix + Postgres
  占用,按客户监控规模评估。
- **LLM 不在本机**:用云端大模型(火山方舟)不占资源;要完全本地化需另备 GPU
  服务器自建 LLM(Ollama / vLLM,OpenAI 兼容)。
- OS:任意支持 Docker 的 Linux(推荐 Ubuntu 22.04+ / 麒麟 / 统信)。

### 2.1 并发

网关是**单 worker**(异步),配额 / 限流 / 会话是进程内状态。典型运维团队(数十人、
多数空闲、偶发查询)余量充足。真实瓶颈是大模型端点吞吐 + `/api/generate` 的
**30 次/分/IP** 限流,不是网关本身。需长期 > ~50 并发在途请求或消除单点,再把状态
迁 Redis 后上多 worker。

---

## 3. 防火墙端口与域名

**入站**(放通到网关主机):

| 端口 | 协议 | 来源 | 用途 |
|---|---|---|---|
| 443 | TCP | 用户网段 | HTTPS 访问 `https://<网关>/v2/` —— 唯一入口 |
| 80 | TCP | 用户网段 | HTTP→HTTPS 跳转(可选) |

> 网关 8000 **不对外暴露**——prod 栈里它只在内部 Docker 网络。

**出站**(网关主机需能访问):

| 目标 | 端口 | 用途 | 必需 |
|---|---|---|---|
| `license.reallysec.com` | 443/TCP | 企业版许可证在线激活 + 每日心跳 | 仅在线激活的企业版 |
| `github.com`、`objects.githubusercontent.com`、`release-assets.githubusercontent.com` | 443/TCP | 每天检查新版本和内容包，下载更新 | 可选，`RST_UPDATE_CHECK=0` 关闭 |
| 大模型端点(如 `ark.cn-beijing.volces.com`) | 443/TCP | 推理(+ 可选向量化) | ✅ |
| 客户 Zabbix(`ZABBIX_URL`) | 443 / 80 / 8080 | JSON-RPC 查询 | ✅ |

> 连不上 GitHub 的主机，在 `.env` 里设
> `RST_ZABBIX_UPDATE_URL=https://updates.reallysec.com/releases/rst-ai-copilot-for-zabbix/latest.json`，
> 并放行 `updates.reallysec.com`（443/TCP），一键更新改走我们的更新站。内容包仍从 GitHub 获取。
>
> 完全离线:大模型须本地自建,并设 `RST_UPDATE_CHECK=0`。社区版不需要激活;企业版许可证走离线激活
> (主机指纹绑定,不联网)。

---

## 4. 部署步骤

### 4.1 前置

- 目标主机已装 Docker Engine 24+ 与 Docker Compose v2。
- 一个网关访问域名或固定 IP(不指定时自动取本机 IP + 主机名)。
- 交付物:本仓库代码(或离线镜像包,见 §6)。
- 装完后在网页里要填的:客户 Zabbix 的 JSON-RPC 地址(`…/api_jsonrpc.php`)+ 一个**只读**
  API token(推荐)或账号;大模型地址、key、模型;企业版许可证(可选)。

### 4.2 一键部署(推荐)

```bash
./deploy.sh                                   # 访问地址自动探测
./deploy.sh --site "copilot.corp.local 10.0.0.5"   # 或指定域名/IP(空格分隔,可写多个)
```

全程不需要输入:预检 → (离线包 load) → 生成内部密钥、随机 16 位管理员初始密码(哈希写进
`RST_ADMIN_PASSWORD_HASH`)和 `state/machine-id`,访问地址 `CADDY_SITE_ADDRESS` 默认
`<本机 IP> <主机名> localhost` → 写 `.env`(权限 600)→ 启动 → 等 healthy → root 运行时安装升级助手 →
打印 `https://<地址>/v2/` 和管理员密码。

- 管理员密码同时存在部署目录的 `initial-admin-password.txt`(权限 600)。用 `admin` 登录后在
  账号菜单 →「个人资料」里改密码,然后删掉这个文件。
- 已有 `.env` 时重跑会原样保留(不提问);要换访问地址就带 `--site` 重跑。`--site` 也可以用环境变量
  `RST_SITE_ADDRESS` 传。
- 装完后在网页里配置(管理员首页会显示「初始配置」卡片,逐项列出状态和入口,Zabbix 连接和大模型配好后自动消失;license 可选):
  1. 「设置 → Zabbix 连接」:填 Zabbix 地址和 API token,测试通过后保存;
  2. 「AI 配置」:添加一个大模型(地址、key、模型);
  3. 「产品激活」:可选,只有企业版需要,见 §5;不激活就是社区版。

  Zabbix 没配置之前,依赖 Zabbix 的接口返回 503 `zabbix_not_configured`,`/readyz` 也不就绪。

### 4.3 手动配置 `.env`(等价)

```bash
cp .env.example .env
# 首次务必生成 license 指纹锚点(仅一次,别重复生成):
mkdir -p state && openssl rand -hex 16 > state/machine-id
```

编辑 `.env`,填写(Zabbix 和大模型可以不写,装完在网页里配;写了的话,网页里保存过的配置优先):

```bash
# 大模型(可选,推荐在「AI 配置」里配)
LLM_API_KEY=<火山方舟 key,或自托管 LLM 的 key>
LLM_BASE_URL=https://ark.cn-beijing.volces.com/api/v3
LLM_MODEL=<endpoint id / 模型名>

# 客户 Zabbix(可选,推荐在「设置 → Zabbix 连接」里配)
ZABBIX_URL=https://zabbix.corp.local/api_jsonrpc.php
ZABBIX_TOKEN=<只读 API token>          # 推荐;留空则用下面账号
# ZABBIX_USER=Admin
# ZABBIX_PASSWORD=<password>
# ZABBIX_PUBLIC_URL=https://zabbix.corp.local   # 深链用;留空=复用 ZABBIX_URL origin

# 网关认证(生产必填)
RST_GATEWAY_SHARED_SECRET=<openssl rand -hex 32>
RST_ADMIN_TOKEN=<openssl rand -hex 32>

# 管理员 admin 的登录密码哈希(见下)
RST_ADMIN_PASSWORD_HASH=<见下>

# Caddy 反代:访问域名
CADDY_SITE_ADDRESS=copilot.corp.local

# 审计(安全产品建议开;落 gateway_state 卷的 audit.db)
RST_AUDIT_ENABLED=true
```

生成管理员密码哈希(粘进 `RST_ADMIN_PASSWORD_HASH`,**每个 `$` 写成 `$$`**)。不设时
出厂密码 `Admin@123` 只能从网关本机登录,浏览器进不来:

```bash
docker load -i RST-AI-Copilot-for-Zabbix-images-<版本>.tar
docker run --rm rst-ai-copilot-for-zabbix-gateway:<版本> python -m backend.session_auth '你的管理员密码'
```

登录后在「设置 → 用户」里给其他人建账号、分配角色。

### 4.4 启动

```bash
# 形态 A(标准 —— 连客户已有 Zabbix)。交付包只带预构建镜像,不要加 --build:
docker load -i RST-AI-Copilot-for-Zabbix-images-<版本>.tar
docker compose -f docker-compose.prod.yml up -d

# 形态 B(内部 PoC —— 自带 Zabbix,无认证,勿对外;仅源码目录)
docker compose up -d --build
```

完成后:

```bash
docker compose -f docker-compose.prod.yml ps        # 各服务 healthy
curl -k https://<CADDY_SITE_ADDRESS>/healthz        # → {"status":"ok"}
curl -k https://<CADDY_SITE_ADDRESS>/readyz         # → zabbix: ok(网页里配好 Zabbix 之后)
```

浏览器打开 `https://<CADDY_SITE_ADDRESS>/v2/`,用 `admin` + 管理员密码登录(`deploy.sh` 打印的那个,
或手动配置时你哈希的那个)。
默认 `tls internal` 自签证书,浏览器提示一次——生产建议换客户自有证书(见
`Caddyfile` 注释)。

---

## 5. License 激活(仅企业版)

社区版不用激活,跳过本节。登录后打开「设置 → 产品激活」(`/v2/license`),粘贴厂商提供的
license token,勾选同意企业版商业许可协议,点激活。激活记录持久化在 `gateway_state` 卷,重启不丢;之后网关每天
自动心跳续期,license server 不可达时有离线宽限。

---

## 6. 离线交付

交付包本身就是离线包:`RST-AI-Copilot-for-Zabbix-<版本>.tar.gz` 内含网关和 Caddy 镜像
(`RST-AI-Copilot-for-Zabbix-images-<版本>.tar`)和全部部署文件,目标机无需联网拉镜像。
在有网的机器上下载并校验,拷到客户机器:

```bash
sha256sum -c RST-AI-Copilot-for-Zabbix-<版本>.tar.gz.sha256
tar xzf RST-AI-Copilot-for-Zabbix-<版本>.tar.gz && cd RST-AI-Copilot-for-Zabbix-<版本>
./deploy.sh                       # 自动 docker load 包内镜像
```

(厂商侧:交付包由 `scripts/build-release.sh` 生成,见 CHANGELOG 顶部的版本约定。)

---

## 7. Zabbix 账号权限(形态 A)

给网关一个**只读**接入:

- 推荐:Zabbix 5.4+ 建一个 **API token**(Users → API tokens),赋一个只读角色,
  作用域限定到分析师该看的主机组。填进「设置 → Zabbix 连接」(或 `.env` 的 `ZABBIX_TOKEN`)。
- 或:一个只读用户账号(或 `.env` 的 `ZABBIX_USER` / `ZABBIX_PASSWORD`,仅当 token 留空时用)。

网关只调 `*.get` 类只读方法(problem/event/item/history/trigger/hostgroup…);触发器
创建默认 `status=disabled`。可查询主机组用 `RST_INDEX_WHITELIST` 进一步收窄(见
`/v2/settings`)。

---

## 8. 验证清单(交付前)

```
基础
[ ] docker compose ps —— 所有服务 healthy
[ ] https://<网关>/v2/ 能登录,各页面正常
[ ] 不带登录凭据访问 → 401(Caddy 拦住)
[ ] curl -k .../readyz → zabbix: ok

License(仅企业版)
[ ] /v2/license 激活成功,状态 valid
[ ] /v2/ 顶栏 license 状态显示正常

功能
[ ] 首页自然语言提问 → 返回 Zabbix API 调用(验证大模型链路)
[ ] 执行查询 → 返回客户 Zabbix 真实数据(problem/item/…)
[ ] 主机组白名单:问白名单外的组 → 被拒

合规
[ ] 审计:任意 AI 调用后,/v2/audit 有新记录(落 gateway_state 的 audit.db)
[ ] 字段脱敏档位符合现场要求(cloud / private / airgapped)
```

---

## 9. 升级 / 回滚

**在线升级**:设置页检查并下载新版本(网关校验签名清单和 sha256 后暂存到 `./release`),
然后在主机的部署目录运行:

```bash
sudo ./deploy/rst-update.sh               # 加载新镜像、切换 GATEWAY_IMAGE_TAG、健康检查,失败自动回滚
sudo ./deploy/rst-update.sh --rollback    # 回到上一个版本
```

**离线升级**:把新交付包解压到**原部署目录**(`tar xzf <包> --strip-components=1 -C <原目录>`),
再跑 `./deploy.sh`(已有 `.env` 自动保留)。它会先列出跳过的每一版更新说明并询问是否继续(`--yes` 不询问)。必须是原目录:compose 项目名取自目录名,换目录就换成
新的空 `gateway_state` 卷。`gateway_state` 卷保留(license、配置、审计不丢)。

**从 2.2.3 及更早版本升级(一次性)**:2.2.3 之后的版本换了签名密钥,老网关的「下载并暂存」查不到,
请用页面上的一键更新(2.1.0 起)或重新运行 `install.sh`。一键更新不替换主机上的
`deploy/rst-update.sh`,旧脚本会把新版本误报为「not signed by Reallysec」并拒绝安装;以后要用这个脚本时,
先运行一次(保留 `.env` 和数据):

```bash
curl -fsSL https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/releases/latest/download/install.sh | sudo bash
```

**2.0.1 及更早升级到 2.0.2(一次性)**:2.0.2 起安装包、镜像和容器改了名
(`RST-AI-Copilot-for-Zabbix-*`、`rst-ai-copilot-for-zabbix-gateway`),老网关找不到新名字的
安装包,在线升级会失败。手动升级一次,二选一:

- `curl -fsSL https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/releases/latest/download/install.sh | sudo bash`
  ——老目录 `/opt/rst-zabbix-ai-copilot` 里有 `.env` 时脚本沿用它,不会装到新的默认目录
  `/opt/rst-ai-copilot-for-zabbix`;
- 或按上面的离线升级:安装包解压到原目录,跑 `./deploy.sh`(自动保留 `.env`)。

数据卷和许可绑定不变:卷名由目录名决定,`state/machine-id`(许可的硬件指纹)也在目录里,
换目录等于数据像丢了、许可要重新激活。compose 会把旧容器换成新名字。之后照常在线更新。

**回滚**:把 `.env` 里的 `GATEWAY_IMAGE_TAG` 改回旧版本 → `docker compose -f docker-compose.prod.yml up -d`。
本产品不改客户 Zabbix 数据,回滚不影响客户既有环境。

---

## 10. 故障排查

| 现象 | 排查 |
|---|---|
| 打不开 `/v2/` | `docker compose logs caddy gateway`;确认 443 入站放通、`CADDY_SITE_ADDRESS` 正确 |
| 管理员登录被拒 | 初始密码见部署目录 `initial-admin-password.txt`(改过就用改过的);手动配置时 `RST_ADMIN_PASSWORD_HASH` 没设(出厂密码只能本机登录),或其中的 `$` 没写成 `$$` |
| `/readyz` 报 zabbix 不 ok | 报 `not configured`:还没在「设置 → Zabbix 连接」里配置;否则查 Zabbix 地址(要带 `/api_jsonrpc.php`)、token/账号、网关到 Zabbix 网络 |
| 激活报"无法连接 license 服务器" | 网关出站到 `license.reallysec.com:443` 是否放通 |
| 激活报"绑定的是另一台机器" | license 已在别机激活(`max_nodes`);或 `state/machine-id` 被换过 |
| 提问报大模型错误 | 「AI 配置」里还没添加大模型,或 key / 模型配错,或出站到大模型端点没放通 |
| 查询返回空 | 主机组白名单太严,或该组无监控数据 |
