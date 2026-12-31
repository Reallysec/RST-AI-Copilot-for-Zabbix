# 一键升级协议（网关 ⇄ rst-zabbix-updater）

本文件是网关（Python，容器内）与宿主机升级助手 `rst-zabbix-updater`（Go，root systemd 服务）之间的唯一契约。Go 侧定义见 `internal/upgrade/protocol.go`，实现见 `internal/upgrade/runner.go`。

## 1. 共享目录

| 位置 | 路径 |
| --- | --- |
| 宿主机 | `<install>/updater`（`<install>` = 客户 `.env` 和 compose 文件所在目录） |
| 网关容器内 | `/var/lib/rst-zabbix/updater`（bind mount，网关进程的 uid 是 10001，`spool/` 归它所有；更早的版本以 root 运行） |

```
updater/
  status.json                     升级助手写，网关只读
  spool/                          0700
    request.json                  网关写，升级助手读后删除
    audited                       网关写（记录已审计的任务 id）
    inbox/                        0700
      package.tar.gz              网关写：上传的离线交付包
      package.tar.gz.sig          网关写：它的签名
      package.json                网关写：仅供界面展示的上传信息
```

升级助手启动时创建 `updater/`、`spool/`、`spool/inbox/`（以及宿主机上的 `<install>/.upgrade/` 工作目录和 `<install>/backups/`）。所有 JSON 都是 UTF-8；时间是 RFC 3339（Go `time.Time`，例如 `2026-11-13T10:00:00.123456789Z`，Python 用 `datetime.fromisoformat` 前需处理纳秒和 `Z`）。

**写文件一律原子替换**：写到同目录的临时文件（如 `.request.json.<随机>`），再 `rename` 覆盖目标，读方永远看不到半个文件。

## 2. `spool/request.json`（网关 → 升级助手）

```json
{"id":"3f9c0a1b2c3d4e5f60718293","source":"online","version":"2.1.0","requested_by":"admin","requested_at":"2026-11-13T10:00:00Z"}
```

| 字段 | 规则 |
| --- | --- |
| `id` | 16–64 位小写十六进制（`^[0-9a-f]{16,64}$`）。Go 侧用 12 字节随机数 = 24 位 hex |
| `source` | `online`（从发布站下载）或 `offline`（使用 `spool/inbox/package.tar.gz`） |
| `version` | 目标版本，`^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z][0-9A-Za-z.-]{0,40})?$`，不允许 `+build`。离线时必须等于上传包的版本 |
| `requested_by` | 发起人用户名，≤128 字节（仅记录） |
| `requested_at` | 发起时间 |

- 文件 ≤ 4 KB，权限 0600。
- 网关只在没有 `request.json`、且 `status.json` 里没有 `state=running` 的任务时才写；已有 `request.json` 时视为“已有升级请求在排队”。
- 升级助手每 2 秒检查一次；**先删除** `request.json` 再执行。格式不合法的请求被删除并忽略（只写日志，`status.json` 不变）。
- 升级助手只信任请求里的“动作选择”：版本必须比已安装版本新，每个镜像/包都必须有有效的发布签名。

## 3. `status.json`（升级助手 → 网关）

```json
{
  "updater_version": "2.1.0",
  "heartbeat_at": "2026-11-13T10:00:05Z",
  "job": {
    "id": "3f9c0a1b2c3d4e5f60718293",
    "source": "online",
    "from": "2.0.4",
    "to": "2.1.0",
    "requested_by": "admin",
    "state": "running",
    "steps": [
      {"key": "verify",   "state": "done",    "detail": "版本信息签名有效：2.1.0，需下载 1 个镜像", "started_at": "...", "finished_at": "..."},
      {"key": "download", "state": "running", "detail": "正在下载 rst-ai-copilot-for-zabbix-gateway:2.1.0：120.0 MB / 310.5 MB", "started_at": "..."},
      {"key": "load",     "state": "pending"},
      {"key": "backup",   "state": "pending"},
      {"key": "switch",   "state": "pending"},
      {"key": "health",   "state": "pending"}
    ],
    "backup": "upgrade-2.0.4-to-2.1.0-20261113-100010.tar.gz",
    "downloaded": 125829120,
    "started_at": "2026-11-13T10:00:00Z"
  }
}
```

（`omitempty` 字段缺省时不出现：`job`、`error`、`backup`、`downloaded`、`finished_at`、step 的 `detail`/`started_at`/`finished_at`。）

| 字段 | 含义 |
| --- | --- |
| `updater_version` | 升级助手自身版本（构建时 `-X main.Version`；开发构建为 `dev`） |
| `heartbeat_at` | 每次写入都会刷新；空闲时每 5 秒写一次。**网关判断：`now - heartbeat_at < 30s` 才算升级助手在线**，否则提示“升级助手未安装或未运行” |
| `job` | 当前或最近一次任务；从未升级过则不存在 |
| `job.from` | 安装目录当前版本：`.env` 的 `GATEWAY_IMAGE_TAG`，没有则取 compose 文件里 `${GATEWAY_IMAGE_TAG:-X}` 的默认值 X |
| `job.to` | 目标版本 |
| `job.error` | 失败原因（中文，可直接展示） |
| `job.backup` | 网关数据备份文件名，位于宿主机 `<install>/backups/` |
| `job.downloaded` | 在线升级已从发布站下载的字节数 |

文件 ≤ 256 KB，权限 0644，只有升级助手写。

### 任务状态 `job.state`

| 值 | 含义 |
| --- | --- |
| `running` | 进行中 |
| `succeeded` | 成功，新版本已健康运行 |
| `failed` | 在切换之前失败，安装未变（若备份时已停掉网关，会重新启动原版本） |
| `rolled_back` | 切换后失败，已恢复原 `.env`/部署文件、网关数据和原版本 |
| `rollback_failed` | 自动回滚也失败，需要人工处理（`error` 中有两段原因） |
| `interrupted` | 升级助手在任务中途被停止（主机重启、服务被停），由新进程启动时标记 |

终态 = 除 `running` 外的所有值。

### 步骤 `steps[].key`（按顺序）

`verify` → `download` → `load` → `backup` → `switch` → `health`；仅在切换之后失败时追加 `rollback`。

| key | 做什么 |
| --- | --- |
| `verify` | 在线：取 `latest.json` 并验签（签名优先用响应头 `x-cos-meta-rst-manifest-sig`，没有或验不过再取 `.sig`），核对版本、`min_upgrade_from`、本机架构的网关镜像，算出需下载的镜像（本机已有且 rootfs 一致的跳过）。离线：把 `package.tar.gz` 复制到升级助手自己的目录并对副本验签 |
| `download` | 在线：下载镜像、校验大小/SHA-256/签名。离线：从交付包中解出镜像 tar，核对版本、`docker-compose.prod.yml` 默认 tag、网关镜像存在、镜像架构 = 本机 |
| `load` | `docker load`，核对每个镜像的 rootfs 与签名信息一致；从新网关镜像的 `/usr/local/share/rst-zabbix/deploy/` 取出部署文件 |
| `backup` | 检查磁盘空间，停止 `gateway`，把 `/app/state` 打包到 `<install>/backups/upgrade-<from>-to-<to>-<时间>.tar.gz`（保留最新 3 份） |
| `switch` | 替换安装目录中已存在的 `docker-compose.prod.yml`、`docker-compose.sso.yml`、`Caddyfile`、`Caddyfile.sso`（原文件保存为 `<文件>.bak`），把 `.env` 的 `GATEWAY_IMAGE_TAG`（以及已存在的 `APP_VERSION`）改为目标版本（原文件保存为 `.env.bak`），`docker compose up -d`；Caddyfile 有变化时再 `up -d --no-deps --force-recreate caddy` |
| `health` | 在网关容器内请求 `http://127.0.0.1:8000/healthz`，连续 3 次 HTTP 200 且响应头 `X-RST-Zabbix-Version` = 目标版本才算成功，5 分钟超时 |
| `rollback` | 恢复部署文件和 `.env`，用备份恢复 `/app/state`，启动原版本并等它健康（回滚时不要求版本头，旧版本可能没有） |

### 步骤状态 `steps[].state`

`pending`（未开始）、`running`（进行中）、`done`、`failed`、`skipped`（任务结束时仍为 `pending` 的步骤）。`detail` 是给界面的中文进度说明，会在步骤进行中多次更新。

## 4. 离线升级包（网关写入 `spool/inbox/`）

客户上传的是现有交付包 `RST-AI-Copilot-for-Zabbix-<version>.tar.gz` 及其签名 `RST-AI-Copilot-for-Zabbix-<version>.tar.gz.sig`。

1. 网关把包流式写到 `spool/inbox/` 下的临时文件（如 `.upload-xxxx`），同时计算 SHA-256；签名 ≤ 1 KB。
2. 网关先自己验签（见第 6 节，purpose = `file`），失败直接拒绝。
3. 网关可选地检查：包内唯一顶层目录为 `RST-AI-Copilot-for-Zabbix-<v>/`，含 `RST-AI-Copilot-for-Zabbix-images-<v>.tar` 和 `docker-compose.prod.yml`，且 `<v>` 比当前版本新。（架构写在镜像 tar 内网关镜像的 config 里，升级助手会检查，网关可以不查。）
4. 通过后 `rename` 为 `spool/inbox/package.tar.gz`，原子写 `spool/inbox/package.tar.gz.sig`，再原子写 `spool/inbox/package.json`：

```json
{"version":"2.1.0","arch":"amd64","size":734003200,"uploaded_at":"2026-11-13T09:58:00Z","uploaded_by":"admin"}
```

`package.json` 只用于界面展示，升级助手不读；网关展示前应确认 `package.tar.gz` 仍存在。删除上传包 = 删除这三个文件（有任务进行中时不允许）。包大小上限 8 GiB。

升级助手对离线包**一律重新验签**（对它复制到 `<install>/.upgrade/` 的副本），不信任网关的检查。升级成功后升级助手删除这三个文件；失败时保留，便于重试。

## 5. `spool/audited`（网关审计）

升级助手无法写网关的审计库。网关定期读 `status.json`：若 `job` 为终态且 `job.id` ≠ `spool/audited` 的内容，就写一条审计记录（发起人、`from → to`、`source`、`id`、`state`、`error`），然后把 `job.id` 原子写入 `spool/audited`（≤128 字节，无换行，0600）。通常是升级后的新版本网关在启动后审计自己的升级。

## 5a. 更新记录（宿主机 → 网关，只读）

`<install>/.rst-update/public/history.jsonl`，容器内只读挂载为 `/var/lib/rst-zabbix/history/history.jsonl`。每次更新结束追加一行 JSON，旧的在前；升级助手、`deploy/rst-update.sh`、`deploy.sh` / `install.sh` 写同一个文件：

```json
{"id":"3f9c0a1b2c3d4e5f60718293","source":"online","from":"2.3.0","to":"2.4.0","state":"succeeded","by":"admin","started_at":"2026-12-24T10:00:00Z","finished_at":"2026-12-24T10:03:00Z","error":"","running":"2.4.0"}
```

- `source`：`online`、`offline`（离线包）、`installer`（重跑安装包）、`cli`（`rst-update.sh`）。`state` 与 `job.state` 的终态相同。
- `running`：更新之后运行的版本；不确定时为空。
- 网关不能写这个目录。`.rst-update/` 下的其他文件是 `rst-update.sh` 自己的记录（回滚要用），不挂进容器。

## 6. 签名、公钥与发布清单

### 签名

所有签名都是 Ed25519 分离签名，`.sig` 文件内容为**标准 base64（带 `=` 填充）+ 换行**，读取时去掉首尾空白，解码后必须正好 64 字节。被签名的消息是：

```
b"rst-ai-copilot-for-zabbix-release-v1" + b"\x00" + purpose + b"\x00" + SHA256(content)   # 32 字节原始摘要，不是 hex
```

- `purpose = b"file"`：离线交付包、镜像压缩包（`<文件>.sig`）。
- `purpose = b"manifest"`：`latest.json`（`latest.json.sig`）。

Python（`cryptography`）验证：

```python
import base64, hashlib
from cryptography.hazmat.primitives.serialization import load_pem_public_key

pub = load_pem_public_key(open("poc/keys/rst-zabbix-release-2026.pem", "rb").read())  # Ed25519PublicKey

def verify(content: bytes, sig_file: bytes, purpose: bytes) -> None:  # 失败抛 InvalidSignature
    sig = base64.b64decode(sig_file.strip(), validate=True)
    assert len(sig) == 64
    msg = b"rst-ai-copilot-for-zabbix-release-v1\x00" + purpose + b"\x00" + hashlib.sha256(content).digest()
    pub.verify(sig, msg)
```

大文件请流式计算 SHA-256 后再拼消息。可内置多把公钥（轮换期），任一把验证通过即有效。

### 公钥格式

- 公钥：PKIX/SubjectPublicKeyInfo DER 的 PEM，类型 `PUBLIC KEY`（`MCowBQYDK2VwAyEA...`），`load_pem_public_key` 直接可读。Go 侧嵌入 `updater/internal/release/keys/*.pem`，网关侧副本 `poc/keys/rst-zabbix-release-2026.pem`，两者必须字节相同。
- 私钥离线保管，不进仓库：PKCS#8 DER 的 PEM，类型 `PRIVATE KEY`。

### `latest.json`

默认地址 `https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/releases/latest/download/latest.json`（公开仓最新 Release 的附件）。连不上 GitHub 的主机可改用更新站 `https://updates.reallysec.com/releases/rst-ai-copilot-for-zabbix/latest.json`。`.env` 中的 `RST_ZABBIX_UPDATE_URL` 覆盖它：**未设置 = 默认地址；设置为空 = 关闭所有在线检查/下载**；必须是带 host 的 http(s) 地址。更新站把签名随 `latest.json` 放在 COS 元数据响应头 `x-cos-meta-rst-manifest-sig` 里（`relsign upload` 写入，内容同 `.sig`），一次 GET 就够；没有这个头（GitHub、内网镜像）或验不过时，再取同一地址加 `.sig` 的签名文件。网关每 24 小时检查一次（启动后 30 秒先查一次，手动检查 30 秒限流，失败不提前重试）。网关和升级助手都读同一个 `.env` 键（网关经 `env_file` 拿到）。

```json
{
  "schema": 1,
  "product": "rst-ai-copilot-for-zabbix",
  "version": "2.1.0",
  "published_at": "2026-11-13T08:00:00Z",
  "notes_zh": "……",
  "notes_en": "……",
  "release_notes": [
    {"version": "2.1.0", "published_at": "2026-11-13T00:00:00Z", "notes_zh": "……", "notes_en": "……"}
  ],
  "min_upgrade_from": "2.0.0",
  "packages": [
    {"kind": "server", "os": "linux", "arch": "amd64", "url": "2.1.0/RST-AI-Copilot-for-Zabbix-2.1.0.tar.gz", "size": 734003200, "sha256": "<64 hex>"},
    {"kind": "image",  "os": "linux", "arch": "amd64", "url": "2.1.0/rst-ai-copilot-for-zabbix-gateway-2.1.0-linux-amd64.image.tar.gz", "size": 325000000, "sha256": "<64 hex>",
     "name": "rst-ai-copilot-for-zabbix-gateway", "tag": "2.1.0", "rootfs": "sha256:<64 hex>"},
    {"kind": "image",  "os": "linux", "arch": "amd64", "url": "images/caddy-2-linux-amd64-0123456789abcdef.image.tar.gz", "size": 18000000, "sha256": "<64 hex>",
     "name": "caddy", "tag": "2", "rootfs": "sha256:<64 hex>"}
  ]
}
```

校验规则（网关应与 Go 的 `ParseManifest` 一致，**只有验签通过后**才使用其中任何内容）：

- 大小 ≤ 1 MiB；`.sig` ≤ 1 KiB。`schema` = 1，`product` = `rst-ai-copilot-for-zabbix`。
- `version`、`min_upgrade_from`（可缺省）为 semver（`MAJOR.MINOR.PATCH`，可带 `-pre`；前导 `v` 和 `+build` 在比较时忽略）。
- `release_notes`（可缺省）：这一版和之前各版本的说明，新的在前，由 `poc/backend/update_notes.py` 从 `CHANGELOG.md` 生成。清单超过 256 KB 时从最旧的说明开始删。`notes_zh` / `notes_en` 是最新一版的说明，给 2.2.3 及更早的客户端看；这些客户端忽略 `release_notes`。
- `packages` ≤ 64 项；`kind` ∈ {`server`, `image`}；`os`/`arch` 匹配 `^[a-z0-9][a-z0-9._-]{0,63}$`；`size` > 0；`sha256` 为 64 位小写 hex；`url` 为相对地址（相对 `latest.json` 所在目录解析；清单在 GitHub Release 上时附件没有目录，只取文件名）或 http(s)，不得含空白、反斜杠或用户名密码；同一 `kind/os/arch(/name)` 不得重复。
- `kind=image` 另需 `name`（`^[a-z0-9][a-z0-9._/-]{0,127}$`）、`tag`（`^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$`）、`rootfs`（`^sha256:[0-9a-f]{64}$`）。
- `kind=server` 是离线交付包，界面的“下载离线包”链接 = 本机架构（`linux/amd64` 等）的 `server` 项；`kind=image` 是升级助手在线升级下载的单个镜像（`docker save` 后 gzip）。
- 有新版本 = `version` 按 semver 严格大于当前版本；可直接升级 = 没有 `min_upgrade_from`，或当前版本 ≥ `min_upgrade_from`。

镜像 rootfs 标识：`"sha256:" + hex(SHA256(diff_id_1 + "\n" + diff_id_2 + "\n" + …))`，diff_id 取自镜像 config 的 `rootfs.diff_ids`（等价于 `docker image inspect --format '{{range .RootFS.Layers}}{{println .}}{{end}}'` 的每一行）。

## 7. 网关侧要做的事（汇总）

1. `/healthz` 响应头加 `X-RST-Zabbix-Version: <运行版本>`（与 `GATEWAY_IMAGE_TAG` 一致；升级助手以此区分新旧版本）。
2. 读 `status.json` 展示升级助手在线状态（心跳 < 30 秒）和任务进度；写 `request.json` 发起升级（先确认无排队请求、无进行中任务、升级助手在线、目标版本更新）。
3. 离线上传按第 4 节写 inbox；在线升级前用第 6 节规则检查清单。
4. 按第 5 节审计任务结果。
