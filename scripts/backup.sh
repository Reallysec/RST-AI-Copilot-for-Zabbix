#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
# backup.sh — back up the RST AI Copilot for Zabbix persistent state.
#
# Everything the product persists lives in ONE named volume (gateway_state:
# config / license.key / audit.db / kb_store.json / server_guid) plus
# the host-side fingerprint anchor ./state/machine-id. This script tars both.
# The customer's Zabbix holds NO product data — nothing to snapshot there.
#
# Usage:  bash scripts/backup.sh [OUT_DIR]        (default ./backups)
#         RETENTION_DAYS=30 bash scripts/backup.sh /backup/rst-copilot
#
# Cron (daily 02:00):
#   0 2 * * * cd /opt/rst-zbx-copilot && bash scripts/backup.sh /backup/rst-copilot >> /var/log/rst-backup.log 2>&1

set -euo pipefail
umask 077  # the archive holds password hashes, API keys and tokens

OUT_DIR="${1:-./backups}"
RETENTION_DAYS="${RETENTION_DAYS:-30}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
# Volume name = "<compose project>_gateway_state". Auto-detected from the running
# gateway container's /app/state mount; override with VOLUME=... if the stack is
# down (then it falls back to the *_gateway_state volume, erroring if ambiguous).
VOLUME="${VOLUME:-}"

# Disable MSYS/Git-Bash path conversion so container paths like /backup and /data
# are passed to `docker run` verbatim (no-op on Linux, the real target OS).
export MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'

ts() { date +%Y%m%d-%H%M%S; }
say() { printf '%s\n' "$*"; }
fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

command -v docker >/dev/null 2>&1 || fail "docker not found"

# Helper image = the gateway image itself (python:slim, has tar/gzip): an
# offline host has no alpine. Tag picked as deploy.sh's gateway_tag does:
# bundled image tar > GATEWAY_IMAGE_TAG in .env > the compose default.
# Override with IMAGE=<name:tag>.
gateway_image() {
  local tag
  tag=$(ls RST-AI-Copilot-for-Zabbix-images-*.tar 2>/dev/null | head -1 | sed -n 's/^RST-AI-Copilot-for-Zabbix-images-\(.*\)\.tar$/\1/p')
  [ -n "$tag" ] || tag=$(grep -E '^GATEWAY_IMAGE_TAG=' .env 2>/dev/null | tail -1 | cut -d= -f2- || true)
  [ -n "$tag" ] || tag=$(sed -n 's/.*GATEWAY_IMAGE_TAG:-\([0-9][^}]*\)}.*/\1/p' "$COMPOSE_FILE" 2>/dev/null | head -1)
  printf 'rst-ai-copilot-for-zabbix-gateway:%s' "$tag"
}
IMAGE="${IMAGE:-$(gateway_image)}"
docker image inspect "$IMAGE" >/dev/null 2>&1 || fail "image not found: $IMAGE — run from the install directory, or set IMAGE=<gateway image>"

# Resolve the volume. Prefer the running gateway container's /app/state mount —
# unambiguous even when several *_gateway_state volumes exist (e.g. sibling
# products). Fall back to a volume-name scan only if the stack is down.
if [ -z "$VOLUME" ]; then
  cid=$(docker compose -f "$COMPOSE_FILE" ps -q gateway 2>/dev/null | head -n1 || true)
  if [ -n "$cid" ]; then
    VOLUME=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/app/state"}}{{.Name}}{{end}}{{end}}' "$cid" 2>/dev/null || true)
  fi
fi
if [ -z "$VOLUME" ]; then
  matches=$(docker volume ls --format '{{.Name}}' | grep -E '_gateway_state$' || true)
  n=$(printf '%s\n' "$matches" | grep -c . || true)
  [ "$n" -eq 1 ] || fail "cannot pick gateway_state volume (found: ${matches:-none}) — start the stack, or set VOLUME=<name>"
  VOLUME="$matches"
fi
docker volume inspect "$VOLUME" >/dev/null 2>&1 || fail "volume not found: $VOLUME"

mkdir -p "$OUT_DIR"
STAMP=$(ts)
ARCHIVE="$OUT_DIR/gateway-state-$STAMP.tar.gz"

say "Backing up volume '$VOLUME' → $ARCHIVE"
# Written by this shell, not the container: the file then belongs to whoever runs the
# backup. The final name appears only once the archive is complete.
docker run --rm -v "$VOLUME":/data:ro "$IMAGE" tar czf - -C /data . > "$ARCHIVE.part" \
  || { rm -f "$ARCHIVE.part"; fail "backup failed"; }
mv "$ARCHIVE.part" "$ARCHIVE"

# Fingerprint anchor — small but critical (losing it = license re-activation).
if [ -f state/machine-id ]; then
  cp state/machine-id "$OUT_DIR/machine-id-$STAMP"
  say "Saved fingerprint anchor → $OUT_DIR/machine-id-$STAMP"
else
  say "WARN: ./state/machine-id not found — skipping (are you in the project root?)"
fi

# Retention — prune backups older than RETENTION_DAYS.
if [ "$RETENTION_DAYS" -gt 0 ] 2>/dev/null; then
  find "$OUT_DIR" -maxdepth 1 -type f \
    \( -name 'gateway-state-*.tar.gz' -o -name 'machine-id-*' \) \
    -mtime +"$RETENTION_DAYS" -print -delete 2>/dev/null | while read -r f; do
      say "Pruned old backup: $f"
    done
fi

say "Done. Latest: $ARCHIVE"
