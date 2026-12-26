#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
# install-updater.sh — install/refresh the one-click upgrade helper (rst-zabbix-updater,
# a root systemd service) for the RST AI Copilot for Zabbix installed in DIR.
#
#   cd <install dir> && sudo ./install-updater.sh
#   sudo ./install-updater.sh [--compose FILE[:FILE...]] [DIR]
#
#   DIR        the install directory holding .env and the compose file (default: $PWD)
#   --compose  compose file(s) the stack runs with, ':'-separated, relative to DIR; written
#              into the unit as RST_ZABBIX_COMPOSE_FILE. Default: $RST_ZABBIX_COMPOSE_FILE,
#              else docker-compose.prod.yml if it exists, else docker-compose.sso.yml.
#
# Environment:
#   RST_ZABBIX_COMPOSE_FILE  same as --compose (the flag wins)
#   UPDATER_BIN              updater binary to install (default: rst-zabbix-updater next to
#                            this script; otherwise it is copied out of the installed gateway
#                            image rst-ai-copilot-for-zabbix-gateway:$GATEWAY_IMAGE_TAG, which
#                            ships it in /usr/local/share/rst-zabbix/deploy/).
#
# Both compose files bind-mount DIR/updater at /var/lib/rst-zabbix/updater in the gateway.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
BIN_DST=/usr/local/libexec/rst-zabbix/rst-zabbix-updater
UNIT_DST=/etc/systemd/system/rst-zabbix-updater.service
IMAGE_REPO=rst-ai-copilot-for-zabbix-gateway
DEPLOY_IN_IMAGE=/usr/local/share/rst-zabbix/deploy

say()  { printf '[install-updater] %s\n' "$*"; }
fail() { printf '[install-updater] 错误：%s\n' "$*" >&2; exit 1; }

COMPOSE_FILE=${RST_ZABBIX_COMPOSE_FILE:-}
DIR_ARG=
while [ $# -gt 0 ]; do
  case "$1" in
    --compose)   [ $# -ge 2 ] || fail "--compose 需要参数"; COMPOSE_FILE=$2; shift 2 ;;
    --compose=*) COMPOSE_FILE=${1#--compose=}; shift ;;
    -h|--help)   sed -n '4,22p' "$0"; exit 0 ;;
    -*)          fail "未知参数：$1" ;;
    *)           [ -z "$DIR_ARG" ] || fail "只能指定一个安装目录"; DIR_ARG=$1; shift ;;
  esac
done

[ "$(id -u)" -eq 0 ] || fail "请以 root 执行：sudo $0 ${DIR_ARG}"
command -v systemctl >/dev/null 2>&1 || fail "未找到 systemd，无法安装升级助手（仍可用离线交付包手动升级）"
command -v docker >/dev/null 2>&1 || fail "未找到 docker"

DIR=$(cd "${DIR_ARG:-$PWD}" && pwd)
case "$DIR" in
  *[!A-Za-z0-9._/-]*) fail "安装目录路径只能包含字母、数字和 . _ / -：$DIR" ;;
esac
[ -f "$DIR/.env" ] || fail "$DIR 下没有 .env（请在网关的安装目录执行，或把安装目录作为参数）"

if [ -z "$COMPOSE_FILE" ]; then
  if   [ -f "$DIR/docker-compose.prod.yml" ]; then COMPOSE_FILE=docker-compose.prod.yml
  elif [ -f "$DIR/docker-compose.sso.yml" ];  then COMPOSE_FILE=docker-compose.sso.yml
  else fail "$DIR 下既没有 docker-compose.prod.yml 也没有 docker-compose.sso.yml（可用 --compose 指定）"
  fi
fi
case "$COMPOSE_FILE" in
  *[!A-Za-z0-9._/:-]*) fail "compose 文件名含非法字符：$COMPOSE_FILE" ;;
esac
IFS=':' read -r -a compose_files <<< "$COMPOSE_FILE"
for f in "${compose_files[@]}"; do
  case "$f" in /*) p=$f ;; *) p=$DIR/$f ;; esac
  [ -f "$p" ] || fail "找不到 compose 文件 $p"
done

# Installed gateway version: GATEWAY_IMAGE_TAG in .env, else the compose default.
gateway_tag() {
  local tag
  tag=$(grep -E '^GATEWAY_IMAGE_TAG=' "$DIR/.env" | tail -1 | cut -d= -f2- | tr -d '"'"'"' \r')
  [ -n "$tag" ] || tag=$(sed -n 's/.*GATEWAY_IMAGE_TAG:-\([0-9][^}]*\)}.*/\1/p' "$DIR/${compose_files[0]}" | head -1)
  printf '%s' "$tag"
}

tmp=$(mktemp -d)
cname="rst-zabbix-updater-install-$$"
trap 'docker rm -f "$cname" >/dev/null 2>&1 || true; rm -rf "$tmp"' EXIT
created=
# from_image FILE: copy FILE out of the installed gateway image's deploy dir into $tmp.
from_image() {
  if [ -z "$created" ]; then
    local tag img
    tag=$(gateway_tag)
    [ -n "$tag" ] || fail "无法确定已安装的网关版本（.env 中没有 GATEWAY_IMAGE_TAG）"
    img="$IMAGE_REPO:$tag"
    docker image inspect "$img" >/dev/null 2>&1 || fail "本机没有镜像 $img，也没有随包的 rst-zabbix-updater"
    docker rm -f "$cname" >/dev/null 2>&1 || true
    docker create --name "$cname" "$img" >/dev/null || fail "docker create $img 失败"
    created=$img
  fi
  docker cp "$cname:$DEPLOY_IN_IMAGE/$1" "$tmp/$1" >/dev/null 2>&1
}

BIN=${UPDATER_BIN:-}
if [ -z "$BIN" ] && [ -f "$HERE/rst-zabbix-updater" ]; then
  BIN=$HERE/rst-zabbix-updater
fi
if [ -z "$BIN" ]; then
  from_image rst-zabbix-updater \
    || fail "镜像 $created 中没有升级助手（该版本不支持一键升级，请先用离线交付包升级到新版本）"
  BIN=$tmp/rst-zabbix-updater
  say "使用镜像 $created 中的升级助手"
fi
[ -s "$BIN" ] || fail "升级助手文件为空或不存在：$BIN"

UNIT_SRC=$HERE/rst-zabbix-updater.service
# Optional (subshell: a missing image must not abort, the built-in copy below follows).
if [ ! -f "$UNIT_SRC" ] && (from_image rst-zabbix-updater.service) 2>/dev/null; then
  UNIT_SRC=$tmp/rst-zabbix-updater.service
fi
if [ ! -f "$UNIT_SRC" ]; then
  # Same unit as updater/deploy/rst-zabbix-updater.service, for a standalone copy of this script.
  UNIT_SRC=$tmp/rst-zabbix-updater.service
  cat > "$UNIT_SRC" <<'UNIT'
[Unit]
Description=RST AI Copilot for Zabbix upgrade helper
After=docker.service network-online.target
Wants=docker.service network-online.target

[Service]
Environment=RST_ZABBIX_COMPOSE_FILE=@COMPOSE_FILE@
ExecStart=/usr/local/libexec/rst-zabbix/rst-zabbix-updater -dir @INSTALL_DIR@
#Environment=HTTPS_PROXY=http://proxy.example.com:3128
Restart=always
RestartSec=5
TimeoutStopSec=20min
KillMode=process

[Install]
WantedBy=multi-user.target
UNIT
fi

# The shared directory must exist before the gateway's bind mount (the helper prepares
# spool/ itself on start).
mkdir -p "$DIR/updater"
chmod 755 "$DIR/updater"

install -D -m 755 "$BIN" "$BIN_DST.new"
mv -f "$BIN_DST.new" "$BIN_DST"
sed -e "s#@INSTALL_DIR@#$DIR#g" -e "s#@COMPOSE_FILE@#$COMPOSE_FILE#g" "$UNIT_SRC" > "$UNIT_DST"
chmod 644 "$UNIT_DST"
systemctl daemon-reload
systemctl enable rst-zabbix-updater >/dev/null 2>&1
systemctl restart rst-zabbix-updater
say "升级助手 $("$BIN_DST" -version 2>/dev/null || echo '?') 已安装并启动：$BIN_DST（systemctl status rst-zabbix-updater）"
say "安装目录 $DIR，compose 文件 $COMPOSE_FILE"
