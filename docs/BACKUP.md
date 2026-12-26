# RST AI Copilot for Zabbix — 数据备份与恢复

与 Elastic 版不同,RST AI Copilot for Zabbix 的**全部持久化数据都在网关自己这边**——审计与
知识库不写客户 Zabbix,而是落在网关的 `state` 卷里。所以备份只有**两个目标**:

| 数据 | 在哪 | 说明 |
|---|---|---|
| License 激活记录 / 配置 / 配额 / server_guid | `gateway_state` 卷(`/app/state`) | 含 `license.key` |
| 审计日志 | `gateway_state` 卷 `/app/state/audit.db`(SQLite) | AI 调用记录 |
| 知识库(RAG) | `gateway_state` 卷 `/app/state/kb_store.json` | 本地向量库 |
| LLM provider 配置 | `gateway_state` 卷 `/app/state/llm_providers.yml` | ⚠️ 含明文 API key |
| **硬件指纹锚点** | 宿主机 `./state/machine-id` | **换掉 = license 要重激活** |
| 反馈失败用例 | 容器内 `/app/eval/failed_cases.yaml` | 可选 |

> 多轮对话上下文只在内存(1 小时 TTL),不需要也无法备份。
> 客户 Zabbix 侧无本产品数据 —— 我们只读它,不写它,所以**不涉及 Zabbix 快照**。

---

## 1. 备份(卷 + machine-id)

**推荐直接用脚本**(自动探测卷名、连 machine-id 一起打包、按 `RETENTION_DAYS` 清理):

```bash
bash scripts/backup.sh [输出目录]              # 默认 ./backups
RETENTION_DAYS=30 bash scripts/backup.sh /backup/rst-copilot
```

产物:`gateway-state-<时间戳>.tar.gz` + `machine-id-<时间戳>`。恢复用
`bash scripts/restore.sh <archive> [machine-id]`(见 §2)。

脚本在安装目录(有 `docker-compose.prod.yml` / `.env` 的目录)下运行。打包用的 helper
容器就是**网关镜像本身**(`rst-ai-copilot-for-zabbix-gateway:<版本>`,自带 tar/gzip),
离线环境不需要另外的镜像;版本按 `deploy.sh` 的规则取(交付包里的镜像 tar > `.env`
的 `GATEWAY_IMAGE_TAG` > compose 默认值),也可以 `IMAGE=<镜像:版本>` 显式指定。

下面是脚本内部做的事(手动等价)——关键是 `gateway_state` 命名卷 + 宿主机
`./state/machine-id`,用一个 helper 容器把卷打成 tar:

```bash
TS=$(date +%Y%m%d-%H%M%S)
mkdir -p backups
IMAGE=rst-ai-copilot-for-zabbix-gateway:<版本>   # docker images | grep rst-ai-copilot 查看

# 1) gateway_state 卷 → tar.gz
docker run --rm \
  -v rst-zabbix_gateway_state:/data:ro \
  -v "$PWD/backups":/backup \
  "$IMAGE" tar czf "/backup/gateway-state-$TS.tar.gz" -C /data .

# 2) 硬件指纹锚点(小但关键)
cp state/machine-id "backups/machine-id-$TS"

echo "backups/gateway-state-$TS.tar.gz + backups/machine-id-$TS"
```

> 卷名 = `<compose project>_gateway_state`。prod 栈的 project 默认取目录名;不确定就
> `docker volume ls | grep gateway_state` 确认。

**建议挂 cron**(每日 02:00):

```cron
0 2 * * * cd /opt/rst-zbx-copilot && bash backup.sh /backup/rst-copilot >> /var/log/rst-backup.log 2>&1
```

(把上面的命令存成 `backup.sh`,自行加保留天数清理。)

---

## 2. 恢复

```bash
bash scripts/restore.sh backups/gateway-state-XXXX.tar.gz backups/machine-id-XXXX
# 脚本会:停栈(不删卷)→ 还原 machine-id → 清空并重灌卷 → 起栈
curl -k https://<网关>/api/license/status               # 应为 valid
```

> ⚠️ machine-id 必须和**备份时激活所用**的同一个,否则 license 报"绑定另一台机器"。
> 脚本会按文件名时间戳自动配对 `machine-id-XXXX`,也可显式传第二个参数。

手动等价:`down`(不加 `-v`)→ `cp machine-id`→ helper 容器(同样是网关镜像)
`rm -rf /data/* && tar xzf`→ `up -d`。

---

## 3. 恢复演练

备份只有验证过能恢复才算数。**上线前至少演练一次**:在测试机还原卷 + machine-id,
确认网关起来后 License `valid`、`/v2/audit` 有历史、知识库检索正常。

---

## 4. 留存周期

| 数据 | 建议留存 |
|---|---|
| 网关状态卷(含 license) | ≥ 30 天 |
| 审计 `audit.db` | ≥ 180 天(按等保,通常 6 个月起)—— 卷备份即覆盖 |
| 知识库 | 按需 |

> 审计留存是卷备份的一部分(audit.db 在卷里),无需单独机制。要更长留存 / 外部归档,
> 可开审计多路转发到 syslog / webhook(`/v2/settings`),把记录同时送客户 SIEM。
