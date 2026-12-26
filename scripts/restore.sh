#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
# restore.sh — restore RST AI Copilot for Zabbix state from a backup.sh archive.
#
# Restores the gateway_state volume AND the ./state/machine-id fingerprint
# anchor. The anchor MUST match the one present at license activation, or the
# license will be rejected as bound to different hardware.
#
# Usage:  bash scripts/restore.sh <gateway-state-*.tar.gz> [machine-id-file]
#         COMPOSE_FILE=docker-compose.prod.yml bash scripts/restore.sh ...
#
# Stops the stack, wipes + repopulates the volume, restores the anchor, restarts.

set -euo pipefail

ARCHIVE="${1:-}"
MACHINE_ID="${2:-}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
VOLUME="${VOLUME:-}"

say() { printf '%s\n' "$*"; }
fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

# Disable MSYS/Git-Bash path conversion (no-op on Linux, the real target OS).
export MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'

[ -n "$ARCHIVE" ] || fail "usage: restore.sh <gateway-state-*.tar.gz> [machine-id-file]"
[ -f "$ARCHIVE" ] || fail "archive not found: $ARCHIVE"
command -v docker >/dev/null 2>&1 || fail "docker not found"

# Helper image = the gateway image itself (python:slim, has tar/gzip): an
# offline host has no alpine. Same tag choice as backup.sh / deploy.sh.
gateway_image() {
  local tag
  tag=$(ls RST-AI-Copilot-for-Zabbix-images-*.tar 2>/dev/null | head -1 | sed -n 's/^RST-AI-Copilot-for-Zabbix-images-\(.*\)\.tar$/\1/p')
  [ -n "$tag" ] || tag=$(grep -E '^GATEWAY_IMAGE_TAG=' .env 2>/dev/null | tail -1 | cut -d= -f2- || true)
  [ -n "$tag" ] || tag=$(sed -n 's/.*GATEWAY_IMAGE_TAG:-\([0-9][^}]*\)}.*/\1/p' "$COMPOSE_FILE" 2>/dev/null | head -1)
  printf 'rst-ai-copilot-for-zabbix-gateway:%s' "$tag"
}
IMAGE="${IMAGE:-$(gateway_image)}"
docker image inspect "$IMAGE" >/dev/null 2>&1 || fail "image not found: $IMAGE — run from the install directory, or set IMAGE=<gateway image>"

# Auto-pair the machine-id file if not given (machine-id-<stamp> next to archive).
if [ -z "$MACHINE_ID" ]; then
  stamp=$(basename "$ARCHIVE" | sed -E 's/^gateway-state-(.*)\.tar\.gz$/\1/')
  cand="$(dirname "$ARCHIVE")/machine-id-$stamp"
  [ -f "$cand" ] && MACHINE_ID="$cand"
fi

# Resolve the volume: running gateway container's /app/state mount first
# (unambiguous with sibling products), else an unambiguous name scan.
if [ -z "$VOLUME" ]; then
  cid=$(docker compose -f "$COMPOSE_FILE" ps -q gateway 2>/dev/null | head -n1 || true)
  [ -n "$cid" ] && VOLUME=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/app/state"}}{{.Name}}{{end}}{{end}}' "$cid" 2>/dev/null || true)
fi
if [ -z "$VOLUME" ]; then
  matches=$(docker volume ls --format '{{.Name}}' | grep -E '_gateway_state$' || true)
  n=$(printf '%s\n' "$matches" | grep -c . || true)
  [ "$n" -eq 1 ] || fail "cannot pick gateway_state volume (found: ${matches:-none}) — set VOLUME=<name>"
  VOLUME="$matches"
fi

BACKUP_DIR="$(cd "$(dirname "$ARCHIVE")" && pwd)"
BACKUP_NAME="$(basename "$ARCHIVE")"

# Read the whole archive before anything is stopped or wiped: a truncated or wrong
# file must not cost the state that is still there.
docker run --rm -v "$BACKUP_DIR":/backup:ro "$IMAGE" tar tzf "/backup/$BACKUP_NAME" >/dev/null 2>&1 \
  || fail "archive is damaged or not a tar.gz: $ARCHIVE — nothing was changed"

say "Restore plan:"
say "  archive     : $ARCHIVE"
say "  machine-id  : ${MACHINE_ID:-<none — WILL NOT restore anchor>}"
say "  volume      : $VOLUME"
say "  compose     : $COMPOSE_FILE"
printf 'Proceed? [y/N]: '
read -r ans
case "${ans,,}" in y|yes) ;; *) fail "aborted" ;; esac

say "Stopping stack (volume preserved)..."
docker compose -f "$COMPOSE_FILE" down 2>/dev/null || say "  (stack not running — continuing)"

if [ -n "$MACHINE_ID" ] && [ -f "$MACHINE_ID" ]; then
  mkdir -p state
  cp "$MACHINE_ID" state/machine-id
  chmod 600 state/machine-id
  say "Restored ./state/machine-id"
else
  say "WARN: no machine-id restored — if it differs from activation, license will re-activation-fail"
fi

say "Wiping + repopulating volume '$VOLUME'..."
docker run --rm \
  -v "$VOLUME":/data \
  -v "$BACKUP_DIR":/backup:ro \
  "$IMAGE" sh -c 'rm -rf /data/* /data/..?* /data/.[!.]* 2>/dev/null; tar xzf "/backup/$1" -C /data' sh "$BACKUP_NAME"

say "Starting stack..."
docker compose -f "$COMPOSE_FILE" up -d

say "Done. Verify: curl -k https://<host>/api/license/status  → expect valid"
