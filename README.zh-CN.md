<p align="center">
  <img src="poc/frontend/public/product-mark.svg" width="96" height="96" alt="RST AI Copilot for Zabbix">
</p>

<h1 align="center">RST AI Copilot for Zabbix</h1>

<p align="center">
  <b>问网络，找根因。</b><br>
  开源、私有化部署的 Zabbix AI 运维助手：把告警风暴收敛成一个根因，用自然语言回答网络问题，并给出处置建议。<br>
  默认只读、变更需人工确认、可离线运行。
</p>

<p align="center">
  <a href="https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/releases"><img src="https://img.shields.io/github/v/release/reallysec/RST-AI-Copilot-for-Zabbix?label=release&color=D40000" alt="最新版本"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0-1BA9F5" alt="许可证：AGPL-3.0"></a>
  <img src="https://img.shields.io/badge/Zabbix-6.0%E2%80%937.4-D40000" alt="Zabbix 6.0 至 7.4">
  <img src="https://img.shields.io/badge/部署-Docker-2496ED?logo=docker&logoColor=white" alt="Docker 部署">
  <a href="https://reallysec.com/docs/zabbix-ai-copilot"><img src="https://img.shields.io/badge/文档-reallysec.com-343741" alt="文档"></a>
</p>

<p align="center">
  <a href="README.md">English</a> · <b>简体中文</b> · <a href="https://reallysec.com/docs/zabbix-ai-copilot">文档</a> · <a href="https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/releases">下载</a> · <a href="https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/issues">反馈问题</a>
</p>

<p align="center">
  <img src=".github/assets/chat-result.zh.png" alt="智能查询：问题、Zabbix API 调用和结果表" width="92%">
</p>

## 为什么选 RST AI Copilot for Zabbix

- **直接用你现有的 Zabbix。** 在现有 Zabbix（6.0 至 7.4）旁边起一个 Docker 网关即可。不新增数据存储、不装 agent，通过你掌控的 API token 调用 Zabbix JSON-RPC。
- **只读优先。** 查询只走只读 API 白名单。会改动 Zabbix 的操作（确认问题、创建触发器或维护窗口、执行 ping / traceroute）都由运维人员显式发起并在弹窗里确认，生成的触发器以禁用状态创建、审核后再启用。主机组白名单限定模型能看到的范围。
- **数据留在你的网络里。** 发给模型之前先做字段脱敏。模型可以用火山方舟、任意 OpenAI 兼容端点，也可以用本地 vLLM / Ollama 完全离线运行。
- **每一步都可追溯。** 每次登录、查询、模型调用和设置变更都是可检索的审计事件。

## 快速开始

需要：一台装有 Docker Engine 24+ 和 Compose v2 的 Linux 主机；能访问 Zabbix API（`…/api_jsonrpc.php`）并有 API token；一个 OpenAI 兼容的大模型端点；一个供运维人员访问的域名或 IP。

一条命令安装：

```bash
curl -fsSL https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/releases/latest/download/install.sh | sudo bash
```

脚本下载最新安装包，用签名的发版清单校验，解压到 `/opt/rst-ai-copilot-for-zabbix` 并运行 `deploy.sh`。不需要账号、注册或激活。离线主机可以在另一台机器上加 `--download-only` 下载，再把安装包拷过去。

也可以自己从 [Releases](https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/releases) 下载：

```bash
sha256sum -c RST-AI-Copilot-for-Zabbix-<版本>.tar.gz.sha256
tar xzf RST-AI-Copilot-for-Zabbix-<版本>.tar.gz
cd RST-AI-Copilot-for-Zabbix-<版本> && ./deploy.sh
```

`deploy.sh` 不问任何问题：加载镜像，生成密钥和 `admin` 口令，在 Caddy TLS 后面启动服务，最后打印访问地址和口令。网关不直接对外：主机上只有 Caddy 监听端口。打开 `https://<域名或IP>/v2/` 登录，再在网页里配置 Zabbix 连接和大模型。

默认证书由 Caddy 内置 CA 签发，浏览器会提示不受信任，信任其根证书即可。要换成自己的证书，改 `Caddyfile` 里的 `tls` 一行（见安装包内的部署手册 `docs/INSTALL.md`）。

不用官方安装包、从源码构建镜像：

```bash
docker build --build-arg BACKEND_STAGE=backend-plain -t rst-copilot .
```

**升级**：网关每天到本仓库 Releases 查一次有没有新的签名版本。只有管理员操作才会安装：在设置页一键更新，或在主机上运行 `sudo ./deploy/rst-update.sh`，都带健康检查，失败自动回滚。安装前会列出跳过的每个版本的更新说明，设置页保留最近三次更新的记录。设 `RST_UPDATE_CHECK=0` 可关闭检查。

**从 2.0.1 及更早升级**：2.0.2 起安装包、镜像和容器改了名，老网关无法在线升级到 2.0.2，需要手动升级一次：运行上面的安装命令（已有的 `/opt/rst-zabbix-ai-copilot` 安装会原地升级），或把安装包解压到原目录运行 `./deploy.sh` 并保留 `.env`。不要换目录：数据卷名和许可绑定的主机指纹都跟着目录走。之后照常在线更新。

## 功能

以下能力全部开源，不限用户数、查询量、故障量和模型调用次数。模型由你自带。

- **智能查询**：自然语言转 Zabbix API 调用（问题、事件、监控项、历史数据、触发器），结果表和趋势图，支持多轮追问。
- **实时故障**：轮询 Zabbix 问题或接入 Zabbix webhook 媒介，每条问题自动摘要，变更信号，可直接确认。
- **网络态势与拓扑**：值班看板，按严重度汇总问题、最吵的触发器；拓扑视图和故障对下游设备的影响面。
- **模型上下文**：监控项字典、运维知识库（RAG）、监控健康度基线与设备 EOL、设备台账。
- **隐私控制**：字段脱敏（云端 / 私有 / 离线三档）、主机组白名单和按任务设置推理强度。
- **通知**：飞书、钉钉、企业微信、Teams、Slack 和邮件。
- **告警收敛**：把告警风暴收敛到根因，附 AI 评分。
- **故障调查**：取证、影响链、处置建议，手动远程 ping / traceroute。
- **触发器与监控配置**：触发器以禁用状态创建供审核；监控项 key、OID、模板、LLD、不支持监控项诊断。
- **维护窗口**：一句话生成维护草稿，确认后才写入 Zabbix。
- **平台体检**：检查 Zabbix Server 自身（队列、poller、缓存、HA 节点、proxy），附 AI 解读。
- **报告与巡检**：运维、容量和 SLA 报告，手动运行并存档。

<table>
  <tr>
    <td width="50%"><img src=".github/assets/alerts.zh.png" alt="实时故障"></td>
    <td width="50%"><img src=".github/assets/topology.zh.png" alt="拓扑与远程诊断"></td>
  </tr>
</table>

<table>
  <tr>
    <td width="50%"><img src=".github/assets/triage.zh.png" alt="告警风暴收敛到根因"></td>
    <td width="50%"><img src=".github/assets/maintenance.zh.png" alt="等待确认的维护草稿"></td>
  </tr>
</table>

## 企业版

适合想让 AI 多干些活，或需要接入公司现有体系的团队：

| | 社区版（开源） | 企业版 |
|---|:---:|:---:|
| [功能](#功能)一节的全部能力 | ✅ | ✅ |
| **自主调查**：AI 多轮取证 | — | ✅ |
| **故障调查报告**、**定时报告与定时巡检** | — | ✅ |
| **单点登录**（OIDC）、飞书扫码登录、**职责分离** | — | ✅ |
| **审计转发**到 SIEM、**多模型自动切换** | — | ✅ |
| **离线激活许可证** | — | ✅ |
| 价格 | 免费 | 每套每年 4,800 美元 |
| 授权 | AGPL-3.0 | 商业许可，无 AGPL 义务 |

官方安装包里已经带有编译后的企业版模块，默认锁定。管理员在**设置 → 产品激活**页激活许可证即可解锁，不用重装，也不用迁移数据。[申请 14 天试用](https://console.reallysec.com) · [版本对比](EDITIONS.zh-CN.md)

<p align="center">
  <img src=".github/assets/investigation-report.zh.png" alt="故障调查报告" width="92%">
</p>

**我们的承诺：** 已经开源的功能不会移进企业版，社区版也不会加用户数、查询量、故障量或模型调用量的限制。[全文](EDITIONS.zh-CN.md#开源承诺)

## 架构与数据边界

- 入站：只有运维人员浏览器经 Caddy 访问 443。出站：大模型端点、你的 Zabbix API，以及每天向 GitHub 查一次新版本（`RST_UPDATE_CHECK=0` 可关闭）。只有在线激活的企业版许可证才会连接 `license.reallysec.com`。
- 对 Zabbix 只走只读 API 白名单；主机组白名单限定模型能查询的范围。
- 发给模型之前先做字段脱敏；用本地模型并关闭更新检查时，不向外网发送任何数据。
- 每次登录、查询、模型调用和设置变更都是审计事件，企业版可转发到外部 SIEM。

## 支持的版本

| 组件 | 支持情况 |
|---|---|
| Zabbix | 6.0 LTS、6.4、7.0 LTS、7.2 和 7.4（JSON-RPC API，使用 API token） |
| 大模型端点 | 火山方舟、任意 OpenAI 兼容 API、自建 vLLM / Ollama |
| 主机 | Linux，Docker Engine 24+ 和 Docker Compose v2 |

## 支持

- **新版本和安全修复**：在本仓库选 Watch › Custom，勾选 Releases 和 Security alerts。
- **问题和 Bug**：提交 [issue](https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/issues)。
- **安全漏洞**：请勿公开提交 issue，按[安全策略](SECURITY.md)报告。
- **参与贡献**：见[贡献指南](CONTRIBUTING.md)。

## 许可证

本仓库的代码以 [GNU AGPL-3.0](LICENSE)（AGPL-3.0-only）授权。官方安装包里的企业版模块不是开源软件，适用[商业许可](LICENSE-COMMERCIAL.md)；付费客户也可以据此使用核心部分，不承担 AGPL 义务。第三方组件见 [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)。“RST”“Reallysec”“斯普朗克”及产品标识是[商标](TRADEMARKS.md)。

Zabbix 是 Zabbix LLC 的注册商标。RST AI Copilot for Zabbix 是独立产品，与 Zabbix LLC 无关联，也未获其认可或赞助；使用该名称仅为说明所适配的平台。

© 安徽斯普朗克信息技术有限公司
