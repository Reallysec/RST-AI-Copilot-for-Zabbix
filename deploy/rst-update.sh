#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
# rst-update.sh — host-side installer for a STAGED RST AI Copilot for Zabbix release (design §8/§9/§10).
#
# The gateway (release_store.py, P3) has already downloaded the release into
# $RELEASE_DIR/staging. This script — which runs on the host as root, NOT in a
# container, so it can drive docker/compose — verifies it again HERE, loads the
# image, switches the compose tag, and health-checks the new container, rolling
# back on any failure.
#
# Nothing the gateway wrote is trusted: the gateway is the internet-facing part
# and owns $RELEASE_DIR, so if it were compromised, anything it staged would be
# attacker input that root then executes. The host checks the signed manifest
# (staging/manifest.token) against the release public key embedded below,
# re-hashes a private copy of the delivery bundle against it, and takes the
# version and the image only from that verified bundle.
#
# The compose files and Caddyfiles are vendor-owned and come from the same
# verified bundle (so an online update carries new mounts / TLS settings, not
# only the image). The copy being replaced is kept as <file>.bak and put back
# on rollback. .env and ./certs are the customer's and are never touched.
#
# It NEVER auto-replaces itself: if the staged release needs a newer installer
# (min_updater_version > UPDATER_VERSION) it refuses with an actionable message
# and the operator copies the new rst-update.sh from the customer console.
#
# Usage:
#   rst-update.sh            install the staged release (health-gated)
#   rst-update.sh --rollback revert to the previous installed version
#   rst-update.sh --prune-old  docker image rm the previous image (manual)
#
# Config (env, with sane defaults):
#   RELEASE_DIR   staged release dir              (default ./release)
#   COMPOSE_FILE  compose file                    (default docker-compose.prod.yml)
#   STATE_DIR     this script's own records       (default .rst-update next to ENV_FILE)
#   ENV_FILE      compose .env (holds the tag)    (default .env)
#   SERVICE       compose service to restart      (default gateway)
#   HEALTH_URL    health endpoint                 (default http://127.0.0.1:8080/healthz)
#   IMAGE_REPO    image repo (tag appended)       (default rst-ai-copilot-for-zabbix-gateway)
#   TAG_VAR       .env key holding the image tag  (default GATEWAY_IMAGE_TAG)
set -euo pipefail

# This installer's capability version. Bump when the install flow gains a step
# (e.g. a data migration) that older scripts can't perform. A staged release
# whose manifest requires a higher min_updater_version is refused (§8).
UPDATER_VERSION="${UPDATER_VERSION:-1}"

RELEASE_DIR="${RELEASE_DIR:-./release}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
ENV_FILE="${ENV_FILE:-.env}"
SERVICE="${SERVICE:-gateway}"
# Health probe. Default is the CONTAINER's own healthcheck, not an HTTP port:
# docker-compose.prod.yml publishes no ports for the gateway (only Caddy binds
# 80/443), so the previous default of http://127.0.0.1:8080/healthz could never
# connect. Every online update therefore failed its gate and rolled back, and
# the operator read that as "the new release is broken" — the rollback path was
# the only one ever exercised. Set HEALTH_URL to probe over HTTP instead
# (Caddy exposes /healthz without auth, so HEALTH_URL=https://127.0.0.1/healthz
# with CURL='curl -k' works).
HEALTH_URL="${HEALTH_URL:-}"
IMAGE_REPO="${IMAGE_REPO:-rst-ai-copilot-for-zabbix-gateway}"
# Before 2.0.2 the image (and the bundle) had the old product name. Rollback
# records written by those releases name no image, so they mean this one.
LEGACY_IMAGE_REPO="rst-zabbix-ai-copilot-gateway"
APP_ID="rst_zabbix_ai_copilot"
# Release signing key, public half (same as in poc/backend/signed_token.py; not the
# license key).
# RELEASE_PUBKEY (a PEM path) replaces it for tests; sudo drops the caller's
# environment by default, and the gateway can't set root's anyway.
RELEASE_PUBKEY="${RELEASE_PUBKEY:-}"
EMBEDDED_PUBKEY='-----BEGIN PUBLIC KEY-----
MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEApZCUOTtDZemmKIcftnwn
fsmzI0TGfqCIONASymx0xxsT6vNWkxG6e8aJnyP0FUU08BHTdd7Kw+y+ZPpDdiOD
tT2Qc0QWjgeyak0sh0jWcXTvi/fdK53N7p5WR6aawrJZlXneGs4vmcbP1bsi25vX
I/KI05skRfyAxQ61Etx89lqtsDLd0BNQWvTuLSKMvnQDlZC4Mprn9HtSSgx8klXF
4sHqL05qsJAWBEDcM1vV3YhNIEMTcTFfgL6Mn1OMva04eeA3eK3wCef/ek30XJjl
7Jk0Jpakq1xPXZEqyqKP9Q+PDr6X4mlnKzbdeAJjSa5mv/xst+8NC61PJz8HRYqT
NyButVr6BhyMk1BuH6eCGijBrxd/oRAMWEXJt78Hz85yn4gJz/rsP+Yxx6p7vi0I
038nOr0sRcV3mn/jDNRqNxbSvf31RrF1WbIs0hZMTSdww+3L7ScE+fS17A3f0KUa
bmGm3HwJ/DZvIOdB16uHjWPADTQJYhF8XJwS4BmQepgpAgMBAAE=
-----END PUBLIC KEY-----'
WORK=""
TAG_VAR="${TAG_VAR:-GATEWAY_IMAGE_TAG}"
# Health-check tuning (ops may relax on slow hosts; tests drive them tight).
HEALTH_INTERVAL="${HEALTH_INTERVAL:-5}"   # seconds between probes
HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-120}"   # total budget
HEALTH_STREAK="${HEALTH_STREAK:-3}"       # consecutive 200s required

# Stack files the bundle owns, synced into the install dir (next to .env).
STACK_FILES="docker-compose.prod.yml docker-compose.sso.yml Caddyfile Caddyfile.sso"
STACK_DIR="$(dirname "$ENV_FILE")"
STACK_CHANGED=0
CADDY_CHANGED=0

STAGING="$RELEASE_DIR/staging"
# Our own records live outside $RELEASE_DIR, which the gateway can write to: a
# rollback acts on them. Older scripts kept them there; see migrate_state.
STATE_DIR="${STATE_DIR:-$STACK_DIR/.rst-update}"
INSTALLED="$STATE_DIR/installed.json"  # what we last installed (+ previous)
FAILED="$STATE_DIR/failed.json"
ROLLBACK_ENV="$STATE_DIR/rollback.env"
LOCKDIR="$STATE_DIR/.lock"             # mkdir = atomic cross-platform lock
# Update history shown on the update page: one JSON object per line, also written
# by rst-zabbix-updater and deploy.sh. The gateway mounts this directory read-only.
HISTORY="$STATE_DIR/public/history.jsonl"

# Allow tests / non-standard hosts to override the binaries.
DOCKER="${DOCKER:-docker}"
COMPOSE="${COMPOSE:-$DOCKER compose}"
CURL="${CURL:-curl}"

log()  { printf '[rst-update] %s\n' "$*" >&2; }
die()  { log "ERROR: $*"; REC_ERROR="${REC_ERROR:-$*}"; exit 1; }

# --- update history ---------------------------------------------------------
REC_FROM=""; REC_TO=""; REC_STARTED=""; REC_ERROR=""; REC_RUNNING=""
clean_json() { printf '%s' "$1" | tr -d '"\\\000-\037'; }
record_start() { REC_FROM="$1"; REC_TO="$2"; REC_RUNNING="$1"; REC_STARTED="$(now_iso)"; }
record_end() { # <state> — one line per started update; a failed write must not fail the update
  [ -n "$REC_STARTED" ] || return 0
  { mkdir -p "$STATE_DIR/public" && printf '{"id":"%s","source":"cli","from":"%s","to":"%s","state":"%s","by":"%s","started_at":"%s","finished_at":"%s","error":"%s","running":"%s"}\n' \
      "cli-$(date +%s)-$$" "$(clean_json "$REC_FROM")" "$(clean_json "$REC_TO")" "$1" "$(clean_json "${SUDO_USER:-$(id -un)}")" \
      "$REC_STARTED" "$(now_iso)" "$(clean_json "$REC_ERROR")" "$(clean_json "$REC_RUNNING")" >> "$HISTORY"
    chmod 644 "$HISTORY"; } 2>/dev/null || log "WARNING: could not write $HISTORY"
  REC_STARTED=""
}
on_exit() {
  REC_ERROR="${REC_ERROR:-stopped unexpectedly; see the output of rst-update.sh}"
  record_end failed   # still open: we died half-way
  rmdir "$LOCKDIR" 2>/dev/null || true
  [ -z "$WORK" ] || rm -rf "$WORK"
}

# --- tiny JSON reader (no jq dependency on the host) -----------------------
# Extracts a top-level string/number value for a key from a flat-ish JSON blob.
json_str() { # json_str <file> <key>
  sed -n "s/.*\"$2\"[[:space:]]*:[[:space:]]*\"\([^\"]*\)\".*/\1/p" "$1" | head -1
}

lock() {
  mkdir -p "$STATE_DIR/public" 2>/dev/null || die "cannot create $STATE_DIR as $(id -un); run with sudo"
  if ! mkdir "$LOCKDIR" 2>/dev/null; then
    # EEXIST = a real lock. Anything else: an unprivileged operator.
    [ -d "$LOCKDIR" ] || die "cannot create $LOCKDIR — $STATE_DIR is not writable by $(id -un); run with sudo"
    die "another rst-update is running (lock $LOCKDIR held); aborting"
  fi
  trap on_exit EXIT
  trap 'REC_ERROR="${REC_ERROR:-interrupted}"; exit 130' INT TERM
  migrate_state
}

# Scripts up to 2.2.3 kept their records in $RELEASE_DIR. Import them once. The
# gateway can write there, so nothing is copied: values that check out are written
# to a new file, anything else is ignored.
migrate_state() {
  local old="$RELEASE_DIR/installed.json" text cur prev repo
  [ ! -e "$INSTALLED" ] && [ ! -e "$STATE_DIR/.imported" ] || return 0
  # The marker comes last: a run that dies half-way imports again next time.
  [ -f "$old" ] && [ ! -L "$old" ] || { : > "$STATE_DIR/.imported"; return 0; }
  text="$(timeout 5 head -c 4096 "$old" | tr -d '\000')" || return 0
  cur="$(json_str /dev/stdin installed_version <<<"$text")"
  prev="$(json_str /dev/stdin previous <<<"$text")"
  repo="$(json_str /dev/stdin previous_image_repo <<<"$text")"
  repo="${repo:-$LEGACY_IMAGE_REPO}"
  local running; running="$(env_get_tag)"; running="${running:-$(running_version)}"
  if ! is_version "$cur" || [ "$running" != "$cur" ] \
     || { [ -n "$prev" ] && { ! is_version "$prev" || ! ver_gt "$cur" "$prev"; }; } \
     || { [ "$repo" != "$IMAGE_REPO" ] && [ "$repo" != "$LEGACY_IMAGE_REPO" ]; }; then
    log "ignoring $old: it does not match this installation"
    [ -z "$running" ] || : > "$STATE_DIR/.imported"
    return 0
  fi
  [ -z "$prev" ] || printf '%s=%s\nIMAGE_REPO=%s\n' "$TAG_VAR" "$prev" "$repo" | put_file "$ROLLBACK_ENV"
  write_json "$INSTALLED" "installed_version=$cur" "previous=$prev" "previous_image_repo=$repo"
  : > "$STATE_DIR/.imported"
  log "imported the update records from $RELEASE_DIR into $STATE_DIR"
}
is_version() { [[ "$1" =~ ^[0-9]{1,6}(\.[0-9]{1,6}){1,3}$ ]]; }

# An image tag, nothing else: it goes into .env and into a sed expression, and on a
# rollback it is read back from a file.
valid_tag() { [[ "$1" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$ ]]; }

# --- .env tag helpers: upsert a single key, reboot-safe --------------------
env_get_tag() {
  [ -f "$ENV_FILE" ] || { echo ""; return; }
  sed -n "s/^$TAG_VAR=\(.*\)$/\1/p" "$ENV_FILE" | tail -1
}
env_set_tag() { # env_set_tag <tag>
  [ -z "$1" ] || valid_tag "$1" || die "refusing to write an invalid image tag to $ENV_FILE"
  touch "$ENV_FILE"
  if grep -q "^$TAG_VAR=" "$ENV_FILE"; then
    # in-place replace the one line; portable (no sed -i quirks across platforms)
    # Write in place (not mv): this runs under sudo, and a mv would leave .env
    # root-owned with the operator's own `docker compose` unable to read it.
    local tmp; tmp="$(mktemp)"
    sed "s|^$TAG_VAR=.*|$TAG_VAR=$1|" "$ENV_FILE" > "$tmp"
    cat "$tmp" > "$ENV_FILE" && rm -f "$tmp"
  else
    printf '%s=%s\n' "$TAG_VAR" "$1" >> "$ENV_FILE"
  fi
}

# COMPOSE_FILE follows docker's own convention: several files joined with ':'
# (an overlay on top of docker-compose.prod.yml, e.g. bundled ES for a demo).
# A single -f "$COMPOSE_FILE" would hand compose the literal "a.yml:b.yml".
compose_files() {
  local IFS=':' f
  for f in $COMPOSE_FILE; do printf -- '-f\n%s\n' "$f"; done
}
compose_cmd() {
  local -a args=()
  while IFS= read -r line; do args+=("$line"); done < <(compose_files)
  $COMPOSE "${args[@]}" --env-file "$ENV_FILE" "$@"
}

compose_up() { compose_cmd up -d "$SERVICE"; }

container_healthy() {
  # The gateway image declares a HEALTHCHECK, so docker already knows. This
  # needs no published port, which is what makes it the right default here.
  local st
  st="$(compose_cmd ps -q "$SERVICE" 2>/dev/null \
        | head -1 | xargs -r $DOCKER inspect --format '{{.State.Health.Status}}' 2>/dev/null)"
  if [ -z "$st" ]; then
    # No healthcheck defined (older image): fall back to "running".
    st="$(compose_cmd ps -q "$SERVICE" 2>/dev/null \
          | head -1 | xargs -r $DOCKER inspect --format '{{.State.Status}}' 2>/dev/null)"
    [ "$st" = "running" ] && return 0 || return 1
  fi
  [ "$st" = "healthy" ] && return 0 || return 1
}

health_ok() {
  # HEALTH_STREAK consecutive successes, HEALTH_INTERVAL apart, within
  # HEALTH_TIMEOUT. Probes the container's own health unless HEALTH_URL is set.
  local deadline=$((SECONDS + HEALTH_TIMEOUT)) streak=0 code
  while [ "$SECONDS" -le "$deadline" ]; do
    if [ -z "$HEALTH_URL" ]; then
      code=$(container_healthy && echo 200 || echo 000)
    else
      code="$($CURL -fsS -o /dev/null -w '%{http_code}' "$HEALTH_URL" 2>/dev/null || echo 000)"
    fi
    if [ "$code" = "200" ]; then
      streak=$((streak + 1))
      [ "$streak" -ge "$HEALTH_STREAK" ] && return 0
    else
      streak=0
    fi
    sleep "$HEALTH_INTERVAL"
  done
  return 1
}

now_iso() { date -u +%Y-%m-%dT%H:%M:%SZ; }

# Image repo of the running gateway (what a rollback must come back to).
running_repo() {
  local img
  img="$(compose_cmd ps -q "$SERVICE" 2>/dev/null \
         | head -1 | xargs -r $DOCKER inspect --format '{{.Config.Image}}' 2>/dev/null)"
  img="${img%:*}"
  printf '%s' "${img:-$IMAGE_REPO}"
}
running_version() {
  compose_cmd ps -q "$SERVICE" 2>/dev/null | head -1 \
    | xargs -r $DOCKER inspect --format '{{.Config.Image}}' 2>/dev/null | sed 's/.*://' || true
}
# ensure_image <repo> <tag> — the compose file runs $IMAGE_REPO:<tag>. When the
# previous release's image exists only under another name (the pre-2.0.2 one),
# tag it so the rollback can start it.
ensure_image() {
  [ -n "$2" ] && [ "$1" != "$IMAGE_REPO" ] || return 0
  $DOCKER image inspect "$IMAGE_REPO:$2" >/dev/null 2>&1 && return 0
  $DOCKER tag "$1:$2" "$IMAGE_REPO:$2" \
    || log "WARNING: could not tag $1:$2 as $IMAGE_REPO:$2; the rollback may not start"
}

ver_gt() { # ver_gt <a> <b> — true if a > b, compared numerically per dot part (1.2.10 > 1.2.9)
  awk -v a="$1" -v b="$2" 'BEGIN {
    n = split(a, x, "."); m = split(b, y, "."); if (m > n) n = m
    for (i = 1; i <= n; i++) { if (x[i] + 0 > y[i] + 0) exit 0; if (x[i] + 0 < y[i] + 0) exit 1 }
    exit 1 }'
}

write_json() { # write_json <file> <k=v>...  (values are quoted strings)
  local f="$1"; shift
  { printf '{'; local first=1 kv
    for kv in "$@"; do
      [ "$first" = 1 ] || printf ','
      first=0
      printf '"%s":"%s"' "${kv%%=*}" "${kv#*=}"
    done
    printf '}\n'
  } | put_file "$f"
}
# put_file <file> — stdin into a file, moved into place whole.
put_file() {
  local d; d="$(mktemp -d "${TMPDIR:-/var/tmp}/rst-update.XXXXXX")"
  cat > "$d/f" && chmod 644 "$d/f" && mv -fT "$d/f" "$1" || { rm -rf "$d"; return 1; }
  rmdir "$d"
}

verify_staged() { # sets VERSION, MIN_UP and BUNDLE (a private, verified copy)
  local tok="$STAGING/manifest.token" payload_b64 sig_b64 payload sha actual
  [ -f "$tok" ] || die "no signed manifest in $STAGING. Download the update again \
from the settings page."
  command -v openssl >/dev/null || die "openssl is required to verify the release"
  WORK="$(mktemp -d "${TMPDIR:-/var/tmp}/rst-update.XXXXXX")"
  if [ -n "$RELEASE_PUBKEY" ]; then cp "$RELEASE_PUBKEY" "$WORK/pub.pem"
  else printf '%s\n' "$EMBEDDED_PUBKEY" > "$WORK/pub.pem"; fi

  # Read the token once; every later step uses this copy.
  IFS=. read -r payload_b64 sig_b64 _ < <(tr -d '\r\n' < "$tok"; echo)
  [ -n "$payload_b64" ] && [ -n "$sig_b64" ] || die "staged manifest is malformed"
  printf '%s' "$payload_b64" > "$WORK/payload"
  printf '%s' "$sig_b64" | base64 -d > "$WORK/sig" 2>/dev/null || die "staged manifest is malformed"
  openssl dgst -sha256 -sigopt rsa_padding_mode:pss -sigopt rsa_pss_saltlen:-2 \
    -verify "$WORK/pub.pem" -signature "$WORK/sig" "$WORK/payload" >/dev/null 2>&1 \
    || die "release signature check FAILED: the staged files were not signed by Reallysec. Nothing was installed."
  payload="$(base64 -d < "$WORK/payload")" || die "staged manifest is malformed"

  printf '%s' "$payload" | grep -q "\"app_id\":\"$APP_ID\"" || die "staged manifest is for another product"
  VERSION="$(printf '%s' "$payload" | sed -n 's/.*"release_version":"\([^"]*\)".*/\1/p')"
  printf '%s' "$VERSION" | grep -Eq '^[0-9]+(\.[0-9]+)*$' || die "staged manifest has a bad version: '$VERSION'"
  MIN_UP="$(printf '%s' "$payload" | sed -n 's/.*"min_updater_version":\([0-9][0-9]*\).*/\1/p')"
  MIN_UP="${MIN_UP:-0}"
  sha="$(printf '%s' "$payload" | grep -o '{[^{}]*"kind":"bundle"[^{}]*}' \
         | sed -n 's/.*"sha256":"\([0-9a-f]\{64\}\)".*/\1/p' | head -1)"
  [ -n "$sha" ] || die "staged manifest lists no delivery bundle"
  [ -f "$STAGING/$sha" ] || die "the delivery bundle is not in $STAGING; download the update again"

  # Hash a copy we own: the gateway could swap the staged file between our
  # check and our read.
  BUNDLE="$WORK/bundle.tar.gz"
  cp "$STAGING/$sha" "$BUNDLE"
  actual="$(sha256sum "$BUNDLE" | cut -d' ' -f1)"
  [ "$actual" = "$sha" ] || die "delivery bundle sha256 mismatch: the staged file is not the signed release. Nothing was installed."

  # Bundle root (= file stem): the current name, else the pre-2.0.2 one.
  # List once, then match: `tar | grep -q` lets grep exit on the first hit, tar
  # dies of SIGPIPE, and pipefail turns a found directory into a failure.
  local s listing
  listing="$(tar -tzf "$BUNDLE")"
  for s in RST-AI-Copilot-for-Zabbix RST-Zabbix-AI-Copilot; do
    grep -q "^$s-$VERSION/" <<<"$listing" && { STEM="$s"; return 0; }
  done
  die "the delivery bundle has no RST-AI-Copilot-for-Zabbix-$VERSION/ directory"
}

# --- stack files: from the verified bundle only ----------------------------
sync_stack_files() { # <version> — replace changed vendor files, keep <f>.bak
  local f cur new
  mkdir -p "$WORK/stack"
  for f in $STACK_FILES; do
    new="$WORK/stack/$f"
    tar -xzOf "$BUNDLE" "$STEM-$1/$f" > "$new" 2>/dev/null || continue
    cur="$STACK_DIR/$f"
    # A .bak left by an older update is two versions back: rollback must not
    # put it back over a file this update leaves unchanged.
    rm -f "$cur.bak"
    if [ -f "$cur" ] && cmp -s "$cur" "$new"; then continue; fi
    [ -f "$cur" ] && cp "$cur" "$cur.bak"
    # cat > keeps the file's owner (this runs under sudo; see env_set_tag).
    cat "$new" > "$cur"
    log "updated $f from the $1 bundle (previous copy kept as $f.bak)"
    STACK_CHANGED=1
    case "$f" in Caddyfile*) CADDY_CHANGED=1 ;; esac
  done
}
# This script, for the NEXT run. Without it a host keeps the updater it was
# installed with forever.
SELF="${RST_UPDATE_SELF:-$(readlink -f "$0" 2>/dev/null || echo "$0")}"
update_self() { # <version> — replace this script with the verified bundle's copy
  local new="$WORK/rst-update.sh"
  [ -f "$SELF" ] || return 0
  tar -xzOf "$BUNDLE" "$STEM-$1/deploy/rst-update.sh" > "$new" 2>/dev/null \
    && [ -s "$new" ] || return 0
  cmp -s "$SELF" "$new" && return 0
  # Rename, never rewrite in place: bash is still reading this file by offset,
  # and a new inode leaves that read untouched.
  if cp "$new" "$SELF.new" && chmod --reference="$SELF" "$SELF.new" \
     && { chown --reference="$SELF" "$SELF.new" 2>/dev/null || true; } \
     && mv -f "$SELF.new" "$SELF"; then
    log "updated rst-update.sh from the $1 bundle (takes effect on the next run)"
  else
    rm -f "$SELF.new"
    log "WARNING: could not update rst-update.sh; copy deploy/rst-update.sh from the $1 bundle by hand"
  fi
}
restore_stack_files() { # put back what sync_stack_files replaced
  local f
  for f in $STACK_FILES; do
    [ -f "$STACK_DIR/$f.bak" ] && cat "$STACK_DIR/$f.bak" > "$STACK_DIR/$f"
  done
  return 0
}

# ---------------------------------------------------------------------------
do_install() {
  lock
  verify_staged
  local version="$VERSION"

  # Only ever move forward: a leftover staged release (already installed, or
  # older than what runs now) must not be installed — that was a silent
  # downgrade to 1.2.6 on the demo box. --rollback is the way back.
  local running; running="$(env_get_tag)"
  running="${running:-$(running_version)}"
  [ -n "$running" ] || { [ -f "$INSTALLED" ] && running="$(json_str "$INSTALLED" installed_version)"; }
  if [ -n "$running" ] && ! ver_gt "$version" "$running"; then
    die "the staged release is $version, which is not newer than the running $running. Download the update from the settings page first (use --rollback to go back a version)."
  fi
  if [ "$MIN_UP" -gt "$UPDATER_VERSION" ]; then
    die "staged release $version needs updater >= $MIN_UP (this host has $UPDATER_VERSION). Copy deploy/rst-update.sh from the $version delivery bundle and re-run."
  fi

  record_start "$running" "$version"
  # docker load straight from the verified bundle — failure here leaves
  # current/compose untouched (§10).
  log "loading image for release $version ..."
  tar -xzOf "$BUNDLE" "$STEM-$version/$STEM-images-$version.tar" | $DOCKER load >/dev/null || die "docker load failed; current install untouched"

  # Record the image we are replacing so --rollback and the failure path can
  # both restore it. Empty tag => first install (fall back to the compose
  # default). The repo is recorded too: after a rename the compose file names
  # a different image, and the old tag only exists under the old name.
  local prev_tag prev_repo; prev_tag="$(env_get_tag)"; prev_repo="$(running_repo)"
  printf '%s=%s\nIMAGE_REPO=%s\n' "$TAG_VAR" "$prev_tag" "$prev_repo" | put_file "$ROLLBACK_ENV"

  sync_stack_files "$version"
  log "switching $SERVICE to $version and restarting ..."
  env_set_tag "$version"
  REC_RUNNING=""   # unknown until one of the versions is up
  if compose_up && health_ok; then
    log "health check passed; release $version is live"
    write_json "$INSTALLED" \
      "installed_version=$version" "previous=$prev_tag" "previous_image_repo=$prev_repo" \
      "installed_at=$(now_iso)"
    rm -f "$FAILED"
    REC_RUNNING="$version"; record_end succeeded
    if [ "$STACK_CHANGED" = 1 ]; then
      # A changed Caddyfile is a bind-mounted file, invisible to compose's
      # config hash, so caddy needs --force-recreate; doing it first means the
      # plain `up -d` after it finds caddy current and leaves it alone (one
      # restart, not two). `up -d` then applies compose changes to the rest.
      log "applying the updated stack files to the other services ..."
      { [ "$CADDY_CHANGED" = 0 ] || compose_cmd up -d --no-deps --force-recreate caddy; } \
        && compose_cmd up -d \
        || log "WARNING: the gateway is live, but applying the new stack files failed — run 'docker compose up -d --force-recreate' by hand"
    fi
    update_self "$version"
    log "old image kept (never auto-pruned); use --prune-old to reclaim disk"
    # 2.0.1 replaced Caddy Basic Auth with the gateway's own login. Without a hash
    # the shipped admin password is refused from browsers.
    if [ "$COMPOSE_FILE" = docker-compose.prod.yml ] && ! grep -qE '^RST_ADMIN_PASSWORD_HASH=.' "$ENV_FILE" 2>/dev/null; then
      log "NOTE: $ENV_FILE has no RST_ADMIN_PASSWORD_HASH, so browsers cannot sign in yet. Run"
      log "  docker exec rst-ai-copilot-for-zabbix-gateway python -m backend.session_auth '<password>'"
      log "put the output in $ENV_FILE as RST_ADMIN_PASSWORD_HASH= (double every \$ as \$\$), then: docker compose up -d"
    fi
    return 0
  fi

  # Health failed → revert the tag, restart the old image, keep the new one
  # + logs for diagnosis, and exit non-zero (§10).
  REC_ERROR="release $version did not start or failed its health check"
  log "start or health check FAILED; rolling back to '${prev_tag:-<compose default>}'"
  env_set_tag "$prev_tag"
  restore_stack_files
  ensure_image "$prev_repo" "$prev_tag"
  if compose_up; then REC_RUNNING="$REC_FROM"; record_end rolled_back
  else log "WARNING: rollback compose up also failed — manual intervention needed"; record_end rollback_failed; fi
  write_json "$FAILED" \
    "attempted_version=$version" "reverted_to=$prev_tag" "failed_at=$(now_iso)"
  die "release $version failed health check and was rolled back (see $FAILED)"
}

do_rollback() {
  lock
  [ -f "$INSTALLED" ] || die "nothing to roll back ($INSTALLED missing)"
  local prev repo
  prev="$(json_str "$INSTALLED" previous)"
  repo="$(json_str "$INSTALLED" previous_image_repo)"
  [ -z "$prev" ] || valid_tag "$prev" || die "$INSTALLED names an invalid version; set $TAG_VAR in $ENV_FILE by hand"
  case "$repo" in
    ''|"$IMAGE_REPO"|"$LEGACY_IMAGE_REPO") ;;
    *) die "$INSTALLED names an unknown image; set $TAG_VAR in $ENV_FILE by hand" ;;
  esac
  record_start "$(env_get_tag)" "$prev"
  log "rolling back to previous='${prev:-<compose default>}' ..."
  env_set_tag "$prev"
  restore_stack_files
  ensure_image "${repo:-$LEGACY_IMAGE_REPO}" "$prev"
  REC_RUNNING=""
  compose_up || die "compose up failed during rollback"
  if health_ok; then
    write_json "$INSTALLED" \
      "installed_version=$prev" "previous=" "installed_at=$(now_iso)"
    REC_RUNNING="$prev"; record_end succeeded
    log "rolled back to '${prev:-<compose default>}'"
    return 0
  fi
  die "rollback to '${prev}' did not pass health check; manual intervention needed"
}

do_prune_old() {
  lock
  [ -f "$ROLLBACK_ENV" ] || die "no rollback.env; nothing recorded to prune"
  local old repo
  old="$(sed -n "s/^$TAG_VAR=\(.*\)$/\1/p" "$ROLLBACK_ENV")"
  repo="$(sed -n 's/^IMAGE_REPO=\(.*\)$/\1/p' "$ROLLBACK_ENV")"
  repo="${repo:-$LEGACY_IMAGE_REPO}"
  [ -n "$old" ] || die "rollback.env has no previous tag (was a first install)"
  valid_tag "$old" || die "rollback.env names an invalid tag"
  case "$repo" in
    "$IMAGE_REPO"|"$LEGACY_IMAGE_REPO") ;;
    *) die "rollback.env names an unknown image" ;;
  esac
  log "removing old image $repo:$old ..."
  $DOCKER image rm "$repo:$old" || die "docker image rm failed"
  log "pruned $repo:$old"
}

case "${1:-install}" in
  install|"")   do_install ;;
  --rollback)   do_rollback ;;
  --prune-old)  do_prune_old ;;
  -h|--help)    sed -n '4,33p' "$0" ;;
  *)            die "unknown argument: $1 (try --help)" ;;
esac
