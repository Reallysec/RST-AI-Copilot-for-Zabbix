#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
# deploy.sh — one-command deployment for RST AI Copilot for Zabbix
#
# Run on the customer target host from the unpacked delivery bundle
# (RST-AI-Copilot-for-Zabbix-<version>/ from scripts/build-release.sh: compose files,
# .env.example and RST-AI-Copilot-for-Zabbix-images-<version>.tar), or from a source
# checkout (the gateway image is then built from the Dockerfile).
#
# A new install asks NOTHING (an upgrade shows the release notes and asks once). Everything an operator may not have at install time — the
# Zabbix address and token, the LLM endpoint and key, the license — is set
# afterwards in the web UI (Settings → Zabbix connection, AI settings, License).
# The script only does what needs no human input:
#   preflight → load images → generate .env (internal secrets, a random admin
#   password, the access address detected from this host) → start → install the
#   updater (when root) → print the URL and the admin password.
#
# Re-running it (e.g. a newer bundle) keeps an existing .env and its data.
#
# Target: bash 4+, Linux (Ubuntu / RHEL / CentOS / 麒麟 / 统信), Docker 24+,
# Compose v2. No internet required when images are bundled.
#
# NOTE: enterprise SSO (docker-compose.sso.yml) is not covered by this script.

set -uo pipefail

# ───────────────────────────── 颜色 / 输出 ─────────────────────────────
if [ -t 1 ] && command -v tput >/dev/null 2>&1 && tput setaf 1 >/dev/null 2>&1; then
  C_RED=$(tput setaf 1); C_GREEN=$(tput setaf 2); C_YELLOW=$(tput setaf 3)
  C_BLUE=$(tput setaf 4); C_BOLD=$(tput bold);   C_RESET=$(tput sgr0)
else
  C_RED=''; C_GREEN=''; C_YELLOW=''; C_BLUE=''; C_BOLD=''; C_RESET=''
fi

say()    { printf '%s\n' "$*"; }
ok()     { printf '  %s✓%s %s\n' "$C_GREEN" "$C_RESET" "$*"; }
warn()   { printf '  %s!%s %s\n' "$C_YELLOW" "$C_RESET" "$*"; }
err()    { printf '  %s✗%s %s\n' "$C_RED"   "$C_RESET" "$*" >&2; }
fail()   { err "$*"; REC_ERROR="${REC_ERROR:-$*}"; exit 1; }
banner() {
  local s='────────────────────────────────────────────────────────'
  printf '\n%s%s%s\n'  "$C_BLUE" "$s" "$C_RESET"
  printf '  %s%s%s\n' "$C_BOLD" "$*" "$C_RESET"
  printf '%s%s%s\n'   "$C_BLUE" "$s" "$C_RESET"
}

# ───────────────────────────── 参数 ─────────────────────────────
usage() {
  cat <<EOF
deploy.sh — 一键部署 RST AI Copilot for Zabbix(新装不需要输入;升级会先列出更新说明再询问)

用法: ./deploy.sh [--site "<域名或IP> ..."] [--yes] [--poc] [--help]

  --site  分析师访问用的域名/IP(空格分隔可写多个)。默认自动取本机 IP + 主机名 + localhost。
          同环境变量 RST_SITE_ADDRESS。已有 .env 时用它改访问地址。
  --yes   升级时不询问,直接继续(没有终端时也不询问)
  --poc   源码目录里起自带 Zabbix 7.0 的 PoC 栈(docker-compose.yml,无 TLS,勿对外)。

装完后在浏览器里配置:
  设置 → Zabbix 连接      Zabbix 地址和 API token
  AI 设置                 大模型地址、key、模型
  产品激活                可选,只有企业版需要;不激活就是社区版

要求(目标主机): bash 4+、Docker Engine 24+ 与 Docker Compose v2,
同目录下有 docker-compose.prod.yml / Caddyfile / .env.example。
离线交付:同目录有 RST-AI-Copilot-for-Zabbix-images-*.tar 时自动 docker load。
EOF
}

SITE_ARG="${RST_SITE_ADDRESS:-}"
POC=0; YES=0; CONFIRM_FROM=''; CONFIRM_TO=''
while [ $# -gt 0 ]; do
  case "$1" in
    --site) SITE_ARG="${2:?--site 需要一个值}"; shift 2 ;;
    --poc)  POC=1; shift ;;
    -y|--yes) YES=1; shift ;;
    --confirm-upgrade) CONFIRM_FROM="${2:?}"; CONFIRM_TO="${3:?}"; shift 3 ;;  # install.sh 用:只列说明并询问
    -h|--help) usage; exit 0 ;;
    *) usage >&2; fail "未知参数: $1" ;;
  esac
done

# ───────────────────────────── 工具函数 ─────────────────────────────
gen_hex_secret() {
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -hex 32
  elif [ -r /dev/urandom ]; then
    od -A n -t x1 -N 32 /dev/urandom | tr -d ' \n'
  else
    fail "无 openssl 也无 /dev/urandom,无法生成密钥"
  fi
}

gen_password() {  # 16 位字母数字,没有容易抄错的符号
  local pw=''
  while [ "${#pw}" -lt 16 ]; do
    pw="$pw$(head -c 64 /dev/urandom | LC_ALL=C tr -dc 'A-HJ-NP-Za-km-z2-9')"
  done
  printf '%s' "${pw:0:16}"
}

detect_ip() {  # 默认路由出口的 IPv4;离线主机常没有默认路由,再找第一块物理网卡的 IPv4
  local ip=''
  if command -v ip >/dev/null 2>&1; then
    ip=$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "src") { print $(i + 1); exit }}')
    # 跳过 Docker / k8s / 虚拟机的桥和隧道网卡:它们的地址分析师访问不到。
    [ -n "$ip" ] || ip=$(ip -4 -o addr show scope global 2>/dev/null \
      | awk '$2 !~ /^(docker|br-|veth|virbr|cni|flannel|cali|vxlan|kube|tun|tap)/ { sub(/\/.*/, "", $4); print $4; exit }')
  fi
  # 没有 ip 命令:hostname -I 不带网卡名,至少只取 IPv4、跳过 Docker 默认桥和链路本地地址。
  [ -n "$ip" ] || ip=$(hostname -I 2>/dev/null | tr ' ' '\n' \
    | awk '/^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$/ && !/^172\.17\./ && !/^169\.254\./ { print; exit }')
  printf '%s' "$ip"
}

default_site() {  # "<IP> <主机名> localhost",去重去空
  local ip host out=''
  ip=$(detect_ip)
  host=$(hostname 2>/dev/null || true)
  for a in "$ip" "$host" localhost; do
    [ -n "$a" ] || continue
    case " $out " in *" $a "*) continue ;; esac
    out="${out:+$out }$a"
  done
  printf '%s' "$out"
}

bundled_tag() {  # 交付包里离线镜像的版本(源码目录里为空)
  ls RST-AI-Copilot-for-Zabbix-images-*.tar 2>/dev/null | head -1 | sed -n 's/^RST-AI-Copilot-for-Zabbix-images-\(.*\)\.tar$/\1/p'
}

gateway_tag() {  # 本包版本 > .env 里升级写的 tag > compose 里的默认值
  local tag
  tag=$(bundled_tag)
  [ -n "$tag" ] || tag=$(grep -E '^GATEWAY_IMAGE_TAG=' .env 2>/dev/null | tail -1 | cut -d= -f2-)
  printf '%s' "${tag:-$(sed -n 's/.*GATEWAY_IMAGE_TAG:-\([0-9][^}]*\)}.*/\1/p' docker-compose.prod.yml | head -1)}"
}

ensure_gateway_image() {  # 交付包里镜像已 load;源码目录里没有就用 Dockerfile 现场构建
  local tag; tag=$(gateway_tag)
  docker image inspect "rst-ai-copilot-for-zabbix-gateway:$tag" >/dev/null 2>&1 && return 0
  [ -f Dockerfile ] || fail "没有镜像 rst-ai-copilot-for-zabbix-gateway:$tag,也没有 Dockerfile 可构建 —— 确认交付包里的 RST-AI-Copilot-for-Zabbix-images-*.tar 已加载"
  say "构建镜像 rst-ai-copilot-for-zabbix-gateway:$tag ..."
  docker build -t "rst-ai-copilot-for-zabbix-gateway:$tag" . || fail "docker build 失败"
}

admin_password_hash() {  # 用网关镜像自己算 hash,和登录时的算法一致
  docker run --rm -e PW="$1" "rst-ai-copilot-for-zabbix-gateway:$(gateway_tag)" \
    python -c 'import os,sys; from backend.session_auth import hash_password; sys.stdout.write(hash_password(os.environ["PW"]))'
}

escape_compose_dollars() {  # the hash has $; compose needs them doubled
  printf '%s' "$1" | sed 's/\$/\$\$/g'
}

set_env() {  # set_env KEY VALUE — 改 .env 里的一行,没有就追加
  local k="$1" v="$2" tmp
  tmp=$(mktemp) || fail "mktemp 失败"
  grep -vE "^$k=" .env > "$tmp" || true
  printf '%s=%s\n' "$k" "$v" >> "$tmp"
  cat "$tmp" > .env && rm -f "$tmp"
}

# ───────────────────────────── 更新记录 ─────────────────────────────
# 重跑新版本交付包 = 一次升级,在 .rst-update/public/history.jsonl 记一行(升级助手和
# rst-update.sh 写同一个文件),更新页上能看到。全新安装和重装同一版本不记。
HISTORY='.rst-update/public/history.jsonl'
# 没成功的升级留下 "<from> <to>":.env 里的版本号已经改了,重跑时靠它知道原来是哪一版。
PENDING='.rst-update/installer-pending'
REC_FROM=''; REC_TO=''; REC_STARTED=''; REC_ERROR=''; REC_RUNNING=''
now_iso()    { date -u +%Y-%m-%dT%H:%M:%SZ; }
clean_json() { printf '%s' "$1" | tr -d '"\\\000-\037'; }

installed_version() {  # 升级前的版本:install.sh 传入 > .env > 现有网关容器的镜像
  local v="${RST_FROM_VERSION:-}" c
  [ -n "$v" ] || v=$(grep -E '^GATEWAY_IMAGE_TAG=' .env 2>/dev/null | tail -1 | cut -d= -f2-)
  for c in rst-ai-copilot-for-zabbix-gateway rst-zabbix-ai-copilot-gateway; do
    [ -n "$v" ] || v=$(docker inspect --format '{{.Config.Image}}' "$c" 2>/dev/null | sed 's/.*://')
  done
  printf '%s' "$v"
}

record_start() {
  mkdir -p "${HISTORY%/*}" || warn "建不了 ${HISTORY%/*},这次更新不会出现在更新记录里"
  [ -f .env ] && [ "$POC" = 0 ] || return 0
  local p_from='' p_to=''
  REC_FROM=$(installed_version); REC_TO=$(bundled_tag)
  [ ! -f "$PENDING" ] || read -r p_from p_to < "$PENDING" || true
  # 只认同一版的重跑。升级可能只是启动慢、后来自己好了,那时再升下一版就该从 .env 里的版本算起。
  [ -z "$p_from" ] || [ "$p_to" != "$REC_FROM" ] || [ "$p_to" != "$REC_TO" ] || REC_FROM=$p_from
  [[ "$REC_FROM" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] && [ -n "$REC_TO" ] && [ "$REC_FROM" != "$REC_TO" ] || return 0
  [ "${RST_UPGRADE_CONFIRMED:-}" = 1 ] || confirm_upgrade "$REC_FROM" "$REC_TO"
  printf '%s %s\n' "$REC_FROM" "$REC_TO" > "$PENDING" || true
  REC_RUNNING=$REC_FROM
  REC_STARTED=$(now_iso)
}

record_end() {  # succeeded|failed
  [ -n "$REC_STARTED" ] || return 0
  { printf '{"id":"%s","source":"installer","from":"%s","to":"%s","state":"%s","by":"%s","started_at":"%s","finished_at":"%s","error":"%s","running":"%s"}\n' \
      "installer-$(date +%s)-$$" "$REC_FROM" "$(clean_json "$REC_TO")" "$1" "$(clean_json "${SUDO_USER:-$(id -un)}")" \
      "$REC_STARTED" "$(now_iso)" "$(clean_json "$REC_ERROR")" "$REC_RUNNING" >> "$HISTORY" \
    && chmod 644 "$HISTORY"; } 2>/dev/null || warn "写不了 $HISTORY,这次更新不会出现在更新记录里"
  REC_STARTED=''
  [ "$1" != succeeded ] || rm -f "$PENDING"
}
# 中途退出(出错、Ctrl-C)= 失败。安装包升级不会自动回滚。
trap 'record_end failed' EXIT
trap 'REC_ERROR="${REC_ERROR:-安装被中断}"; exit 130' INT TERM

# release_notes <from> <to> <before|rest> — CHANGELOG.md sections of from < version <= to;
# "before" prints only their "Before you upgrade" parts, "rest" everything else.
release_notes() {
  tr -d '\r' < CHANGELOG.md 2>/dev/null | awk -v from="$1" -v to="$2" -v want="$3" '
    function gt(a, b,  x, y, i) {
      split(a, x, "."); split(b, y, ".")
      for (i = 1; i <= 3; i++) { if (x[i] + 0 > y[i] + 0) return 1; if (x[i] + 0 < y[i] + 0) return 0 }
      return 0 }
    /^## /  { on = 0; before = 0
              if (match($0, /[0-9]+\.[0-9]+\.[0-9]+/)) { v = substr($0, RSTART, RLENGTH); on = gt(v, from) && !gt(v, to) }
              if (on && want == "rest") print "\n" $0
              next }
    /^\[[^]]+\]: / { on = 0 }
    on && /^### / { before = ($0 ~ /升级前请注意|Before you upgrade/)
                   if (before && want == "before") { print "\n" $0 " (" v ")"; next } }
    on && before == (want == "before") { print }'
}
confirm_upgrade() {  # <from> <to> — 列出跳过的每一版说明并询问;取消时退出
  local notes before answer=''
  newer "$2" "$1" || return 0
  banner "从 $1 更新到 $2 / Upgrading $1 to $2"
  notes=$(release_notes "$1" "$2" rest); before=$(release_notes "$1" "$2" before)
  if [ -n "$notes$before" ]; then say "$notes"; else say "没有取到更新说明 / No release notes found"; fi
  # 放在最后、紧挨着问题:长说明的开头早就滚出屏幕了。
  [ -z "$before" ] || say "$before"
  # 没有终端(cron、配置管理工具)时不问。
  if [ "$YES" = 0 ] && [ -t 1 ] && { : < /dev/tty; } 2>/dev/null; then
    printf '\n继续更新？/ Continue? [y/N] '
    read -r answer < /dev/tty || answer=''
    case "$answer" in [Yy]*) ;; *) err "已取消,运行中的版本没有改动 / Cancelled, the running version was not changed"; exit 1 ;; esac
  fi
}
newer() { [ "$1" != "$2" ] && [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | tail -1)" = "$1" ]; }  # $1 > $2
if [ -n "$CONFIRM_FROM" ]; then confirm_upgrade "$CONFIRM_FROM" "$CONFIRM_TO"; exit 0; fi

# ───────────────────────────── 全局状态 ─────────────────────────────
COMPOSE_FILE='docker-compose.prod.yml'
SITE_ADDR=''
ADMIN_PW=''            # 只有这次新生成时才有值
PW_FILE='initial-admin-password.txt'

# ───────────────────────────── 步骤 ─────────────────────────────
preflight() {
  banner "[1/5] 预检"
  command -v docker >/dev/null 2>&1 || fail "未找到 docker。请先装 Docker Engine 24+,例如: curl -fsSL https://get.docker.com | sh"
  local dv
  dv=$(docker version --format '{{.Server.Version}}' 2>/dev/null) || \
    fail "docker daemon 不可达。确认 Docker 已起来,且当前用户能访问 docker socket(用 sudo 或加入 docker 组)。"
  ok "Docker $dv"

  docker compose version >/dev/null 2>&1 || \
    fail "未找到 docker compose v2(旧版 docker-compose 不支持)。"
  ok "Compose $(docker compose version --short 2>/dev/null)"

  local f
  for f in docker-compose.prod.yml Caddyfile .env.example; do
    [ -f "$f" ] && ok "$f" || fail "缺失:$f(确认在交付包或项目根目录运行)"
  done
  if [ "$POC" = 1 ]; then
    [ -f docker-compose.yml ] || fail "--poc 只能在源码目录用(交付包里没有 docker-compose.yml)"
    COMPOSE_FILE='docker-compose.yml'
  fi

  # ── machine-id —— 容器硬件指纹源(license 激活要用) ──
  # 挂进容器作 /etc/machine-id。千万别二次生成 —— 文件变 = 硬件指纹变 = license 要重激活。
  mkdir -p state
  if [ ! -s state/machine-id ]; then
    if command -v openssl >/dev/null 2>&1; then
      openssl rand -hex 16 > state/machine-id
    else
      head -c 16 /dev/urandom | od -A n -t x1 -N 16 | tr -d ' \n' > state/machine-id
    fi
    chmod 600 state/machine-id
    ok "生成 state/machine-id(容器硬件指纹源)"
  else
    ok "复用已有 state/machine-id"
  fi
}

load_images_if_present() {
  banner "[2/5] 镜像"
  shopt -s nullglob
  local tarballs=( RST-AI-Copilot-for-Zabbix-images-*.tar copilot-images*.tar.gz copilot-images*.tgz copilot-images*.tar )
  shopt -u nullglob
  if [ "${#tarballs[@]}" -eq 0 ]; then
    ok "未发现离线镜像包(将使用主机已有镜像 / 在线拉取 / 本地构建)"
    return 0
  fi
  local t=${tarballs[0]}
  say "发现离线包 ${C_BOLD}$t${C_RESET},加载中..."
  if [[ "$t" =~ \.(gz|tgz)$ ]]; then
    gunzip -c "$t" | docker load || fail "docker load 失败"
  else
    docker load < "$t"               || fail "docker load 失败"
  fi
  ok "镜像加载完毕"
}

write_env() {
  banner "[3/5] 配置"
  if [ -f .env ]; then
    ok "保留已有 .env(重装 / 升级不动现有配置和数据)"
    # PoC 栈的 .env 没有 CADDY_SITE_ADDRESS。源码目录里不带 --poc 重跑时,
    # 接着起 PoC 栈,而不是拿它去起生产栈(compose 会因缺访问地址直接失败)。
    if [ "$COMPOSE_FILE" = 'docker-compose.prod.yml' ] && [ -z "$SITE_ARG" ] \
        && [ -f docker-compose.yml ] && ! grep -qE '^CADDY_SITE_ADDRESS=.' .env; then
      COMPOSE_FILE='docker-compose.yml'
      ok "已有 .env 是 PoC 栈的,继续用 docker-compose.yml(要改成生产栈: ./deploy.sh --site \"<域名或IP>\")"
    fi
    # 生产栈的 .env 缺访问地址(手工改过或很老的部署):补上,否则 compose 起不来。
    if [ "$COMPOSE_FILE" = 'docker-compose.prod.yml' ] && [ -z "$SITE_ARG" ] \
        && ! grep -qE '^CADDY_SITE_ADDRESS=.' .env; then
      SITE_ARG=$(default_site)
      SITE_ARG="${SITE_ARG:-localhost}"
      warn ".env 里没有访问地址,自动填 $SITE_ARG(不对的话: ./deploy.sh --site \"<域名或IP>\")"
    fi
    if [ -n "$SITE_ARG" ] && [ "$COMPOSE_FILE" = 'docker-compose.prod.yml' ]; then
      set_env CADDY_SITE_ADDRESS "$SITE_ARG"
      set_env CADDY_DEFAULT_SNI "${SITE_ARG%% *}"
      ok "访问地址改为 $SITE_ARG"
    fi
    # 2.1.0 及更早没有 CADDY_DEFAULT_SNI:compose 拿整串访问地址当 default_sni,
    # 填了多个名字时 Caddy 起不来。补成第一个名字。
    if [ "$COMPOSE_FILE" = 'docker-compose.prod.yml' ] && ! grep -qE '^CADDY_DEFAULT_SNI=.' .env; then
      local site_now
      site_now=$(grep -E '^CADDY_SITE_ADDRESS=' .env | tail -1 | cut -d= -f2- || true)
      if [ "${site_now% *}" != "$site_now" ]; then
        set_env CADDY_DEFAULT_SNI "${site_now%% *}"
        ok "补上 CADDY_DEFAULT_SNI=${site_now%% *}"
      fi
    fi
    # 2.0.0 之前的部署可能没写管理员密码 hash:出厂密码只能从本机登录,浏览器进不来。
    # 补一个随机密码。网关只在 admin 还是出厂密码时才用它(user_db.py),改过的不受影响。
    if [ "$COMPOSE_FILE" = 'docker-compose.prod.yml' ] && ! grep -qE '^RST_ADMIN_PASSWORD_HASH=.' .env; then
      local admin_hash
      ensure_gateway_image
      ADMIN_PW=$(gen_password)
      admin_hash=$(admin_password_hash "$ADMIN_PW")
      [[ "$admin_hash" == *\$* ]] || fail "算不出管理员密码 hash(网关镜像加载了吗?)"
      set_env RST_ADMIN_PASSWORD_HASH "$(escape_compose_dollars "$admin_hash")"
      ( umask 077; printf 'admin\n%s\n' "$ADMIN_PW" > "$PW_FILE" )
      ok "补上管理员初始密码(admin 还在用出厂密码时生效)"
    fi
    SITE_ADDR=$(grep -E '^CADDY_SITE_ADDRESS=' .env | tail -1 | cut -d= -f2- || true)
    return 0
  fi

  SITE_ADDR="${SITE_ARG:-$(default_site)}"
  [ -n "$SITE_ADDR" ] || SITE_ADDR=localhost
  local gateway_secret admin_token admin_hash=''
  gateway_secret=$(gen_hex_secret)
  admin_token=$(gen_hex_secret)
  if [ "$COMPOSE_FILE" = 'docker-compose.prod.yml' ]; then
    ensure_gateway_image
    ADMIN_PW=$(gen_password)
    admin_hash=$(admin_password_hash "$ADMIN_PW")
    [[ "$admin_hash" == *\$* ]] || fail "算不出管理员密码 hash(网关镜像加载了吗?)"
  fi

  umask 077
  {
    echo "# Generated by deploy.sh on $(date '+%Y-%m-%d %H:%M:%S')."
    echo "# Zabbix、大模型、license 都在网页里配置(设置 → Zabbix 连接 / AI 设置 / 许可证),"
    echo "# 不用写在这里。这里写了的话,网页里保存过的配置优先。"
    echo ""
    echo "# ── 网关内部密钥(自动生成,不要外传)──"
    echo "RST_GATEWAY_SHARED_SECRET=$gateway_secret"
    echo "RST_ADMIN_TOKEN=$admin_token"
    if [ -n "$admin_hash" ]; then
      echo ""
      echo "# ── 管理员 admin 的初始密码(登录后在「账号」里改;改过之后这一行不再起作用)──"
      echo "# hash 里有 \$,compose 读 .env 会当变量展开,所以写成 \$\$。"
      echo "RST_ADMIN_PASSWORD_HASH=$(escape_compose_dollars "$admin_hash")"
    fi
    # PoC 栈没有 Caddy,不写访问地址:重跑时靠「没有 CADDY_SITE_ADDRESS」认出这是 PoC 的 .env。
    if [ "$COMPOSE_FILE" = 'docker-compose.prod.yml' ]; then
      echo ""
      echo "# ── 访问地址(Caddy 自签证书签发给这些名字;换地址: ./deploy.sh --site \"<域名或IP>\")──"
      echo "CADDY_SITE_ADDRESS=$SITE_ADDR"
      echo "CADDY_DEFAULT_SNI=${SITE_ADDR%% *}"
    fi
    echo ""
    echo "# ── 审计(落 gateway_state 卷的 audit.db)──"
    echo "RST_AUDIT_ENABLED=true"
    echo ""
    echo "# ── 可选(按需取消注释;Zabbix / LLM 也能写在这里,但推荐在网页里配)──"
    echo "# ZABBIX_URL=https://zabbix.corp.local/api_jsonrpc.php"
    echo "# ZABBIX_TOKEN="
    echo "# LLM_BASE_URL=https://ark.cn-beijing.volces.com/api/v3"
    echo "# LLM_API_KEY="
    echo "# LLM_MODEL="
    echo "# LLM_TIMEOUT_S=180"
  } > .env
  chmod 600 .env
  if [ -n "$ADMIN_PW" ]; then
    printf 'admin\n%s\n' "$ADMIN_PW" > "$PW_FILE"
    chmod 600 "$PW_FILE"
  fi
  umask 022
  ok ".env 已生成(权限 600)"
  [ "$COMPOSE_FILE" = 'docker-compose.prod.yml' ] || return 0
  ok "访问地址:$SITE_ADDR"
  if [ -z "$SITE_ARG" ]; then
    warn "访问地址是自动检测的,证书只签给这些名字;分析师用别的地址会看到 421。"
    warn "不对的话重跑: ./deploy.sh --site \"<分析师用的域名或IP> ...\""
  fi
}

start_stack() {
  banner "[4/5] 启动"
  local -a extra_args=()
  if [ "$COMPOSE_FILE" = 'docker-compose.prod.yml' ]; then
    # 重跑新版本交付包时,.env 里升级写过的旧 GATEWAY_IMAGE_TAG 跟到本包版本。
    local bundled
    bundled=$(bundled_tag)
    if [ -n "$bundled" ] && grep -q '^GATEWAY_IMAGE_TAG=' .env 2>/dev/null; then
      sed -i "s/^GATEWAY_IMAGE_TAG=.*/GATEWAY_IMAGE_TAG=$bundled/" .env
    fi
    ensure_gateway_image
    # Caddyfile 是绑定挂载,compose 看不到它的内容;caddy 只在启动时读一次。
    # 把内容哈希放进 caddy 的环境变量,文件一变 up -d 就重建 caddy(换文件或原地改都算)。
    set_env RST_CADDYFILE_SHA "$(sha256sum Caddyfile | cut -c1-16)"
  else
    extra_args+=(--build)
  fi

  REC_RUNNING=''   # 从这里起不再确定跑的是哪个版本
  say "docker compose -f $COMPOSE_FILE up -d ${extra_args[*]}"
  docker compose -f "$COMPOSE_FILE" up -d "${extra_args[@]}" \
    || fail "docker compose up 失败 —— 查 'docker compose -f $COMPOSE_FILE logs'"

  say "等待服务 healthy(最多 90s)..."
  local i healthy=0 statuses bad total
  for i in $(seq 1 45); do
    statuses=$(docker compose -f "$COMPOSE_FILE" ps --format '{{.Service}} {{.Health}} {{.State}}' 2>/dev/null)
    total=$(printf '%s\n' "$statuses" | grep -c . || true)
    bad=$(printf '%s\n' "$statuses" \
      | awk 'NF >= 3 && ($3 != "running" || ($2 != "healthy" && $2 != ""))' | wc -l)
    if [ "$total" -gt 0 ] && [ "$bad" = '0' ]; then healthy=1; break; fi
    sleep 2
  done
  if [ "$healthy" = '1' ]; then
    ok "全部服务 running / healthy"
    REC_RUNNING=$REC_TO
    record_end succeeded
  else
    REC_ERROR='新版本启动后 90 秒内没有全部就绪'
    record_end failed
    warn "部分服务尚未 healthy —— 查 'docker compose -f $COMPOSE_FILE logs gateway'"
  fi
}

install_updater() {
  banner "[5/5] 升级助手"
  if [ ! -x ./install-updater.sh ]; then
    ok "本目录没有 install-updater.sh,跳过"
    return 0
  fi
  if [ "$(id -u)" = '0' ] && command -v systemctl >/dev/null 2>&1; then
    if RST_ZABBIX_COMPOSE_FILE="$COMPOSE_FILE" ./install-updater.sh "$PWD"; then
      ok "升级助手已安装(「设置 → 版本更新」可一键更新)"
    else
      warn "升级助手安装失败 —— 之后可以执行: sudo ./install-updater.sh"
    fi
  else
    warn "未以 root 运行,跳过。要用网页一键更新,请执行: sudo ./install-updater.sh"
  fi
}

summary() {
  banner "${C_GREEN}部署完成${C_RESET}"
  say ""
  if [ "$COMPOSE_FILE" = 'docker-compose.prod.yml' ]; then
    local a
    say "${C_BOLD}浏览器打开${C_RESET}(自签证书,首次需要点「继续访问」):"
    for a in $SITE_ADDR; do say "    https://$a/v2/"; done
    say ""
    say "${C_BOLD}登录${C_RESET}:"
    if [ -n "$ADMIN_PW" ]; then
      say "    账号 admin"
      say "    密码 ${C_BOLD}$ADMIN_PW${C_RESET}"
      say "    (也存在 $PWD/$PW_FILE;登录后请在「账号」里改密码,然后删掉这个文件。"
      say "     老部署里 admin 已经改过密码的,继续用改过的)"
    elif [ -s "$PW_FILE" ]; then
      say "    初始账号密码见 $PWD/$PW_FILE(如果已经改过密码,用改过的)"
    else
      say "    沿用原来的账号密码"
    fi
  else
    say "    http://localhost:18765/v2/     (网关,PoC 无认证)"
    say "    http://localhost:8080          (自带 Zabbix,Admin / zabbix)"
  fi
  say ""
  say "${C_BOLD}接下来在网页里${C_RESET}:"
  say "    1. 设置 → Zabbix 连接:填 Zabbix 地址和 API token,点「测试」再保存"
  say "    2. AI 设置:添加大模型(地址、key、模型)"
  say "    3. 产品激活:可选,只有企业版需要;不激活就是社区版"
  say ""
  say "${C_BOLD}排障${C_RESET}: docker compose -f $COMPOSE_FILE logs gateway"
  say ""
}

# ───────────────────────────── main ─────────────────────────────
banner "${C_BOLD}RST AI Copilot for Zabbix${C_RESET} — 一键部署"
preflight
record_start
load_images_if_present
write_env
start_stack
install_updater
summary
