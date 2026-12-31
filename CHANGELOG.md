# Changelog

本项目遵循 [Keep a Changelog](https://keepachangelog.com/) 格式,版本号采用
[语义化版本](https://semver.org/lang/zh-CN/)。

版本号的唯一来源是 `docker-compose.prod.yml` 里 `GATEWAY_IMAGE_TAG` 的默认值;
`scripts/build-release.sh` 从它取版本,发版标签为 `v<版本>`,本文件必须有同名小节
(`scripts/release_notes.py` 据此生成 GitHub Release 正文)。

## [Unreleased]

## [2.3.1] - 2026-12-31

### 变更

- 网关镜像不再包含编译工具、测试文件和调试信息，压缩后从约 210 MB 减到约 79 MB，离线包和在线更新的下载量随之减少。
- 镜像里的 Python 依赖改为固定版本，同一个版本号每次构建得到的依赖都相同。

### 修复

- 告警一句话摘要的输出额度从 120 提到 4096，并要求模型不思考，减少会思考的模型返回空摘要或半句话的情况；
  摘要为空或被截断时会记一条日志。单次调用的超时仍是 15 秒，思考较慢的模型可能因超时没有摘要，
  建议告警摘要使用响应快或不思考的模型。
- 模型超时后不再自动重试两次，按设定的超时时间报错；以前最长要等 3 倍时间，告警也会因此晚入库。
  偶发的网络错误和限流（429）同样不再自动重试：企业版配置了备用服务商时会换下一家，否则直接报错，需要稍后重试。
- 通过 HTTPS 连接的模型响应超时，不再误报成“TLS 证书校验失败”，改为提示超时；真正的证书错误和握手失败仍照常提示。

### 安全

- 网关进程不再以 root 运行，改用容器内的普通用户（uid 10001）。启动时会自动调整已有数据的属主，许可证的主机指纹不变，
  不需要手动操作。

### Improvements

- The gateway image no longer contains build tools, test files or debug symbols. Compressed, it went from about 210 MB
  to about 79 MB, so the offline bundle and online updates are smaller downloads.
- The Python dependencies in the image have fixed versions, so every build of a release contains the same ones.

### Fixes

- The output limit for one-sentence alert summaries went from 120 to 4096 tokens, and the model is asked not to think
  first, so models that think return fewer empty or cut-off summaries. An empty or cut-off summary is now logged. Each
  call still times out after 15 seconds, so a slow thinking model may leave an alert without a summary; use a fast or
  non-thinking model for alert summaries.
- A model call that times out is no longer retried twice; it fails after the timeout you set. Before, it could take
  three times as long, and alerts were stored late because of it. Occasional network errors and rate limits (429) are
  no longer retried either: with a backup provider configured, the Enterprise edition moves on to it; otherwise the
  call fails and you try again later.
- A model reached over HTTPS that responds too slowly is now reported as a timeout, not as a failed TLS certificate
  check. Real certificate errors and failed handshakes are still reported as before.

### Security

- The gateway process no longer runs as root. It uses an unprivileged user (uid 10001) in the container. At startup it
  changes the owner of existing data by itself, and the host fingerprint of the license stays the same, so there is
  nothing to do by hand.

## [2.3.0] - 2026-12-27

### 升级前请注意

- **从 2.1.0 到 2.2.3 升级**：用网页一键更新，或重新运行 `install.sh`。一键更新后，主机上的 `deploy/rst-update.sh` 仍是旧脚本，
  会把之后的版本误报为签名不符；要用它手动更新或回滚时，先运行一次 `install.sh` 换成新脚本。
- **从 2.0.x 升级**：这一版的发版清单换了签名密钥，2.0.x 查不到它。重新运行一次 `install.sh` 即可升级，配置和数据保留。
- **连不上 GitHub 的主机**：升级后一键在线更新默认从 GitHub Releases 获取。升级前先在 `.env` 里设
  `RST_ZABBIX_UPDATE_URL=https://updates.reallysec.com/releases/rst-ai-copilot-for-zabbix/latest.json`，继续使用更新站。
- **多轮调查、故障调查报告、定时报告和定时巡检现在需要企业版许可证。** 已有的专业版许可仍可加载，按社区版处理：
  原来解锁的其他功能照常可用。
- **飞书扫码登录改为企业版功能。** 升级前请为只用扫码登录的账号重置密码，否则没有企业版许可时他们登录不了。
  绑定账号和飞书私信不受影响。
- **SSO 部署**：升级前确认 `.env` 里有 `OAUTH2_PROXY_COOKIE_SECRET`（用 `openssl rand -hex 16` 生成），没有就拒绝启动；
  更换后所有人要重新登录。同时设好 `RST_ADMIN_PASSWORD_HASH`：初始密码不能远程登录，没设的话许可失效后管理员进不来，
  要在主机上补设再重启。
- 用命令行激活企业版许可证的，请求里要加 `accepted_terms`。
- 从 2.2.1 或更早版本直接升级的，还要完成 2.2.2 说明里的步骤：更换密码和密钥，并让所有用户重新登录。

### 新增

- **RST AI Copilot for Zabbix 现在以 AGPL-3.0 开源。** 源代码在
  [reallysec/RST-AI-Copilot-for-Zabbix](https://github.com/reallysec/RST-AI-Copilot-for-Zabbix)，登录页有源代码链接。
- **版本从三档改为两档：社区版和企业版，取消专业版。** 原专业版的告警收敛、基础故障调查、触发器与监控配置、维护窗口、
  平台体检、手动生成报告和手动巡检改为免费，不需要激活；用户数在所有版本都不限。
- 企业版包含：自主调查（多轮取证）、故障调查报告、定时报告与定时巡检、单点登录（含飞书扫码登录、审计员角色和职责分离）、
  审计转发、多模型故障切换、离线激活。
- 更新说明：在线更新和离线包都会先列出当前版本到目标版本之间每一版的说明，「升级前请注意」合并放在最前面，确认窗口里也会显示。
- 更新后，管理员第一次进入后台会看到这次更新的内容；任意一位管理员点「知道了」后不再显示。
- 「设置」页新增「更新记录」，显示最近三次更新的结果、操作人、方式和内容，离线也能看；可跳转查看全部版本。
- 用 `install.sh` 或 `deploy.sh` 升级时，先列出跳过的各版说明并询问是否继续。没有终端时不询问，`--yes` 可跳过询问。
- `RST_UPDATE_CHECK=0` 关闭在线检查更新和内容包更新，网关不再访问更新源。

### 变更

- 企业版模块适用单独的商业许可（`LICENSE-COMMERCIAL.md`），取代 EULA 1.0；已购许可在当前订阅期内仍按 EULA 1.0 执行。
- 登录后不再弹出 EULA。只有激活企业版许可证时才需要同意商业许可。以往的 EULA 同意记录保留，和新的同意记录一起在「审计」页导出。
- **许可证校验不通过时不再锁住整个产品**，改为按社区版运行，免费功能照常使用。
- 一键在线更新默认改从 GitHub Releases 获取。离线激活的安装不再自动查询新版本，管理员手动检查不受影响。
- 发版清单和内容包改用单独的密钥签名，不再和许可证共用。
- 统一了界面样式：各页顶部的指标改用同一种样式，重做了侧栏、智能查询、首页初始配置、升级弹窗和登录页背景。告警与故障的
  时间分布改用柱状图，评分趋势仍用折线。

### 修复

- `rst-update.sh` 启动新版本失败时会自动回滚；以前只有健康检查失败才回滚。
- 手机上指标卡不再超出屏幕宽度；环形图里「信息」级别不再显示成黑色。
- 设备 EOL 目录：Juniper SRX550-M 不再被误判为已终止支持（实际到 2028-03-15）；H3C S5120-EI/SI 的更多型号能匹配到。
  Juniper 和 H3C S5120 的日期已对照厂商公告核实，其余条目仍标「目录待核实」。

### 安全

- `docker-compose.sso.yml` 不再给 `OAUTH2_PROXY_COOKIE_SECRET` 提供默认值。以前没设时会用文件里公开的值，知道它的人可以伪造
  登录会话。现在没设就拒绝启动。
- SSO 文档里生成该密钥的命令改为 `openssl rand -hex 16`。原来的 `-base64 32` 结果含 `+` 或 `/` 时，oauth2-proxy 无法启动。
- 自建的 SSO 部署如果没有设 `RST_LOGIN_ENABLED`，许可失效后，经代理进来的每个人都会被当成管理员。现在只要设了
  `RST_SSO_ENABLED`，SSO 不可用时就必须用账号密码登录。随产品交付的 `docker-compose.sso.yml` 一直设了这一项，不受影响。
- 激活和重新加载许可的接口现在也核对共享密钥后才采信身份头。此前能直接连到网关、且来源地址在 `RST_TRUSTED_PROXIES`
  内的客户端，可以伪造管理员组来激活许可。
- 收紧主机组白名单：告警收敛、资产信息、平台体检、基线运行记录和新建触发器都不再涉及白名单以外的主机。
- 智能查询只能调用列出的 Zabbix 只读方法，结果里去掉密码、宏、SNMP 团体名等凭据字段，行数上限由服务端强制。
- 智能查询的结果里去掉监控项的 URL、HTTP 代理和 JMX 地址，这些字段可能带有凭据。
- 限制请求大小、反馈频率和登录并发，未登录的请求不能再耗尽内存、磁盘或 CPU。
- 改了大模型或审计 Webhook 的地址后，要重新填写密钥；已保存的密钥不会发往新地址。
- 关闭审计这一操作本身会写入审计记录。
- 报告和分析结果里的 Markdown 图片不再加载，避免内容被带到外部地址。
- 备份文件只有所有者能读；恢复前先检查归档是否完整，损坏的归档不会再清空现有数据。
- SSO 部署不再对外暴露 `/metrics`。
- `rst-update.sh` 的安装和回滚记录移到只有主机能写的 `.rst-update/`，不再放在网关可写的 `release/`。旧记录校验后自动导入一次。

### Before you upgrade

- **From 2.1.0 to 2.2.3:** use one-click update in the web UI, or run `install.sh` again. One-click update leaves the old
  `deploy/rst-update.sh` on the host, and that script reports later versions as a signature mismatch; run `install.sh`
  once to replace it before you use it to update or roll back by hand.
- **From 2.0.x:** the release manifest of this version is signed with a new key, so 2.0.x does not find it. Run
  `install.sh` again to upgrade; settings and data are kept.
- **Hosts that cannot reach GitHub:** after this upgrade, one-click update gets releases from GitHub Releases by default.
  Before you upgrade, set `RST_ZABBIX_UPDATE_URL=https://updates.reallysec.com/releases/rst-ai-copilot-for-zabbix/latest.json`
  in `.env` to keep using the update site.
- **Multi-round investigation, investigation reports, scheduled reports and scheduled inspections now need an Enterprise
  license.** An existing Professional license still loads and is treated as Community: everything else it unlocked
  keeps working.
- **Feishu QR sign-in is now an Enterprise feature.** Before you upgrade, reset the password of every account that only
  signs in by QR code, or they cannot sign in without an Enterprise license. Linked accounts and Feishu direct messages
  are not affected.
- **SSO deployments:** make sure `.env` has `OAUTH2_PROXY_COOKIE_SECRET` (generate it with `openssl rand -hex 16`); the
  stack refuses to start without it, and everyone signs in again after it changes. Also set `RST_ADMIN_PASSWORD_HASH`:
  the initial password cannot be used remotely, so without it an administrator cannot sign in once the license lapses,
  and you would have to set it on the host and restart.
- If you activate an Enterprise license from the command line, add `accepted_terms` to the request.
- Upgrading straight from 2.2.1 or earlier: also complete the steps in the 2.2.2 notes (rotate passwords and secrets,
  sign every user out).

### New

- **RST AI Copilot for Zabbix is now open source under the AGPL-3.0.** The source code is at
  [reallysec/RST-AI-Copilot-for-Zabbix](https://github.com/reallysec/RST-AI-Copilot-for-Zabbix), and the sign-in page
  links to it.
- **Two editions instead of three: Community and Enterprise. The Professional edition is gone.** Alert correlation, basic
  problem investigation, triggers and monitoring configuration, maintenance windows, the platform checkup, and reports
  and inspections run by hand are now free and need no activation. No edition limits the number of users.
- The Enterprise edition has autonomous investigation (several rounds of evidence gathering), investigation reports,
  scheduled reports and inspections, single sign-on (with Feishu QR sign-in, the auditor role and separation of
  duties), audit forwarding, model failover and offline activation.
- Release notes: before an online update or an upgrade from an offline bundle, you see the notes of every version between
  yours and the target, with all "Before you upgrade" items first. The confirmation dialog shows them too.
- After an update, administrators see what changed the first time they open the admin pages, until one of them
  dismisses it.
- Settings has a new "Update history" with the result, operator, method and notes of the last three updates. It works
  offline and links to the notes of every version.
- `install.sh` and `deploy.sh` list the notes of the skipped versions and ask before they upgrade. They do not ask
  without a terminal, and `--yes` skips the question.
- `RST_UPDATE_CHECK=0` turns off the checks for new versions and content packs, so the gateway never contacts an update
  source.

### Improvements

- A separate commercial license (`LICENSE-COMMERCIAL.md`) covers the Enterprise modules and replaces EULA 1.0. A paid
  license stays under EULA 1.0 until its current subscription term ends.
- No EULA at sign-in any more. You accept the commercial license only when you activate an Enterprise license. Earlier
  EULA acceptance records are kept and exported from the Audit page together with the new ones.
- **A license that fails validation no longer locks the product.** It runs as the Community Edition and the free
  features keep working.
- One-click update gets releases from GitHub Releases by default. An installation activated offline no longer checks
  for new versions by itself; an administrator can still check by hand.
- Release manifests and content packs are signed with their own key, no longer the license key.
- One visual style across the product: the same metric style at the top of every page, and a new sidebar, smart query,
  first-run setup, upgrade dialog and sign-in background. Problem distribution over time is a bar chart; score trends
  stay as lines.

### Fixes

- `rst-update.sh` rolls back when the new version fails to start. Before, it rolled back only when the health check
  failed.
- Metric cards no longer overflow the screen on phones, and the "Information" severity is no longer black in donut
  charts.
- Device end-of-life catalog: Juniper SRX550-M is no longer reported as out of support (it is supported until
  2028-03-15), and more H3C S5120-EI/SI models are matched. The Juniper and H3C S5120 dates were checked against the
  vendors' notices; the other entries are still marked as not verified.

### Security

- `docker-compose.sso.yml` no longer ships a default for `OAUTH2_PROXY_COOKIE_SECRET`. Without one it used the public
  value in the file, and anyone who knew it could forge a session. The stack now refuses to start without it.
- The SSO guide generates that secret with `openssl rand -hex 16`. With the earlier `-base64 32`, oauth2-proxy failed
  to start when the result contained `+` or `/`.
- In a self-built SSO deployment without `RST_LOGIN_ENABLED`, everyone who came through the proxy was treated as an
  administrator once the license lapsed. Now, when `RST_SSO_ENABLED` is set and SSO is not available, a password
  sign-in is required. The `docker-compose.sso.yml` we ship always set it and is not affected.
- The endpoints that activate and reload a license check the shared secret before they trust the identity headers.
  Before, a client that could reach the gateway directly from an address in `RST_TRUSTED_PROXIES` could forge the
  administrator group and activate a license.
- The host-group allowlist is enforced in more places: alert correlation, asset information, the platform checkup,
  baseline run records and new triggers no longer touch hosts outside it.
- Smart query can call only the listed read-only Zabbix methods. Passwords, macros, SNMP communities and other
  credential fields are removed from results, and the server enforces the row limit.
- Smart query results no longer include item URLs, HTTP proxies or JMX endpoints, which can carry credentials.
- Request size, feedback rate and concurrent sign-ins are limited, so requests that are not signed in can no longer
  exhaust memory, disk or CPU.
- After you change the address of the model or of the audit webhook, you enter its secret again. A saved secret is
  never sent to the new address.
- Turning the audit log off is itself written to the audit log.
- Markdown images in reports and analysis results are not loaded, so content cannot be sent to an outside address.
- Backup files are readable by their owner only. A restore checks the archive first, and a damaged archive no longer
  wipes the existing data.
- SSO deployments no longer expose `/metrics`.
- `rst-update.sh` keeps its install and rollback records in `.rst-update/`, which only the host can write, not in
  `release/`, which the gateway can write. Old records are validated and imported once.

## [2.2.3] - 2026-12-24

### 升级前请注意

- **请重新运行 `install.sh` 升级，不要用主机上旧的 `deploy/rst-update.sh`**：用旧脚本升级时，执行的仍是旧脚本。配置和数据会保留。
- 网页一键更新不会替换主机上的 `deploy/rst-update.sh`。用一键更新或离线包升级的，先按下面的命令换掉它，再使用 `--rollback`
  （离线主机：在能联网的机器上下载，拷过去再解出脚本）。
- 从 2.2.1 或更早版本直接升级的，还要完成 2.2.2 说明里的步骤：更换密码和密钥，并让所有用户重新登录。

### 安全

- `deploy/rst-update.sh --rollback` 不再信任网关可写目录里的记录：先校验版本号和镜像名，也不再跟随其中的符号链接。
  影响 2.0.0 到 2.2.2。换掉脚本之前，请不要运行 `--rollback`。

### Before you upgrade

- **Upgrade by running `install.sh` again, not with the old `deploy/rst-update.sh` on the host**: the old script would
  still be the one that runs. Settings and data are kept.
- One-click update does not replace `deploy/rst-update.sh` on the host. If you upgrade that way or from an offline
  bundle, replace the script with the commands below before you use `--rollback` (air-gapped host: download on a
  connected machine and copy the bundle over).
- Upgrading straight from 2.2.1 or earlier: also complete the steps in the 2.2.2 notes (rotate passwords and secrets,
  sign every user out).

### Security

- `deploy/rst-update.sh --rollback` no longer trusts records in a directory the gateway can write to: the version and
  image name are validated and symbolic links there are not followed. Affects 2.0.0 to 2.2.2. Do not run `--rollback`
  until the script has been replaced.

```bash
# 下载并验证签名，再换掉旧脚本。安装目录不同时请修改 DIR。/ Download, verify the signature, replace the script.
DIR=/opt/rst-ai-copilot-for-zabbix
curl -fsSL https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/releases/latest/download/install.sh | bash -s -- --version 2.2.3 --download-only
tar xzOf RST-AI-Copilot-for-Zabbix-2.2.3.tar.gz RST-AI-Copilot-for-Zabbix-2.2.3/deploy/rst-update.sh > rst-update.new
sudo install -m 755 rst-update.new "$DIR/deploy/rst-update.sh"
```

## [2.2.2] - 2026-12-24

### 安全

- **严重安全修复，请立即升级。** 影响 2.2.1 及更早的所有版本，包括社区版。升级完成前，请只允许可信网段访问网关的 443 端口。

升级后请依次完成：

1. 更换管理员密码、大模型 API Key、Zabbix 令牌、通知渠道和其他已保存的密钥。
2. 在安装目录执行下面的命令，更换内部密钥并让所有用户重新登录（SSO 部署改用 `docker-compose.sso.yml`，并更换
   `.env` 里的 OIDC 客户端密钥和 cookie 密钥）。用 `RST_ADMIN_TOKEN` 调接口的脚本要换成新值。

**Critical security fix, please upgrade now.** All versions up to 2.2.1 are affected, Community Edition included. Until
you have upgraded, allow only trusted networks to reach port 443 on the gateway. After upgrading:

1. Rotate the admin password, LLM API keys, Zabbix token, notification secrets and any other saved credentials.
2. Run the commands below in the install directory to replace the internal secrets and sign every user out (SSO
   deployments: use `docker-compose.sso.yml`, and also rotate the OIDC client secret and cookie secret in `.env`).
   Update any script that calls the API with `RST_ADMIN_TOKEN`.

```bash
sed -i "s/^RST_ADMIN_TOKEN=.*/RST_ADMIN_TOKEN=$(openssl rand -hex 32)/; s/^RST_GATEWAY_SHARED_SECRET=.*/RST_GATEWAY_SHARED_SECRET=$(openssl rand -hex 32)/" .env
docker compose -f docker-compose.prod.yml exec gateway python -c 'from backend import user_db; c = user_db.connect(); c.execute("DELETE FROM sessions"); c.execute("DELETE FROM meta WHERE k = ?", ("session_key",))'
docker compose -f docker-compose.prod.yml up -d --force-recreate
```

## [2.2.1] - 2026-12-20

### 安全

- **SSO 部署中，已登录的用户可以自带 `X-Auth-Request-*` 请求头，冒充他人并取得管理员权限。** 网关不再读取
  这组头，`Caddyfile.sso` 也会清除它们。影响 2.2.0 及更早的 SSO 部署，请尽快升级；账号密码登录和 Basic Auth 部署不受影响。
- `RST_SSO_USER_HEADER` / `RST_SSO_GROUPS_HEADER` 现在替换默认头，不再与默认头并用。只设了其中一个、另一个依赖
  `X-Auth-Request-*` 的部署，升级前要把两个都设上。

## [2.2.0] - 2026-12-04

### 变更

- **一键安装，安装时什么都不问**：`deploy.sh` / `install.sh` 不再要求预填 LLM、Zabbix、
  访问地址和管理员密码，没拿到这些信息也能装完。脚本自动生成内部密钥和 16 位随机管理员
  密码（装完打印，并存到 `initial-admin-password.txt`，权限 600），访问地址自动取本机 IP、
  主机名和 localhost（`--site "<域名或IP>"` 可覆盖，重跑时可改）。重跑时保留已有 `.env`，
  不再询问。
- Zabbix 连接、大模型、license 都在网页里配置：「设置 → Zabbix 连接」「AI 设置」「许可证」。
  `docker-compose.prod.yml` / `docker-compose.sso.yml` 里的 `ZABBIX_URL`、`LLM_API_KEY`、
  `LLM_MODEL` 改为可选。
- 刚装好时管理员首页显示「初始配置」卡片（和兄弟产品同一套），列出 Zabbix 连接、大模型、
  license 三项的状态和入口；前两项配好后卡片消失，license 显示「可选」，不影响消失。
  页面顶部只在填了 Zabbix 地址但连不上时提示。
  Zabbix 没配置时，告警轮询静默等待，相关接口返回 `zabbix_not_configured`。
- 可以直接去官网申请试用：升级弹窗里「到官网申请试用」一行是外链；未激活的许可页在激活卡上方放「申请 14 天试用」卡片
  （仅在线方式）。在线 / 离线激活的切换移到卡片上方单独一行，手机英文界面下标题不再被挤成三行。

### 修复

- 主机在 `~/.docker/config.json` 里配了代理时，Docker 会把代理变量注入每个容器，Caddy
  转发给网关的请求也走了代理，页面全部 502。Caddy 现在不走代理（`NO_PROXY=*`）。
- 从 2.1.0 及更早升级时，`.env` 里没有 `CADDY_DEFAULT_SNI`、访问地址又填了多个名字，
  Caddy 起不来。`deploy.sh` 保留旧 `.env` 时自动补成第一个名字。
- 解压新交付包重跑 `deploy.sh` 升级时，运行中的 Caddy 仍用旧 Caddyfile，新版的 Caddy
  配置不生效。`deploy.sh` 现在发现 Caddyfile 有变化就重建 caddy（在线更新原本就会）。
- 主机配了 Docker 代理时，网关的健康检查（容器里 `curl localhost`）也走代理，网关在工作却一直
  unhealthy，`deploy.sh` 等待超时。健康检查现在不走代理。
- 同一台主机上装了多个 RST 产品时，登录一个会把另一个挤下线（浏览器的 cookie 不分端口）。
  登录 cookie 改为本产品专用：`rst_zabbix_session`、飞书登录 `rst_zabbix_fs_state`、
  SSO 栈 `_rst_zabbix_oauth2`。**升级后需要重新登录一次。**
- SSO 栈的 oauth2-proxy 转发给网关时不再走主机注入的代理；连客户 IdP 仍可走代理。
- 用不在 `CADDY_SITE_ADDRESS` 里的地址打开时，页面不再是空白，而是返回 421 和中英文说明。
- 首页概览改为统计全部主机组（开了白名单时退回到当前组），底部写明统计范围，
  和网络态势页一致；「最近分析」不再最多显示 5。
- 社区版打开付费页（告警收敛、触发器、维护窗口、巡检、运维报告、平台体检）时显示示例结果，
  不再是空白；维护窗口、巡检的预览横幅写对页面名；侧栏巡检加锁标记，去掉跳走的「对话历史」标签。
- 告警收敛：「全部主机组」或从告警交接过来时，调查不再发出空主机组；取消「升级」确认后
  状态不再卡在已升级；保存结果后历史列表刷新。
- 分析记录「全部」不再混入「解读结果」记录。
- AI 设置：调用量只统计大模型调用（原来把登录、保存配置也算进去）；保存模型路由后概览和
  故障切换链立即刷新；从未调用过的模型显示「尚未调用」而不是「健康」；已保存模型的 ID 改为
  只读（改名会丢 Key）；Embedding 端点不可达时也能关闭。
- 权限：没有 `ai.use` 时提问、调查、解读按钮锁住；投递记录的「重投」按 `notify.push` 判断；
  「下载媒介类型」只给管理员；非管理员不再打开审计转发标签就报 403；许可页按 `license.manage` 判断。
- 用户页：新建 / 重置密码弹窗关闭后清空，不会把上一个人的密码带到下一个人；重置自己的密码
  会提示并转到登录页；改自己的角色、解绑飞书后页面权限立即更新。
- Zabbix 连接：测试进行中修改参数，旧的测试结果不再点亮保存按钮。
- 源码目录里用过 PoC 栈的 `.env`，不带 `--poc` 重跑 `deploy.sh` 时继续起 PoC 栈，不再拿它起生产栈然后失败。
- 没有默认路由的主机（常见于离线环境）自动取访问地址时跳过 `docker0` 等桥接网卡，不再把证书签给
  分析师访问不到的地址。
- SSO 栈点「登出」时同时结束 IdP 会话，不再一打开又自动登录回去（原来 oauth2-proxy 的跳转白名单 `*`
  匹配不到 IdP 的 host:port，IdP 登出被丢掉）。新增 `OAUTH2_PROXY_WHITELIST_DOMAINS`、`OIDC_LOGOUT_URL`，对接 Keycloak 时开箱即用。
- SSO 栈的 oauth2-proxy 不再在主机上发布 18180 端口：绕过 Caddy 没有共享密钥，登录后所有接口都是 401。
  文档里的快速开始改为经 Caddy 打开 `https://localhost/`，并补上 `.env` 与 `state/machine-id` 两步。
- 英文浏览器首次打开时页面的 `<html lang>` 仍是 `zh-CN`（只有手动切换语言才会改），读屏会用中文语音读英文。
- 日期和数字按界面语言格式化，不再跟浏览器语言走：中文界面配英文浏览器时，时间原来显示成 `12/4/2026, 5:05:00 PM`。
- 手机上版本对比表的表头不再挤成「CommunityProfessional Enterprise」：窄屏下版本名和功能名用小一号字，功能图标收起。
- 在线更新偶尔误报「交付包里没有 … 目录」而中止：`rst-update.sh` 检查包内目录时，`tar | grep -q` 在 `pipefail` 下
  会因 SIGPIPE 失败。现在先列出包内容再查找。
- 其他：维护窗口在白名单下先提示选主机组；触发器助手换主机组后清掉旧主机；报表归档加载失败
  显示重试；几处请求竞态（巡检报告、字段字典、基线轮次、拓扑诊断）；流式响应意外结束不再一直
  「生成中」；删除最近对话前确认；飞书 App Secret 可以清空；知识库搜索防重复提交；
  原生确认框换成产品内确认框；补齐几处未翻译文案。

## [2.1.1] - 2026-11-23

### 修复

- `install.sh --version` 又能安装 2.0.2 之前的版本了。这些版本的安装包用的是旧名字
  `RST-Zabbix-AI-Copilot-<版本>.tar.gz`，以前下载会报 404；现在按旧名字下载，并照样核对签名清单。

### 变更

- 检查更新改为每天一次，每次只发一个请求：网关和宿主机升级助手直接从响应头读取签名并校验，
  只有缺少或校验不通过时才再下载 `latest.json.sig`。没通过校验的版本信息一律不用。

## [2.1.0] - 2026-11-13

### 新增

- **一键在线更新**：「设置 → 版本更新」检查到新版本后点一下就能升级，
  不用再登录服务器执行脚本。宿主机上的升级助手（`rst-zabbix-updater`，root systemd 服务）
  会再次验签、导入镜像、先备份数据、切换版本，按版本号做健康检查；新版本没起来就自动回滚，
  连数据一起恢复。每一步的进度都显示在界面上。
  - 新版本发布在 `updates.reallysec.com`（腾讯云 COS），Ed25519 签名；
    `RST_ZABBIX_UPDATE_URL` 设为空可关闭对外检查（内网隔离部署）。
  - 服务器连不上外网时，可以在同一界面上传官方发布包和它的签名文件离线升级。
  - 新部署由 `deploy.sh` 自动安装升级助手；从 2.0.x 升级上来的部署需要在安装目录执行一次
    `sudo ./install-updater.sh`（界面上有取出这个脚本的完整命令）。
- **飞书扫码登录**：登录页可以用飞书扫码登录。首次扫码自动创建账号（默认只读角色，可在设置里改），
  可限定企业；已有账号可在「账号 → 个人资料」里绑定 / 解绑飞书，管理员可在用户列表替人解绑。
  不会按邮箱认领已有账号。
- **飞书私信告警**：通知渠道新增「飞书私信」，按账号把告警 / 报告卡片私信到各自绑定的飞书。
- **飞书应用设置**：「设置 → 飞书应用」填 App ID / Secret（加密保存），可测试连接，并给出要填到
  飞书开放平台的重定向 URL。报告写飞书文档也改用这里的配置（环境变量仍然有效）。
- **内网大模型（RST AI Fabric / vLLM）**：AI 配置页新增「RST AI Fabric（内网 vLLM）」预设；
  「测试连接」列出平台授权的模型可直接选择；支持自定义 CA 证书和关闭证书校验。
  平台的错误码（额度用完、限流、内容拦截等）显示为明确的提示，并决定是否切换到下一个模型服务；
  兼容 `reasoning_content` 和 `<think>` 两种思考输出。

### 变更

- 登录页改用 ReUI 分栏版式：左侧产品介绍，右侧登录表单。
- 未购买功能的预览页在示例截图缺失时不再显示坏图。

## [2.0.4] - 2026-11-05

### 修复

- 对话给模型的监控项列表每项标出所在主机:同一个 key 在几台设备上不再读起来一样,
  模型不会把别的交换机的端口当成问题里那台的。
- 监控项多的主机组不再被截断:以前只取按 key 排序的前 500 个(1131 个监控项的组,
  `pgsql…` 之后的 key 全都丢了)。现在全部取回
  (上限 `RST_MAPPING_ITEMS_MAX`,默认 10000),同一监控项在多台主机上合成一行,
  问题里点名的主机、接口和 key 排在前面,给模型的列表仍最多 300 行,并注明还有多少条
  没列出。
- 模型服务过载(如 529)或超时时,故障调查的降级提示改为「模型服务暂时不可用」,
  不再写成「模型输出无法解析」;降级提示跟随界面语言,英文界面不再显示中文。
- 告警研判的风暴卡上,根因设备的严重度和处置队列里同一组一致(取根因组的最终严重度),
  不再一处显示 Zabbix 原级别「中」、一处显示「高」。

## [2.0.3] - 2026-10-15

### 修复

- 界面用语统一:只读角色的提示改称「查看者」;告警详情的「AI 调查」按钮、审计动作名、
  升级提示和许可说明统一为「故障调查」「故障调查报告」;指向通知设置的提示统一为
  「对外通道」页。
- 推送排期去掉不起作用的全局「告警阈值」:故障推送一直按每个投递目标自己的阈值路由。
- 审计转发「校验 TLS 证书」的说明改正:它同时作用于 webhook 和 `tls://` syslog。
- 许可心跳失联的说明改正:连续 7 天未收到心跳时按社区版运行,恢复连接后自动恢复,
  不会锁定服务。
- 故障调查报告里的时间按浏览器所在时区写出,模型直接引用,不再自行换算。
- 告警研判沿触发器依赖向上最多追 5 跳,中间一跳没有告警也能关联到上游根因;
  上游问题未恢复时,之后才出现的下游症状也归入同一告警风暴。
- 告警研判队列先列根因,再按最终严重度排序;非根因告警的严重度最多比 Zabbix
  原级别高一级。
- 用户名或邮箱为空时,字段脱敏不再出错。
- 故障调查拿到触发器依赖推出的告警风暴(根因设备、下游主机及其告警),不再把依赖链上的
  下游症状判成「独立事件」。
- 从对话「送去分诊」时补上主机信息,告警收敛能识别出告警风暴和根因。
- 对话的时间选择器为「自动」时,模型得到当前时间,「最近 1 小时」等相对时间不再算错。

## [2.0.2] - 2026-10-08

产品改名后的安装包与部署名称,以及按版本说明(`EDITIONS.md`)对齐功能和许可。

### 变更

- 仓库、安装包、镜像和容器统一改名为 RST AI Copilot for Zabbix(见下方升级说明)。
- 社区版不再限制每天的 AI 调用次数(用客户自己的模型,各版本都不限)。
- 维护窗口助手(起草、创建、取消)和远程 ping / traceroute 需要专业版及以上许可;
  社区版仍可查看 Zabbix 里现有的维护窗口。
- 报告名称统一为「运维报告」;只读角色统一叫「查看者」。

### 修复

- 在线更新每天自动检查一次,内容包自动启用随之生效。此前只有管理员手动检查时才检查。
- 「对外通道」页的推送排期(周期、时间、时区)现在生效;此前只有环境变量起作用。
- 席位已满时,新建或启用账号会弹出对应的升级提示;许可失效或缩小后,非管理员登录
  给出明确提示。
- SSO 部署在没有企业版许可时退回产品自带的账号密码登录,不再把通过身份源登录的
  所有人当作管理员。
- 通知渠道和巡检飞书渠道里的 webhook 地址、签名密钥一律加密存储;旧的明文记录
  在下一次保存设置时自动加密。
- AI 调查、AI 解读弹窗和查询结果表支持英文界面;去掉安全产品遗留的「攻击链」
  「MITRE ATT&CK」等内容,调查报告改为「故障调查报告」。
- EULA 弹窗切换语言时,标题、说明、勾选框和按钮一起切换。
- 界面用语统一:「离线」、页面标题与导航一致、英文报错文案按 Zabbix 的说法。
- 备份和恢复脚本改用网关镜像,离线环境不再需要额外的 alpine 镜像。
- `env_file` 改用老版本 Docker Compose(2.24 以前)也能解析的写法。
- 升级脚本回滚时使用上一个版本的镜像名,改名前后都能回滚。

### 升级说明

安装包、镜像和容器随产品改名:安装包 `RST-AI-Copilot-for-Zabbix-<版本>.tar.gz`、
网关镜像 `rst-ai-copilot-for-zabbix-gateway`、容器 `rst-ai-copilot-for-zabbix-gateway` /
`rst-ai-copilot-for-zabbix-caddy`(SSO 栈 `rst-ai-copilot-for-zabbix-sso-*`),
新安装的默认目录 `/opt/rst-ai-copilot-for-zabbix`。

2.0.1 及更早的网关找不到改名后的安装包,**在线升级到 2.0.2 会失败,需要手动升级一次**:

- 用安装脚本(检测到老目录 `/opt/rst-zabbix-ai-copilot` 会沿用它):
  `curl -fsSL https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/releases/latest/download/install.sh | sudo bash`
- 或下载安装包,解压到原安装目录
  (`tar xzf RST-AI-Copilot-for-Zabbix-2.0.2.tar.gz --strip-components=1 -C <原目录>`),
  在原目录运行 `./deploy.sh`,选择保留现有 `.env`。

此后照常在线更新。数据卷和许可绑定不变:卷名和 `state/machine-id`(许可的硬件指纹)
都跟着安装目录走,所以要在原目录升级,不要换到新目录。旧容器由 compose 换成新名字。

## [2.0.1] - 2026-10-08

标准部署(`docker-compose.prod.yml`)的修复。

### 修复

- **`.env` 里的配置项都能生效**:gateway 服务改用 `env_file` 读取 `.env`。此前只有
  compose 里明列的十几个变量进容器,`RST_CONTENT_AUTO_APPLY`、`RST_TIMEZONE`、
  `LLM_TIMEOUT_S`、限流等写进 `.env` 也不生效,且不报错。SSO 栈同样修复。
- **标准部署启用产品自带的登录**:去掉 Caddy 的 HTTP Basic Auth,登录页、用户与角色、
  EULA 同意在标准部署里都可用。`deploy.sh` 安装时设置管理员 `admin` 的密码,
  写成 `RST_ADMIN_PASSWORD_HASH`。
- 用 IP 地址打开界面时 TLS 握手失败(浏览器不发 SNI):Caddy 增加 `default_sni`。
- Caddy 不再对外提供 `/metrics`,只能在 compose 网络内抓取。

### 升级说明

从 2.0.0 升级后,原来的 Basic Auth 用户名和密码不再使用。`.env` 里没有
`RST_ADMIN_PASSWORD_HASH` 时,浏览器无法用出厂密码登录。执行
`docker exec rst-zabbix-gateway python -m backend.session_auth '<密码>'`,把输出写进
`.env` 的 `RST_ADMIN_PASSWORD_HASH=`(每个 `$` 写成 `$$`),再 `docker compose up -d`。
`CADDY_BASIC_AUTH_USER`、`CADDY_BASIC_AUTH_HASH` 可以删掉。

## [2.0.0] - 2026-10-06

网络运维版重写。界面、账号体系和交付方式都与 1.0 不兼容,因此升主版本。

### 新增

- **全新界面**:移植 Elastic 版的设计体系(侧边栏外壳、中英双语、亮暗主题),所有页面
  改用 Zabbix 数据:智能查询(唯一查询入口)、态势、实时告警、研判、分析记录、监控项字典、
  知识库、巡检、报告、平台体检、基线、资产台账、拓扑、审计。
- **网络运维能力**:告警风暴收敛与根因关联、带网络排障工具的智能调查、拓扑影响面、
  远程诊断、SLA 与运维报告、Zabbix Server 自身体检与 AI 解读、网络设备 EOL 基线。
- **监控配置助手**:触发器、监控项 key / OID、模板、LLD、不支持监控项诊断;
  维护窗口自然语言起草,确认令牌后才写入 Zabbix。
- **告警接入**:Zabbix webhook 媒介推送 + 轮询,接入端白名单过滤,风暴感知摘要。
- **多用户与权限**:账号密码登录、角色(含审计员)、按权限表控制每个接口和界面按钮、
  CSRF 来源校验;受信任代理之外的转发头和 SSO 身份头一律不采信。
- **兼容层**:Zabbix 6.0 – 7.4,连接设置在界面里改,变更信号自动刷新。
- **在线更新**:网关从公开仓库 Releases 检查签名的新版本,下载校验后暂存;
  主机上运行 `deploy/rst-update.sh` 安装,健康检查失败自动回滚。
- **发版流水线**:`scripts/build-release.sh` 生成一体化交付包
  `RST-Zabbix-AI-Copilot-<版本>.tar.gz`(预构建镜像 + 部署文件 + 文档 + EULA +
  第三方声明),`v*` 标签触发 `.github/workflows/release.yml` 自动发版。

### 变更

- **产品更名**:显示名称改为 **RST AI Copilot for Zabbix**(中英文相同),界面、通知页脚、报告、
  文档与 EULA 同步更新;镜像名、交付包前缀、许可应用 ID 等技术标识不变。
- 版本档位改为社区版 / 专业版 / 企业版三档;字段脱敏不再是付费功能。
- `docker-compose.prod.yml` 不再带 `build:`,网关镜像标签由 `GATEWAY_IMAGE_TAG` 控制,
  `APP_VERSION` 跟随它;新增 `./release` 挂载供在线更新使用。
- `deploy.sh` 可直接在交付包里运行(无需 Dockerfile),自动加载包内镜像。
- 新增最终用户许可协议(`docs/EULA.md`)与 `THIRD-PARTY-NOTICES.md`,随交付包分发。

### 升级说明

从 1.0.x 升级:先备份(`bash scripts/backup.sh`),再把 2.0.0 交付包解压到**原部署目录**
(`tar xzf RST-Zabbix-AI-Copilot-2.0.0.tar.gz --strip-components=1 -C <原目录>`),运行
`./deploy.sh` 并选择保留 `.env`。必须是原目录:compose 项目名取自目录名,换目录会换成一个
新的空 `gateway_state` 数据卷。

## [1.0.0] - 2026-07-04

首个正式发布版本。RST Zabbix AI Copilot —— 在客户现有 Zabbix 之上提供 AI 能力的
独立 Web 应用(自带 v2 界面,只读接入 Zabbix JSON-RPC,不改客户数据)。

### 核心功能

- **自然语言查询**:NL → Zabbix JSON-RPC(`problem/event/item/history/trigger.get`
  …),结果包成统一信封渲染;支持时间范围 + 趋势折线图;报错自动修复重试一次。
- **Trigger Copilot(触发器生成)**:NL → Zabbix 触发器表达式(阈值 / 计数聚合 /
  无数据三类),一键创建(解析主机组→真实主机、强制 `status=disabled`)。
- **事件研判 / 调查 / 报告**:基于 `event.get` 的 triage / investigate / report;
  问题 ack / 关闭(`event.acknowledge`)+ 批量确认。
- **定期巡检**:APScheduler 调度 + 检查项引擎(阈值 / 问题汇总 / 无数据),环比
  delta、severity 分桶、AI 根因、`alert_severity` 驱动 `status=fail`,飞书富卡片
  通知,报告历史入 SQLite。
- **监控项字典**:`item.get` 字段字典(item key + 值类型),TTL 缓存。
- **知识库(RAG)**:本地文件向量库(需客户提供嵌入端点;未配时清晰 503 且提示词
  自动 no-op)。
- **多轮对话 / 反馈收集 / 设置页 / 仪表盘深链**(`/api/zabbix-link`)。

### 安全与授权

- **RST License 接入**(`app_id=rst_zabbix_ai_copilot`):在线激活 + 每日 HMAC 心跳 +
  远程吊销 + 硬件指纹绑定;离线 / 气隙激活(主机指纹绑定,本地验签)。
  本机许可状态(吊销标记、最后心跳时间、离线时钟高水位)HMAC 封印:被手改后在线
  安装锁功能直到下次心跳成功,离线安装需重新导入;重启不再重置心跳失联计时。
- **SEC-CC-1 特性密码耦合**:Trigger Copilot(`detection_rule_copilot`)明文提示词
  封印为 `.sealed` blob,运行期用 license keyring 内存解封,解不开 → 403(fail-safe)。
- **License 门控代码混淆**:`main.py` + 6 个 license 模块 Cython 编译为原生 `.so`,
  `.py` 从镜像移除。
- 共享密钥门控、主机组白名单、字段脱敏(cloud / private / airgapped)、只读 API
  白名单、按 IP 限流、审计落本地 SQLite(可选 syslog / webhook 转发)。

### 部署

- **Docker 交付**:多段 `Dockerfile`(前端构建 → Cython 混淆 → 组装网关托管 dist)。
- **三套 compose**:`docker-compose.yml`(自带 Zabbix PoC)、`docker-compose.prod.yml`
  (客户已有 Zabbix + Caddy TLS/Basic Auth)、`docker-compose.sso.yml`(oauth2-proxy
  OIDC + 自带 Keycloak/LDAP/SAML 演示)。
- **一键部署** `deploy.sh`(交互式:预检 + 生成密钥/machine-id/bcrypt → 写 .env →
  起栈)。
- **备份 / 恢复** `scripts/backup.sh` + `restore.sh`(单卷 + 指纹锚点)。
- **CI**:GitHub Actions 三 job(backend pytest / frontend vite build / 完整 docker
  image build)。
- **文档**:`docs/{INSTALL,DEPLOY-RUNBOOK,LICENSING,BACKUP,SECURITY,SSO}.md`。
- **端到端冒烟验证**:prod 栈对本地 Zabbix 实起,TLS+登录 / `/readyz` / license 门控 /
  真查询 / 备份往返全绿。

[2.0.2]: https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/releases/tag/v2.0.2
[2.0.1]: https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/releases/tag/v2.0.1
[2.0.0]: https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/releases/tag/v2.0.0
[1.0.0]: https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/releases/tag/v1.0.0
