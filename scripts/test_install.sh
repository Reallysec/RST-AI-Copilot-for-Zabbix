#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
# Tests for install.sh's download sources and release-signature checks (--download-only;
# no docker, no network). The China mirror and a fake GitHub are local file:// trees,
# signed with a throwaway key; real GitHub is made unreachable through a dead proxy, so
# the automatic fallback is exercised without touching the internet.
# Run: bash scripts/test_install.sh
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/install.sh"
PASS=0; FAIL=0
ok()  { echo "PASS: $1"; PASS=$((PASS+1)); }
bad() { echo "FAIL: $1"; FAIL=$((FAIL+1)); }

T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
url() { local r; r="$(cd "$1" && (pwd -W 2>/dev/null || pwd))"; echo "file:///${r#/}"; }  # Git Bash curl wants D:/...

# Throwaway release key (and a second one for forgeries); install.sh trusts $RELEASE_PUBKEY.
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$T/key.pem" 2>/dev/null
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$T/evil.pem" 2>/dev/null
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$T/old.pem" 2>/dev/null
openssl pkey -in "$T/key.pem" -pubout -out "$T/pub.pem"
export RELEASE_PUBKEY="$T/pub.pem"
# The fixtures use small version numbers; only the legacy-name test below sits before the cutoff.
export RST_LEGACY_STEM_BEFORE=1.0.0 RST_PINNED_RELEASES="none -"  # and the real pinned versions stay out of the way

# token <manifest version> <bundle sha256> [key] -> release-manifest.token on stdout
token() {
  local p
  p="$(printf '{"app_id":"rst_zabbix_ai_copilot","artifacts":[{"kind":"bundle","sha256":"%s","size":1}],"created_at":"","min_updater_version":1,"min_upgrade_from":"","release_version":"%s"}' \
    "$2" "$1" | base64 | tr -d '\n')"
  printf '%s.%s\n' "$p" "$(printf '%s' "$p" | openssl dgst -sha256 -sigopt rsa_padding_mode:pss \
    -sigopt rsa_pss_saltlen:-1 -sign "${3:-$T/key.pem}" | base64 | tr -d '\n')"
}
# mk <dir> <version> [token: signed (default) | none | evil | v=<other version>]
mk() {
  local d="$1" v="$2" a="${STEM_OVERRIDE:-RST-AI-Copilot-for-Zabbix}-$2.tar.gz" sha
  mkdir -p "$d"; echo "bundle $v" > "$d/$a"
  (cd "$d" && sha256sum "$a" > "$a.sha256")
  sha="$(sha256sum "$d/$a" | cut -d' ' -f1)"
  case "${3:-signed}" in
    signed) token "$v" "$sha" > "$d/release-manifest.token" ;;
    old)    token "$v" "$sha" "$T/old.pem" > "$d/release-manifest.token" ;;
    evil)   token "$v" "$sha" "$T/evil.pem" > "$d/release-manifest.token" ;;
    v=*)    token "${3#v=}" "$sha" > "$d/release-manifest.token" ;;
    none)   ;;
  esac
}

# Fake COS layout: rst-ai-copilot-for-zabbix/<version>/<file> + latest/VERSION
C="$T/cos/rst-ai-copilot-for-zabbix"
mk "$C/1.0.0" 1.0.0; mk "$C/1.0.1" 1.0.1
mk "$C/2.0.0" 2.0.0 evil; mk "$C/2.1.0" 2.1.0 v=2.0.0; mk "$C/2.2.0" 2.2.0 none
mkdir -p "$C/latest"; echo 1.0.1 > "$C/latest/VERSION"
COS="$(url "$T/cos")"
# Fake GitHub: releases/download/v<version>/<file> + the releases API listing.
G="$T/gh/download"
mk "$G/v1.0.0" 1.0.0; mk "$G/v1.0.1" 1.0.1; mk "$G/v1.0.2" 1.0.2 none
mkdir -p "$G/v2.2.0"; token 2.2.0 "$(sha256sum "$C/2.2.0/RST-AI-Copilot-for-Zabbix-2.2.0.tar.gz" | cut -d' ' -f1)" \
  > "$G/v2.2.0/release-manifest.token"   # the mirror lacks this token; GitHub has it
printf '[{"tag_name": "v1.0.2"}, {"tag_name": "v1.0.1"}, {"tag_name": "v1.0.0"}]' > "$T/gh/api.json"
GH=(env RST_GITHUB_BASE="$(url "$T/gh")" RST_GITHUB_API="$(url "$T/gh")/api.json")
DEAD=(env https_proxy=http://127.0.0.1:9 HTTPS_PROXY=http://127.0.0.1:9)

run() {  # workdir, args... -> output in $out, status in $rc
  local w="$1"; shift; mkdir -p "$w"
  out="$(cd "$w" && "$@" 2>&1)"; rc=$?
}
none_in() { ! ls "$1"/*.tar.gz >/dev/null 2>&1; }

run "$T/w1" env RST_COS_BASE="$COS" bash "$SCRIPT" --mirror cn --download-only
[ "$rc" = 0 ] && [ -f "$T/w1/RST-AI-Copilot-for-Zabbix-1.0.1.tar.gz" ] && echo "$out" | grep -q 'signed manifest OK' \
  && ok "--mirror cn downloads latest/VERSION from the mirror, signature verified" || bad "--mirror cn ($out)"

run "$T/w2" env RST_COS_BASE="$COS" RST_MIRROR=cn bash "$SCRIPT" --version v1.0.0 --download-only
[ "$rc" = 0 ] && [ -f "$T/w2/RST-AI-Copilot-for-Zabbix-1.0.0.tar.gz" ] \
  && ok "RST_MIRROR=cn + --version picks that version" || bad "--version via mirror ($out)"

run "$T/w3" "${DEAD[@]}" RST_COS_BASE="$COS" bash "$SCRIPT" --download-only
[ "$rc" = 0 ] && [ -f "$T/w3/RST-AI-Copilot-for-Zabbix-1.0.1.tar.gz" ] && echo "$out" | grep -q 'download from github failed' \
  && ok "GitHub unreachable -> falls back to the mirror" || bad "fallback ($out)"

run "$T/w4" "${DEAD[@]}" RST_COS_BASE="$COS" bash "$SCRIPT" --mirror github --download-only
[ "$rc" != 0 ] && none_in "$T/w4" \
  && ok "--mirror github never uses the mirror" || bad "--mirror github ($out)"

run "$T/w5" "${DEAD[@]}" env -u RST_COS_BASE bash "$SCRIPT" --download-only
[ "$rc" != 0 ] && echo "$out" | grep -q 'China mirror not configured' \
  && ok "placeholder mirror is skipped with a message" || bad "placeholder ($out)"

run "$T/w7" bash "$SCRIPT" --mirror nope --download-only
[ "$rc" != 0 ] && echo "$out" | grep -q 'must be github or cn' \
  && ok "rejects an unknown --mirror" || bad "bad --mirror ($out)"

run "$T/s1" "${GH[@]}" bash "$SCRIPT" --mirror github --version 1.0.0 --download-only
[ "$rc" = 0 ] && [ -f "$T/s1/RST-AI-Copilot-for-Zabbix-1.0.0.tar.gz" ] && echo "$out" | grep -q 'matches the signed release' \
  && ok "GitHub: valid signed release installs" || bad "valid github ($out)"

run "$T/s2" env RST_COS_BASE="$COS" bash "$SCRIPT" --mirror cn --version 2.0.0 --download-only
[ "$rc" != 0 ] && none_in "$T/s2" && echo "$out" | grep -q 'signature check FAILED' \
  && ok "forged signature is refused, no archive left" || bad "forged signature ($out)"

run "$T/s3" env RST_COS_BASE="$COS" bash "$SCRIPT" --mirror cn --version 2.1.0 --download-only
[ "$rc" != 0 ] && none_in "$T/s3" && echo "$out" | grep -q 'another version' \
  && ok "validly signed token for another version is refused" || bad "wrong version ($out)"

run "$T/s4" "${GH[@]}" bash "$SCRIPT" --mirror github --download-only
[ "$rc" = 0 ] && [ -f "$T/s4/RST-AI-Copilot-for-Zabbix-1.0.1.tar.gz" ] \
  && echo "$out" | grep -q '1.0.2 is not signed yet' && echo "$out" | grep -q 'installing 1.0.1' \
  && ok "newest release unsigned -> installs the previous signed one, says why" || bad "unsigned newest ($out)"

run "$T/s5" "${GH[@]}" bash "$SCRIPT" --mirror github --version 1.0.2 --download-only
[ "$rc" != 0 ] && none_in "$T/s5" && echo "$out" | grep -q 'never installed unsigned' \
  && ok "pinned version without a token fails, no fallback" || bad "pinned unsigned ($out)"

run "$T/s6" "${GH[@]}" RST_COS_BASE="$COS" bash "$SCRIPT" --mirror cn --version 2.2.0 --download-only
[ "$rc" = 0 ] && [ -f "$T/s6/RST-AI-Copilot-for-Zabbix-2.2.0.tar.gz" ] && echo "$out" | grep -q 'using the one on GitHub' \
  && ok "mirror without a token -> verifies with GitHub's token, archive from the mirror" || bad "cn token fallback ($out)"

# Releases from before the current key are pinned by sha256; their old signature counts for nothing.
A5="RST-AI-Copilot-for-Zabbix-1.0.5.tar.gz"
mk "$G/v1.0.5" 1.0.5 old; mk "$G/v1.0.4" 1.0.4 old; mk "$G/v1.0.05" 1.0.05 old
PIN=(RST_PINNED_RELEASES="1.0.5 $(sha256sum "$G/v1.0.5/$A5" | cut -d' ' -f1)")
run "$T/k1" "${GH[@]}" "${PIN[@]}" bash "$SCRIPT" --mirror github --version 1.0.5 --download-only
[ "$rc" = 0 ] && [ -f "$T/k1/$A5" ] && ok "pinned old release installs" || bad "pinned release ($out)"
for v in 1.0.4 1.0.05; do   # older than the pinned one, and an alias of it
  run "$T/k-$v" "${GH[@]}" "${PIN[@]}" bash "$SCRIPT" --mirror github --version "$v" --download-only
  [ "$rc" != 0 ] && none_in "$T/k-$v" && echo "$out" | grep -q 'signature check FAILED' \
    && ok "old key: refused for $v, which is not pinned" || bad "old key for $v ($out)"
done
echo tampered >> "$G/v1.0.5/$A5"; token 1.0.5 "$(sha256sum "$G/v1.0.5/$A5" | cut -d' ' -f1)" "$T/old.pem" > "$G/v1.0.5/release-manifest.token"
run "$T/k3" "${GH[@]}" "${PIN[@]}" bash "$SCRIPT" --mirror github --version 1.0.5 --download-only
[ "$rc" != 0 ] && ! [ -f "$T/k3/$A5" ] && echo "$out" | grep -q 'not the signed release' \
  && ok "pinned release replaced and signed again with the old key is refused" || bad "replaced pinned release ($out)"

# A release from before the rename (here: before the 1.0.0 cutoff) is archived under the old name.
STEM_OVERRIDE=RST-Zabbix-AI-Copilot mk "$G/v0.9.0" 0.9.0
run "$T/s7" "${GH[@]}" bash "$SCRIPT" --mirror github --version 0.9.0 --download-only
[ "$rc" = 0 ] && [ -f "$T/s7/RST-Zabbix-AI-Copilot-0.9.0.tar.gz" ] && echo "$out" | grep -q 'matches the signed release' \
  && echo "$out" | grep -q 'cd RST-Zabbix-AI-Copilot-0.9.0 ' \
  && ok "pre-rename version: old archive name downloaded and verified" || bad "legacy archive name ($out)"

# Full install (no --download-only) into a pre-2.0.2 directory. The bundle is a real tar
# whose deploy.sh only records its arguments (deploy.sh itself asks nothing).
# uname/id/docker are stubbed so the Linux + root + docker preflight passes anywhere.
SB="$T/stubbin"; mkdir -p "$SB"
for s in "uname:echo Linux" "id:echo 0" "docker:exit 0"; do
  printf '#!/bin/sh\n%s\n' "${s#*:}" > "$SB/${s%%:*}"
done
chmod +x "$SB"/*
GH+=(PATH="$SB:$PATH")
B="$T/b/RST-AI-Copilot-for-Zabbix-3.0.0"; mkdir -p "$B"
printf '#!/bin/sh\necho "$@" > deploy.args\n' > "$B/deploy.sh"; chmod +x "$B/deploy.sh"
mkdir -p "$G/v3.0.0"; tar czf "$G/v3.0.0/RST-AI-Copilot-for-Zabbix-3.0.0.tar.gz" -C "$T/b" RST-AI-Copilot-for-Zabbix-3.0.0
token 3.0.0 "$(sha256sum "$G/v3.0.0/RST-AI-Copilot-for-Zabbix-3.0.0.tar.gz" | cut -d' ' -f1)" > "$G/v3.0.0/release-manifest.token"
L="$T/legacy"; mkdir -p "$L"; echo KEEP=1 > "$L/.env"; : > "$L/RST-Zabbix-AI-Copilot-images-2.0.1.tar"
run "$T/i1" "${GH[@]}" RST_LEGACY_DIR="$L" bash "$SCRIPT" --mirror github --version 3.0.0
[ -f "$L/deploy.sh" ] && grep -q KEEP=1 "$L/.env" && ! [ -e "$L/RST-Zabbix-AI-Copilot-images-2.0.1.tar" ] \
  && echo "$out" | grep -q -- "-> $L" \
  && ok "pre-2.0.2 install dir with .env is upgraded in place, old image tar removed" || bad "legacy dir ($out)"
N="$T/new"; L2="$T/legacy2"; mkdir -p "$L2"; echo KEEP=1 > "$L2/.env"
run "$T/i2" "${GH[@]}" RST_LEGACY_DIR="$L2" bash "$SCRIPT" --mirror github --version 3.0.0 --dir "$N"
[ -f "$N/deploy.sh" ] && ! [ -e "$L2/deploy.sh" ] \
  && ok "--dir wins over the pre-2.0.2 install dir" || bad "--dir with legacy ($out)"
N3="$T/new3"
run "$T/i3" "${GH[@]}" bash "$SCRIPT" --mirror github --version 3.0.0 --dir "$N3" --site "copilot.corp.local 10.0.0.5"
[ "$rc" = 0 ] && [ "$(cat "$N3/deploy.args" 2>/dev/null)" = "--site copilot.corp.local 10.0.0.5" ] \
  && ok "--site is passed to deploy.sh" || bad "--site passthrough ($out)"

# Upgrade: the notes of every version in between, warnings last; nothing asked without a terminal.
printf '# Changelog\n\n## [3.0.0] - 2026-01-03\n\n### 升级前请注意\n\nWARN-300\n\n### 新增\n\nNEW-300\n\n## [2.10.0] - 2026-01-02\n\n### 修复\n\nFIX-2100\n\n## [2.9.0] - 2026-01-01\n\nOLD-290\n' > "$B/CHANGELOG.md"
# The real deploy.sh prints the notes; its install part is replaced.
{ sed '/^banner .*一键部署"$/,$d' "$HERE/../deploy.sh"; echo 'echo "$RST_FROM_VERSION $RST_UPGRADE_CONFIRMED" > from'; } | tr -d '\r' > "$B/deploy.sh"
A3="$G/v3.0.0/RST-AI-Copilot-for-Zabbix-3.0.0.tar.gz"
tar czf "$A3" -C "$T/b" RST-AI-Copilot-for-Zabbix-3.0.0; token 3.0.0 "$(sha256sum "$A3" | cut -d' ' -f1)" > "$G/v3.0.0/release-manifest.token"
U="$T/up"; mkdir -p "$U"; echo GATEWAY_IMAGE_TAG=2.9.0 > "$U/.env"
run "$T/i4" "${GH[@]}" bash "$SCRIPT" --mirror github --version 3.0.0 --dir "$U" --yes
[ "$rc" = 0 ] && [ "$(cat "$U/from" 2>/dev/null)" = "2.9.0 1" ] && ! grep -q OLD-290 <<<"$out" \
  && [ "$(grep -oE 'NEW-300|FIX-2100|WARN-300' <<<"$out" | tr '\n' ' ')" = "NEW-300 FIX-2100 WARN-300 " ] \
  && ok "upgrade shows the notes of every skipped version" || bad "upgrade notes ($out)"
# An earlier try stopped half-way: .env already names the new version, the notes still start at the old one.
echo GATEWAY_IMAGE_TAG=3.0.0 > "$U/.env"; mkdir -p "$U/.rst-update"; echo "2.9.0 3.0.0" > "$U/.rst-update/installer-pending"
run "$T/i6" "${GH[@]}" bash "$SCRIPT" --mirror github --version 3.0.0 --dir "$U"
[ "$rc" = 0 ] && grep -q FIX-2100 <<<"$out" && [ "$(cat "$U/from")" = "2.9.0 1" ] \
  && ok "upgrade retried after a failure still knows the old version" || bad "retried upgrade ($out)"
# A leftover from an older version (it was only slow to start) must not count for the next one.
echo GATEWAY_IMAGE_TAG=2.9.0 > "$U/.env"; echo "2.0.0 2.9.0" > "$U/.rst-update/installer-pending"
run "$T/i7" "${GH[@]}" bash "$SCRIPT" --mirror github --version 3.0.0 --dir "$U"
[ "$rc" = 0 ] && [ "$(cat "$U/from")" = "2.9.0 1" ] \
  && ok "upgrade ignores the leftover of an earlier version" || bad "stale leftover used ($(cat "$U/from"))"
if command -v script >/dev/null && script -qec true /dev/null >/dev/null 2>&1; then
  U2="$T/up2"; mkdir -p "$U2"; echo GATEWAY_IMAGE_TAG=2.9.0 > "$U2/.env"
  mkdir -p "$T/i5"; out="$(cd "$T/i5" && echo n | script -qec "${GH[*]@Q} bash $SCRIPT --mirror github --version 3.0.0 --dir $U2" /dev/null 2>&1)"
  grep -q 'was not changed' <<<"$out" && ! [ -e "$U2/deploy.sh" ] \
    && ok "upgrade declined at the prompt: nothing unpacked" || bad "declined upgrade ($out)"
fi

# Last: tampers with the mirror's 1.0.1 archive (its token stays valid).
echo tampered >> "$C/1.0.1/RST-AI-Copilot-for-Zabbix-1.0.1.tar.gz"
(cd "$C/1.0.1" && sha256sum RST-AI-Copilot-for-Zabbix-1.0.1.tar.gz > RST-AI-Copilot-for-Zabbix-1.0.1.tar.gz.sha256)
run "$T/w6" "${DEAD[@]}" RST_COS_BASE="$COS" bash "$SCRIPT" --mirror cn --download-only
[ "$rc" != 0 ] && ! [ -f "$T/w6/RST-AI-Copilot-for-Zabbix-1.0.1.tar.gz" ] && echo "$out" | grep -q 'not the signed release' \
  && ok "archive not matching the signed sha256 is refused and deleted (even with a matching .sha256)" || bad "sha mismatch ($out)"

echo "---"; echo "PASS=$PASS FAIL=$FAIL"
[ "$FAIL" = 0 ]
