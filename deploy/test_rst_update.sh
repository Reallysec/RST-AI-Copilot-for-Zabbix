#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
# Tests for rst-update.sh using stub docker/compose/curl (no real containers).
# Releases are real: a delivery bundle signed with a throwaway RSA key, so the
# host-side signature + sha256 checks run for real (needs openssl).
# Covers §15: health-fail rollback, --rollback, updater gate, concurrency lock,
# happy install, version gate, and refusing anything the gateway staged that
# isn't the signed release. Run: bash deploy/test_rst_update.sh
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/rst-update.sh"
PASS=0; FAIL=0
ok()   { echo "PASS: $1"; PASS=$((PASS+1)); }
bad()  { echo "FAIL: $1"; FAIL=$((FAIL+1)); }

KEYS="$(mktemp -d)"
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$KEYS/priv.pem" 2>/dev/null
openssl pkey -in "$KEYS/priv.pem" -pubout -out "$KEYS/pub.pem"
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$KEYS/other.pem" 2>/dev/null

make_env() { # sets up a fresh sandbox, echoes its dir
  local d; d="$(mktemp -d)"
  mkdir -p "$d/bin" "$d/release/staging"
  # --- stub binaries ---
  cat > "$d/bin/stub_docker" <<EOF
#!/usr/bin/env bash
case "\$1" in
  load) cat > "$d/loaded"; echo "Loaded image: rst-ai-copilot-for-zabbix-gateway:test" ;;
  # The default health probe asks docker for the container's health, since the
  # gateway publishes no port. Answer from the same health_state the curl stub
  # uses, so a test can drive either probe path identically.
  # The rollback record asks which image the running gateway uses.
  inspect) case "\$*" in
             *Config.Image*) cat "$d/running_image" 2>/dev/null ;;
             *) [ "\$(cat "$d/health_state" 2>/dev/null)" = "200" ] && echo healthy || echo starting ;;
           esac ;;
  # image inspect: only what the test put in images exists. image rm: logged.
  image) [ "\$2" = inspect ] && { grep -qxF "\$3" "$d/images" 2>/dev/null; exit; }
         echo "\$*" >> "$d/image.calls" ;;
  tag) echo "\$2 \$3" >> "$d/tag.calls" ;;
  *) exit 0 ;;
esac
EOF
  cat > "$d/bin/stub_compose" <<EOF
#!/usr/bin/env bash
# \`ps -q\` must yield a container id: the default health probe resolves the
# container through compose and then asks docker for its health.
for a in "\$@"; do [ "\$a" = "ps" ] && { echo "deadbeefcafe"; exit 0; }; done
# record the tag that compose would run with (read from the --env-file)
ef=""; for a in "\$@"; do [ "\$prev" = "--env-file" ] && ef="\$a"; prev="\$a"; done
tag="\$(sed -n 's/^GATEWAY_IMAGE_TAG=//p' "\$ef" 2>/dev/null | tail -1)"
echo "up tag=\${tag:-<default>} args=\$*" >> "$d/compose.calls"
exit 0
EOF
  cat > "$d/bin/stub_curl" <<EOF
#!/usr/bin/env bash
cat "$d/health_state" 2>/dev/null || echo 000
EOF
  chmod +x "$d/bin"/*
  echo "200" > "$d/health_state"
  : > "$d/compose.yml"
  echo "$d"
}

# stage <dir> <version> [min_updater] [signing key] — what the gateway stages:
# the delivery bundle as staging/<sha> plus the signed manifest.token.
# STEM=RST-Zabbix-AI-Copilot builds a bundle with the pre-2.0.2 root.
stage() {
  local d="$1" v="$2" min="${3:-0}" key="${4:-$KEYS/priv.pem}" w sha size payload sig
  local S="${STEM:-RST-AI-Copilot-for-Zabbix}"
  w="$(mktemp -d)"
  mkdir -p "$w/$S-$v"
  echo "image-$v" > "$w/$S-$v/$S-images-$v.tar"
  # The vendor-owned stack files a real bundle carries (Caddyfile.sso left out
  # on purpose: a missing member must be skipped, not fatal).
  echo "compose-$v" > "$w/$S-$v/docker-compose.prod.yml"
  echo "sso-$v" > "$w/$S-$v/docker-compose.sso.yml"
  echo "caddy-$v" > "$w/$S-$v/Caddyfile"
  mkdir -p "$w/$S-$v/deploy"
  echo "updater-$v" > "$w/$S-$v/deploy/rst-update.sh"
  tar -czf "$w/b.tar.gz" -C "$w" "$S-$v"
  sha="$(sha256sum "$w/b.tar.gz" | cut -d' ' -f1)"
  size="$(wc -c < "$w/b.tar.gz" | tr -d ' ')"
  cp "$w/b.tar.gz" "$d/release/staging/$sha"
  payload="$(printf '{"app_id":"rst_zabbix_ai_copilot","artifacts":[{"kind":"bundle","sha256":"%s","size":%s}],"min_updater_version":%s,"release_version":"%s"}' \
    "$sha" "$size" "$min" "$v" | base64 | tr -d '\n')"
  sig="$(printf '%s' "$payload" | openssl dgst -sha256 -sigopt rsa_padding_mode:pss \
    -sigopt rsa_pss_saltlen:-1 -sign "$key" | base64 | tr -d '\n')"
  printf '%s.%s\n' "$payload" "$sig" > "$d/release/staging/manifest.token"
  echo "$sha"
}

run() { # run <dir> [args...] ; exports config + returns exit code
  local d="$1"; shift
  DOCKER="$d/bin/stub_docker" COMPOSE="$d/bin/stub_compose" CURL="$d/bin/stub_curl" \
  RELEASE_DIR="$d/release" ENV_FILE="$d/.env" COMPOSE_FILE="$d/compose.yml" \
  RELEASE_PUBKEY="$KEYS/pub.pem" TMPDIR="$d" RST_UPDATE_SELF="$d/rst-update.sh" \
  HEALTH_INTERVAL=0 HEALTH_TIMEOUT=2 HEALTH_STREAK=2 UPDATER_VERSION=1 \
  bash "$SCRIPT" "$@"
}

# refused <dir> <name> — exited non-zero with nothing loaded or restarted
refused() {
  [ ! -f "$1/compose.calls" ] && [ ! -f "$1/loaded" ] && grep -q 'GATEWAY_IMAGE_TAG=1.1.0' "$1/.env" \
    && ok "$2" || bad "$2: side effects leaked"
}

# --- 1. happy install ------------------------------------------------------
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
stage "$d" 1.2.0 >/dev/null
# Output kept: this case failed once on a CI runner and passed on rerun, with nothing to go on.
if run "$d" >"$d/happy.log" 2>&1; then
  grep -q 'GATEWAY_IMAGE_TAG=1.2.0' "$d/.env" && grep -q '"installed_version":"1.2.0"' "$d/.rst-update/installed.json" \
    && grep -q 'image-1.2.0' "$d/loaded" \
    && ok "happy install: image from the bundle, tag switched, installed.json" || bad "happy install: state wrong"
else
  sed 's/^/    | /' "$d/happy.log" | tail -20
  bad "happy install: exited non-zero"
fi

# --- 2. health failure rolls back ------------------------------------------
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
stage "$d" 1.2.0 >/dev/null
echo "500" > "$d/health_state"     # never healthy
if run "$d" >/dev/null 2>&1; then
  bad "health fail: should have exited non-zero"
else
  grep -q 'GATEWAY_IMAGE_TAG=1.1.0' "$d/.env" && [ -f "$d/.rst-update/failed.json" ] \
    && tail -1 "$d/compose.calls" | grep -q 'tag=1.1.0' \
    && ok "health fail: reverted tag + failed.json + restarted old" || bad "health fail: rollback state wrong"
fi

# --- 3. --rollback ---------------------------------------------------------
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
stage "$d" 1.2.0 >/dev/null
run "$d" >/dev/null 2>&1   # install 1.2.0 (prev=1.1.0)
if run "$d" --rollback >/dev/null 2>&1; then
  grep -q 'GATEWAY_IMAGE_TAG=1.1.0' "$d/.env" && ok "--rollback: back to previous 1.1.0" || bad "--rollback: tag wrong"
else
  bad "--rollback: exited non-zero"
fi

# --- 4. updater too old refused --------------------------------------------
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
stage "$d" 2.0.0 99 >/dev/null   # needs updater 99
run "$d" >/dev/null 2>&1 && bad "updater gate: should refuse" || refused "$d" "updater gate: refused, nothing touched"

# --- 5. concurrency lock ---------------------------------------------------
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
stage "$d" 1.2.0 >/dev/null
mkdir -p "$d/.rst-update/.lock"    # simulate another instance holding the lock
run "$d" >/dev/null 2>&1 && bad "lock: second instance should abort" || ok "lock: second instance blocked by held lock"

# --- 6. what a compromised gateway could stage is refused -------------------
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
stage "$d" 1.2.0 0 "$KEYS/other.pem" >/dev/null       # signed by someone else
out="$(run "$d" 2>&1)" && bad "forged manifest: should refuse" || {
  grep -q 'signature check FAILED' <<<"$out" && refused "$d" "forged manifest: refused" || bad "forged manifest: wrong error"; }

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
sha="$(stage "$d" 1.2.0)"; echo "evil" >> "$d/release/staging/$sha"   # bundle swapped
out="$(run "$d" 2>&1)" && bad "tampered bundle: should refuse" || {
  grep -q 'sha256 mismatch' <<<"$out" && refused "$d" "tampered bundle: refused" || bad "tampered bundle: wrong error"; }

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
stage "$d" 1.2.0 >/dev/null; rm "$d/release/staging/manifest.token"
run "$d" >/dev/null 2>&1 && bad "no manifest: should refuse" || refused "$d" "no signed manifest: refused"

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
stage "$d" "1.2.0|e" >/dev/null                     # signed, but not a version
run "$d" >/dev/null 2>&1 && bad "bad version: should refuse" || refused "$d" "bad version string: refused"

# --- 7. staged release not newer than running is refused -------------------
for staged in 1.2.6 1.2.9; do
  d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.2.9\n' > "$d/.env"
  stage "$d" "$staged" >/dev/null
  if out="$(run "$d" 2>&1)"; then
    bad "version gate: staged $staged on 1.2.9 should be refused"
  else
    [ ! -f "$d/compose.calls" ] && grep -q 'GATEWAY_IMAGE_TAG=1.2.9' "$d/.env" \
      && grep -q "staged release is $staged, which is not newer than the running 1.2.9" <<<"$out" \
      && ok "version gate: staged $staged on 1.2.9 refused, nothing touched" \
      || bad "version gate: staged $staged side effects / message wrong"
  fi
done

# --- 8. 1.2.9 -> 1.2.10 installs (numeric, not string, comparison) ---------
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.2.9\n' > "$d/.env"
stage "$d" 1.2.10 >/dev/null
if run "$d" >/dev/null 2>&1 && grep -q 'GATEWAY_IMAGE_TAG=1.2.10' "$d/.env"; then
  ok "version gate: 1.2.9 -> 1.2.10 installs"
else
  bad "version gate: 1.2.9 -> 1.2.10 should install"
fi

# --- 9. no tag in .env: running version comes from installed.json ----------
d="$(make_env)"; : > "$d/.env"
mkdir -p "$d/.rst-update"; echo '{"installed_version":"1.2.9","previous":"1.2.8"}' > "$d/.rst-update/installed.json"
stage "$d" 1.2.6 >/dev/null
if run "$d" >/dev/null 2>&1; then
  bad "version gate: installed.json fallback should refuse 1.2.6"
else
  [ ! -f "$d/compose.calls" ] && ok "version gate: falls back to installed.json" \
    || bad "version gate: installed.json fallback side effects"
fi

# --- 10. stack files come from the verified bundle; .bak + rollback --------
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
echo "compose-1.1.0" > "$d/docker-compose.prod.yml"; echo "caddy-1.1.0" > "$d/Caddyfile"
stage "$d" 1.2.0 >/dev/null
if run "$d" >/dev/null 2>&1; then
  [ "$(cat "$d/docker-compose.prod.yml")" = "compose-1.2.0" ] && [ "$(cat "$d/Caddyfile")" = "caddy-1.2.0" ] \
    && [ "$(cat "$d/docker-compose.prod.yml.bak")" = "compose-1.1.0" ] \
    && [ "$(cat "$d/docker-compose.sso.yml")" = "sso-1.2.0" ] && [ ! -f "$d/Caddyfile.sso" ] \
    && ok "stack sync: compose + Caddyfile replaced from the bundle, old copy kept as .bak" \
    || bad "stack sync: files wrong"
  [ "$(grep -c 'force-recreate caddy' "$d/compose.calls")" = 1 ] \
    && ok "stack sync: changed Caddyfile restarts caddy exactly once" \
    || bad "stack sync: caddy force-recreated $(grep -c 'force-recreate caddy' "$d/compose.calls") times"
  run "$d" --rollback >/dev/null 2>&1 \
    && [ "$(cat "$d/docker-compose.prod.yml")" = "compose-1.1.0" ] && [ "$(cat "$d/Caddyfile")" = "caddy-1.1.0" ] \
    && ok "stack sync: --rollback restores the .bak copies" || bad "stack sync: --rollback left new files"
else
  bad "stack sync: install exited non-zero"
fi

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
echo "compose-1.1.0" > "$d/docker-compose.prod.yml"
stage "$d" 1.2.0 >/dev/null; echo "500" > "$d/health_state"
run "$d" >/dev/null 2>&1 && bad "stack sync: health fail should exit non-zero" || {
  [ "$(cat "$d/docker-compose.prod.yml")" = "compose-1.1.0" ] \
    && ok "stack sync: health failure puts the old compose back" || bad "stack sync: health failure kept the new compose"; }

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
echo "compose-1.2.0" > "$d/docker-compose.prod.yml"   # already identical
echo "caddy-1.2.0" > "$d/Caddyfile"                    # already identical
echo "caddy-0.9" > "$d/Caddyfile.bak"                  # stale, from an older update
stage "$d" 1.2.0 >/dev/null
run "$d" >/dev/null 2>&1 && [ ! -f "$d/docker-compose.prod.yml.bak" ] \
  && ok "stack sync: identical file is left alone (no .bak)" || bad "stack sync: identical file was rewritten"
grep -q 'force-recreate' "$d/compose.calls" \
  && bad "stack sync: caddy recreated though no Caddyfile changed" \
  || ok "stack sync: unchanged Caddyfile leaves caddy alone"
run "$d" --rollback >/dev/null 2>&1
[ "$(cat "$d/Caddyfile")" = "caddy-1.2.0" ] \
  && ok "stack sync: a stale .bak from an older update is not restored" \
  || bad "stack sync: rollback restored a stale .bak ($(cat "$d/Caddyfile"))"

# --- 11. the updater replaces itself from the verified bundle ---------------
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
echo "updater-1.1.0" > "$d/rst-update.sh"; chmod 750 "$d/rst-update.sh"
mode="$(stat -c %a "$d/rst-update.sh")"   # 750 on Linux; Windows checkouts can't hold it
stage "$d" 1.2.0 >/dev/null
run "$d" >/dev/null 2>&1 && [ "$(cat "$d/rst-update.sh")" = "updater-1.2.0" ] \
  && [ "$(stat -c %a "$d/rst-update.sh")" = "$mode" ] && [ ! -e "$d/rst-update.sh.new" ] \
  && ok "self-update: host copy replaced from the bundle, mode kept" \
  || bad "self-update: host copy is '$(cat "$d/rst-update.sh")'"

# The real case: the running script is the one replaced. It must finish its
# own run (bash keeps reading the old inode) and leave the new copy behind.
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
cp "$SCRIPT" "$d/rst-update.sh"
stage "$d" 1.2.0 >/dev/null
out="$(SCRIPT="$d/rst-update.sh" run "$d" 2>&1)" \
  && grep -q 'old image kept' <<<"$out" && [ "$(cat "$d/rst-update.sh")" = "updater-1.2.0" ] \
  && ok "self-update: the running script finishes its run after replacing itself" \
  || bad "self-update: run broke after replacing itself: $(tail -2 <<<"$out")"

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
echo "updater-1.1.0" > "$d/rst-update.sh"
stage "$d" 1.2.0 >/dev/null; echo "500" > "$d/health_state"
run "$d" >/dev/null 2>&1; [ "$(cat "$d/rst-update.sh")" = "updater-1.1.0" ] \
  && ok "self-update: a failed install keeps the old updater" \
  || bad "self-update: failed install replaced the updater"

# --- 12. the 2.0.2 rename -------------------------------------------------
# A bundle with the pre-2.0.2 root directory still installs.
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
STEM=RST-Zabbix-AI-Copilot stage "$d" 1.2.0 >/dev/null
run "$d" >/dev/null 2>&1 && grep -q 'image-1.2.0' "$d/loaded" && grep -q 'GATEWAY_IMAGE_TAG=1.2.0' "$d/.env" \
  && ok "rename: a bundle with the old root directory installs" || bad "rename: old root directory refused"

# Rolling back to a release whose image has the old name: the old image is
# tagged under the name the compose file now runs.
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=2.0.1\n' > "$d/.env"
echo "rst-zabbix-ai-copilot-gateway:2.0.1" > "$d/running_image"
stage "$d" 2.0.2 >/dev/null
run "$d" >/dev/null 2>&1
grep -q '"previous_image_repo":"rst-zabbix-ai-copilot-gateway"' "$d/.rst-update/installed.json" \
  && grep -qx 'IMAGE_REPO=rst-zabbix-ai-copilot-gateway' "$d/.rst-update/rollback.env" \
  && ok "rename: install records the previous image repo" || bad "rename: previous image repo not recorded"
run "$d" --rollback >/dev/null 2>&1 && grep -q 'GATEWAY_IMAGE_TAG=2.0.1' "$d/.env" \
  && grep -qx 'rst-zabbix-ai-copilot-gateway:2.0.1 rst-ai-copilot-for-zabbix-gateway:2.0.1' "$d/tag.calls" \
  && ok "rename: --rollback re-tags the old-named image" || bad "rename: --rollback did not re-tag the old image"
run "$d" --prune-old >/dev/null 2>&1 && grep -q 'rm rst-zabbix-ai-copilot-gateway:2.0.1' "$d/image.calls" \
  && ok "rename: --prune-old removes the recorded old-named image" || bad "rename: --prune-old used the wrong name"

# A record from before 2.0.2 names no image: it means the old name.
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=2.0.2\n' > "$d/.env"
echo '{"installed_version":"2.0.2","previous":"2.0.1"}' > "$d/release/installed.json"
printf 'GATEWAY_IMAGE_TAG=2.0.1\n' > "$d/release/rollback.env"
run "$d" --rollback >/dev/null 2>&1 \
  && grep -qx 'rst-zabbix-ai-copilot-gateway:2.0.1 rst-ai-copilot-for-zabbix-gateway:2.0.1' "$d/tag.calls" \
  && ok "rename: a record without an image repo falls back to the old name" || bad "rename: legacy record fallback"
run "$d" --prune-old >/dev/null 2>&1 && grep -q 'rm rst-zabbix-ai-copilot-gateway:2.0.1' "$d/image.calls" \
  && ok "rename: --prune-old on a legacy record uses the old name" || bad "rename: legacy --prune-old"

# Same name (the normal case), or the image already there: nothing is tagged.
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=2.0.2\n' > "$d/.env"
echo "rst-ai-copilot-for-zabbix-gateway:2.0.2" > "$d/running_image"
stage "$d" 2.0.3 >/dev/null
run "$d" >/dev/null 2>&1; run "$d" --rollback >/dev/null 2>&1
[ ! -f "$d/tag.calls" ] && grep -q 'GATEWAY_IMAGE_TAG=2.0.2' "$d/.env" \
  && ok "rename: same-name rollback tags nothing" || bad "rename: same-name rollback tagged an image"

# Health failure right after the rename puts the old-named image back too.
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=2.0.1\n' > "$d/.env"
echo "rst-zabbix-ai-copilot-gateway:2.0.1" > "$d/running_image"
stage "$d" 2.0.2 >/dev/null; echo "500" > "$d/health_state"
run "$d" >/dev/null 2>&1
grep -q 'GATEWAY_IMAGE_TAG=2.0.1' "$d/.env" \
  && grep -qx 'rst-zabbix-ai-copilot-gateway:2.0.1 rst-ai-copilot-for-zabbix-gateway:2.0.1' "$d/tag.calls" \
  && ok "rename: health-fail rollback re-tags the old-named image" || bad "rename: health-fail rollback image"

# --- the gateway can write to $RELEASE_DIR: nothing in it may run or redirect root's writes
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=2.0.2\n' > "$d/.env"
printf '{"installed_version":"2.0.2","previous":"2.0.1|;1e touch %s/pwned #"}\n' "$d" > "$d/release/installed.json"
run "$d" --rollback >/dev/null 2>&1; rc=$?
[ "$rc" -ne 0 ] && [ ! -e "$d/pwned" ] && grep -qx 'GATEWAY_IMAGE_TAG=2.0.2' "$d/.env" \
  && ok "hostile installed.json: rollback refused, nothing executed" || bad "hostile installed.json was used"
printf '{"installed_version":"2.0.2","previous":"2.0.1","previous_image_repo":"evil/image"}\n' > "$d/release/installed.json"
run "$d" --rollback >/dev/null 2>&1 && bad "unknown previous image accepted" || ok "unknown previous image refused"

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=2.0.2\n' > "$d/.env"
echo '{"installed_version":"2.0.2","previous":"2.0.1"}' > "$d/host1"; cp "$d/host1" "$d/host1.orig"
ln -s "$d/host1" "$d/release/installed.json"; ln -s "$d/host1" "$d/release/rollback.env"
run "$d" --rollback >/dev/null 2>&1 && bad "a symlinked record was imported" || ok "a symlinked record in the release dir is not imported"
stage "$d" 2.0.3 >/dev/null; run "$d" >/dev/null 2>&1
cmp -s "$d/host1" "$d/host1.orig" && [ -L "$d/release/installed.json" ] \
  && grep -q '"installed_version":"2.0.3"' "$d/.rst-update/installed.json" \
  && ok "records are written outside the release dir only" || bad "the release dir was written to"
# What the gateway plants there after the one-time import counts for nothing.
rm "$d/release/installed.json"; echo '{"installed_version":"2.0.3","previous":"2.0.0"}' > "$d/release/installed.json"
run "$d" --rollback >/dev/null 2>&1; grep -qx 'GATEWAY_IMAGE_TAG=2.0.2' "$d/.env" \
  && ok "--rollback uses our own record, not the release dir's" || bad "--rollback used the planted record"

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=2.0.2\n' > "$d/.env"   # a "previous" newer than what runs
echo '{"installed_version":"2.0.2","previous":"2.0.9"}' > "$d/release/installed.json"
run "$d" --rollback >/dev/null 2>&1 && bad "implausible record imported" || ok "a record that does not fit the installation is not imported"

d="$(make_env)"; : > "$d/.env"   # no version in .env (a fresh deploy.sh install): ask docker
echo "rst-ai-copilot-for-zabbix-gateway:2.0.4" > "$d/running_image"
echo '{"installed_version":"2.0.3","previous":"2.0.0"}' > "$d/release/installed.json"
run "$d" --rollback >/dev/null 2>&1; [ ! -s "$d/.env" ] \
  && ok "a planted record is not imported when .env names no version" || bad "planted record imported: $(cat "$d/.env")"
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=2.0.4\n' > "$d/.env"
echo '{"installed_version":"2.0.4","previous":"2.0.3","previous_image_repo":"rst-ai-copilot-for-zabbix-gateway"}' > "$d/release/installed.json"
run "$d" --prune-old >/dev/null 2>&1 && grep -q 'rm rst-ai-copilot-for-zabbix-gateway:2.0.3' "$d/image.calls" \
  && ok "--prune-old works on records of an older script" || bad "--prune-old did not import the old records"

d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=2.0.4\n' > "$d/.env"
echo '{"installed_version":"2.0.4","previous":"2.0.3","previous_image_repo":"rst-ai-copilot-for-zabbix-gateway"}' > "$d/release/installed.json"
mkdir -p "$d/.rst-update/rollback.env"/x   # the write fails
run "$d" --prune-old >/dev/null 2>&1; [ ! -e "$d/.rst-update/.imported" ] && [ ! -e "$d/.rst-update/installed.json" ]; half=$?
rm -rf "$d/.rst-update/rollback.env"; run "$d" --prune-old >/dev/null 2>&1
[ "$half" = 0 ] && grep -q '"previous":"2.0.3"' "$d/.rst-update/installed.json" \
  && ok "a failed import is tried again on the next run" || bad "failed import not retried (half=$half)"

# --- update history: one line per started update ---------------------------
hist() { sed -n 's/.*"from":"\([^"]*\)","to":"\([^"]*\)","state":"\([^"]*\)".*"running":"\([^"]*\)"}$/\1 \2 \3 \4/p' "$1/.rst-update/public/history.jsonl" 2>/dev/null; }
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"
stage "$d" 1.2.0 >/dev/null; echo 500 > "$d/health_state"; run "$d" >/dev/null 2>&1
echo 200 > "$d/health_state"; run "$d" >/dev/null 2>&1
run "$d" >/dev/null 2>&1      # not newer: refused before anything started, not an update
run "$d" --rollback >/dev/null 2>&1
want="$(printf '1.1.0 1.2.0 rolled_back 1.1.0\n1.1.0 1.2.0 succeeded 1.2.0\n1.2.0 1.1.0 succeeded 1.1.0')"
[ "$(hist "$d")" = "$want" ] && ok "history: rolled back, succeeded, --rollback" || bad "history: $(hist "$d")"
d="$(make_env)"; printf 'GATEWAY_IMAGE_TAG=1.1.0\n' > "$d/.env"; stage "$d" 1.2.0 >/dev/null
printf '#!/usr/bin/env bash\n[ "$1" = load ] && exit 1\nexit 0\n' > "$d/bin/stub_docker"
run "$d" >/dev/null 2>&1; [ "$(hist "$d")" = "1.1.0 1.2.0 failed 1.1.0" ] \
  && ok "history: a failed docker load is recorded as failed" || bad "history after docker load failure: $(hist "$d")"

rm -rf "$KEYS"
echo "-----"
echo "rst-update.sh: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
