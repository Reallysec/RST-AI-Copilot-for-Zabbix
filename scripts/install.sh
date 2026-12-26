#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
# One-command installer for RST AI Copilot for Zabbix.
#
#   curl -fsSL https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/releases/latest/download/install.sh | sudo bash
#
# Options: --version <x.y.z> (default: the newest signed release)   --dir <path> (default below)
#          --mirror github|cn   github: GitHub Releases only; cn: China mirror (Tencent COS) first,
#                               GitHub second. Default: GitHub first, the China mirror when it fails.
#                               Same as env RST_MIRROR=github|cn.
#          --site "<host or IP> ..."   address(es) analysts open (default: this host's IP + hostname)
#          --yes   upgrade without asking (also: no terminal, e.g. cron or a configuration tool)
#          --download-only   verify and save the archive in the current directory, deploy nothing
#                            (carry it to an air-gapped host and run deploy.sh there)
#
# Both editions are the same archive: it runs as the free, open source Community Edition;
# activating a license in Settings -> License unlocks the Enterprise features in place.
# Every release is checked against its signed manifest (release-manifest.token, signed with
# the Reallysec release key embedded below): the archive must match the signed sha256, or
# nothing is installed. Without --version the newest signed release is installed (a release
# whose manifest is not uploaded yet, minutes after the build, is skipped with a message).
# A new install asks nothing: Zabbix, the LLM and the license are configured in the web UI
# afterwards, and the admin password is generated and printed at the end.
# Re-running it (a newer version) shows the notes of every version in between and asks before
# it changes anything; .env and state/machine-id in the install directory are kept.
set -euo pipefail

PRODUCT="RST AI Copilot for Zabbix"
STEM="RST-AI-Copilot-for-Zabbix"                     # archive: <STEM>-<version>.tar.gz
# Releases before the 2.0.2 rename are archived as <LEGACY_STEM>-<version>.tar.gz. The
# signed manifest pins only the sha256, so those archives verify as they are.
LEGACY_STEM="RST-Zabbix-AI-Copilot"
LEGACY_STEM_BEFORE="${RST_LEGACY_STEM_BEFORE:-2.0.2}"  # overridable for the tests
GH_REPO="reallysec/RST-AI-Copilot-for-Zabbix"
DIR="/opt/rst-ai-copilot-for-zabbix"
# Installs from before the 2.0.2 rename live here. Keep upgrading them in place: the
# directory names the compose project (so the data volumes) and holds state/machine-id
# (the licence's hardware fingerprint), so a fresh directory would look like data loss
# and need the licence activated again. --dir still wins. RST_LEGACY_DIR is for the tests.
LEGACY_DIR="${RST_LEGACY_DIR:-/opt/rst-zabbix-ai-copilot}"
[ -f "$LEGACY_DIR/.env" ] && DIR="$LEGACY_DIR"
# China mirror (Tencent COS): <base>/rst-ai-copilot-for-zabbix/<version>/<file> and .../latest/VERSION.
# The bucket does not exist yet — this default is a PLACEHOLDER. Until it is replaced (or
# RST_COS_BASE is set) the mirror is skipped instead of trying a bogus host.
COS_PLACEHOLDER="https://rst-releases-XXXXXXXX.cos.ap-shanghai.myqcloud.com"
COS_BASE="${RST_COS_BASE:-$COS_PLACEHOLDER}"
COS_PREFIX="rst-ai-copilot-for-zabbix"
# GitHub endpoints; overridable so the tests can run offline against file:// trees.
# Nothing here is trusted: only the signature below is.
GH_BASE="${RST_GITHUB_BASE:-https://github.com/$GH_REPO/releases}"
GH_API="${RST_GITHUB_API:-https://api.github.com/repos/$GH_REPO/releases?per_page=10}"
TOKEN="release-manifest.token"
APP_ID="rst_zabbix_ai_copilot"
# Release signing key, public half (same as in deploy/rst-update.sh and the gateway).
# RELEASE_PUBKEY (a PEM path) replaces it for tests; `sudo bash` drops the caller's
# environment, so a customer install uses the embedded key.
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
# Releases from before that key: "<version> <archive sha256>". They were signed with the
# license key, which vouches for nothing here, so their archives are pinned instead.
PINNED_RELEASES="${RST_PINNED_RELEASES:-2.0.0 213f8d460a72e6fffc07098abee1e92de53861ece74aae180740bba57fed50bc
2.0.1 e7069cbe475a8fefbbb68455526166e027310c7eedda2ca7bd8cdd8502184455
2.0.2 cb4193d2d486516491862309585bf8e2899eb4d332b2099b4942bf938efe218c
2.0.3 fe564f8255d38517ab268cc00777ce707f842a87236b4b760010a3f36a745236
2.0.4 e471da6d2fed44cb919567b08897585654d80ea44f15da37215ef8e1bf96f481
2.1.0 4df21e08003f63548deb353ecdcccbfc90e6b51d33aae108aa54aa05db013487
2.1.1 869592b5e8c1c5905d5edfa39ff670772352fa795e57e4663dc1c094818118fe
2.2.0 07fab4696aff2d3cf268353c8a97ba428ae7fac1570b3086a38e0aee0071dc4f
2.2.1 7f8ef80fd1a38d83a20363fff1cac02e5d5d05eedb73dc7c391f124e65144b59
2.2.2 e2988f23fbaea94c539cae6a1747f4e6a82321f7ecc5f9fc61c7fe79f7138bf6
2.2.3 722f88e460329fcfa8c278b55bec63b99f000d9eaaaa8625838b8439a9cdff5e}"  # overridable for the tests

VERSION=""; DOWNLOAD_ONLY=0; MIRROR="${RST_MIRROR:-}"; SITE=""; YES=0
while [ $# -gt 0 ]; do
  case "$1" in
    --download-only) DOWNLOAD_ONLY=1; shift ;;
    -y|--yes)  YES=1; shift ;;
    --version) VERSION="${2#v}"; shift 2 ;;
    --dir)     DIR="${2:?}"; shift 2 ;;
    --mirror)  MIRROR="${2:?}"; shift 2 ;;
    --site)    SITE="${2:?}"; shift 2 ;;
    -h|--help) sed -n '4,27p' "$0" 2>/dev/null || true; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

say()  { printf '%s\n' "$*"; }
fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

case "$MIRROR" in
  "")     ORDER="github cn" ;;
  github) ORDER="github" ;;
  cn)     ORDER="cn github" ;;
  *) fail "--mirror must be github or cn" ;;
esac
[ -z "$VERSION" ] || printf '%s' "$VERSION" | grep -Eq '^[0-9]+(\.[0-9]+)*$' || fail "bad --version: $VERSION"

# ── preflight ────────────────────────────────────────────────────────────────
for c in curl tar sha256sum base64; do command -v "$c" >/dev/null || fail "missing command: $c"; done
command -v openssl >/dev/null || fail "openssl is required to verify the release signature. \
Install it first: apt-get install -y openssl (Debian/Ubuntu) or yum install -y openssl (RHEL/CentOS)."
if [ "$DOWNLOAD_ONLY" = 0 ]; then
  [ "$(uname -s)" = Linux ] || fail "Linux only."
  [ "$(id -u)" = 0 ] || fail "run as root: pipe to 'sudo bash'."
  command -v docker >/dev/null || fail "Docker Engine 24+ is required. Install it first, e.g.: curl -fsSL https://get.docker.com | sh"
  docker compose version >/dev/null 2>&1 || fail "Docker Compose v2 is required (the docker compose plugin)."
fi

# Scratch space for the manifest (and, when installing, the archive).
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
if [ -n "$RELEASE_PUBKEY" ]; then cp "$RELEASE_PUBKEY" "$WORK/pub.pem"
else printf '%s\n' "$EMBEDDED_PUBKEY" > "$WORK/pub.pem"; fi

# A stalled GitHub download (common from mainland China) counts as a failure: give up
# below 10 KB/s for 30 s so the mirror gets its turn.
CURL=(curl -fL --retry 2 --connect-timeout 15 --speed-limit 10240 --speed-time 30)

# Latest version from the /releases/latest redirect (no API call, no rate limit).
github_latest() {
  local u; u="$("${CURL[@]}" -sS -o /dev/null -w '%{url_effective}' "$GH_BASE/latest" 2>/dev/null)" || return 1
  u="${u##*/}"
  case "$u" in v[0-9]*) printf '%s' "${u#v}" ;; *) return 1 ;; esac
}
cos_latest() { "${CURL[@]}" -sS "$COS_BASE/$COS_PREFIX/latest/VERSION" 2>/dev/null | tr -d ' \r\n'; }
# Recent release versions, newest first. Only called when the newest release is not
# signed yet (unauthenticated API, 60 calls/hour per IP).
# ponytail: prereleases are listed too; they are only tried when not newer than the latest.
github_versions() {
  "${CURL[@]}" -sS "$GH_API" 2>/dev/null | grep -o '"tag_name": *"v[0-9][0-9.]*"' | sed 's/.*"v//; s/"$//'
}
newer() { [ "$1" != "$2" ] && [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | tail -1)" = "$1" ]; }  # $1 > $2

dl_base() {  # src version
  case "$1" in
    github) printf '%s' "$GH_BASE/download/v$2" ;;
    cn)     printf '%s' "$COS_BASE/$COS_PREFIX/$2" ;;
  esac
}

# Fetch the signed manifest of <version> into $WORK/token. The mirror may not have it
# (it is uploaded after the build); GitHub's copy is then just as good: the signature
# is what is trusted, not the host.
fetch_token() {  # src version
  rm -f "$WORK/token"
  "${CURL[@]}" -sS -o "$WORK/token" "$(dl_base "$1" "$2")/$TOKEN" 2>/dev/null && return 0
  if [ "$1" = cn ] && "${CURL[@]}" -sS -o "$WORK/token" "$(dl_base github "$2")/$TOKEN" 2>/dev/null; then
    say "== $2: the China mirror has no $TOKEN; using the one on GitHub"; return 0
  fi
  rm -f "$WORK/token"; return 1
}

# Verify $WORK/token for <version>: signature, product, version. Sets SIGNED_SHA.
# Any failure exits: a bad manifest means someone is serving a forged release.
verify_token() {  # version
  local payload_b64 sig_b64 payload bad="$1: $TOKEN is malformed. Nothing was installed."
  SIGNED_SHA="$(awk -v v="$1" '$1 "" == v "" { print $2 }' <<<"$PINNED_RELEASES")"
  [ -z "$SIGNED_SHA" ] || return 0
  IFS=. read -r payload_b64 sig_b64 _ < <(tr -d '\r\n' < "$WORK/token"; echo)
  [ -n "$payload_b64" ] && [ -n "$sig_b64" ] || fail "$bad"
  printf '%s' "$payload_b64" > "$WORK/payload"
  printf '%s' "$sig_b64" | base64 -d > "$WORK/sig" 2>/dev/null || fail "$bad"
  openssl dgst -sha256 -sigopt rsa_padding_mode:pss -sigopt rsa_pss_saltlen:-2 \
    -verify "$WORK/pub.pem" -signature "$WORK/sig" "$WORK/payload" >/dev/null 2>&1 \
    || fail "release signature check FAILED for $1: it was not signed by Reallysec. Nothing was installed."
  payload="$(base64 -d < "$WORK/payload" 2>/dev/null)" || fail "$bad"
  printf '%s' "$payload" | grep -q "\"app_id\":\"$APP_ID\"" \
    || fail "$1: the signed manifest is for another product. Nothing was installed."
  printf '%s' "$payload" | grep -q "\"release_version\":\"$1\"" \
    || fail "the signed manifest fetched for $1 is for another version. Nothing was installed."
  SIGNED_SHA="$(printf '%s' "$payload" | grep -o '{[^{}]*"kind":"bundle"[^{}]*}' \
    | sed -n 's/.*"sha256":"\([0-9a-f]\{64\}\)".*/\1/p' | head -1)"
  [ -n "$SIGNED_SHA" ] || fail "$1: the signed manifest lists no delivery bundle. Nothing was installed."
}

# Pick the version to install from <src> and fetch its manifest into $WORK/token.
# A pinned --version must have one; otherwise the newest release is preferred, then the
# newest one that is already signed.
pick_version() {  # src -> sets V
  local latest="" c
  if [ -n "$VERSION" ]; then
    V="$VERSION"
    fetch_token "$1" "$V" && return 0
    say "== $V: no signed manifest ($TOKEN) via $1; a pinned version is never installed unsigned"
    return 1
  fi
  case "$1" in github) latest="$(github_latest)" || latest="" ;; cn) latest="$(cos_latest)" || latest="" ;; esac
  if [ -n "$latest" ]; then
    V="$latest"; fetch_token "$1" "$V" && return 0
    say "== $V is not signed yet (no $TOKEN; it is uploaded a few minutes after the build); trying older releases"
  fi
  for c in $(github_versions); do
    [ "$c" = "$latest" ] && continue
    [ -n "$latest" ] && newer "$c" "$latest" && continue
    V="$c"
    if fetch_token "$1" "$V"; then
      say "== installing $V, the newest signed release; re-run later to get a newer one once it is signed"
      return 0
    fi
    say "== $V is not signed yet (no $TOKEN); trying older releases"
  done
  return 1
}

# Download + verify from one source into the current directory. Returns non-zero when the
# source is unreachable (the caller tries the next one); exits on anything forged.
get_from() {  # github|cn
  local base actual
  if [ "$1" = cn ] && [ "$COS_BASE" = "$COS_PLACEHOLDER" ]; then
    say "== China mirror not configured yet (set RST_COS_BASE); skipping it"; return 1
  fi
  pick_version "$1" || return 1
  verify_token "$V"
  base="$(dl_base "$1" "$V")"
  ARCHIVE="$STEM-$V.tar.gz"
  newer "$LEGACY_STEM_BEFORE" "$V" && ARCHIVE="$LEGACY_STEM-$V.tar.gz"
  say "== $PRODUCT $V: signed manifest OK; downloading from $base"
  # No .sha256 download: it comes from the same host as the archive, so it proves
  # nothing the signed sha256 doesn't.
  "${CURL[@]}" -o "$ARCHIVE" "$base/$ARCHIVE" || { rm -f "$ARCHIVE"; return 1; }
  actual="$(sha256sum "$ARCHIVE" | cut -d' ' -f1)"
  if [ "$actual" != "$SIGNED_SHA" ]; then
    rm -f "$ARCHIVE"
    fail "$ARCHIVE is not the signed release (sha256 $actual, signed $SIGNED_SHA); deleted it. Nothing was installed."
  fi
  say "== $ARCHIVE: sha256 matches the signed release"
  VERSION="$V"
}
fetch_bundle() {
  local s
  for s in $ORDER; do
    get_from "$s" && return 0
    say "== download from $s failed"
  done
  fail "could not download a signed release (tried: $ORDER). Check the version and the network."
}

if [ "$DOWNLOAD_ONLY" = 1 ]; then
  fetch_bundle
  # Bundles from before 2.0.2 unpack into the old RST-Zabbix-AI-Copilot-<v>/ root.
  # Read only the first entry (head closes the pipe early, so tar's SIGPIPE is swallowed under pipefail).
  top="$({ tar tzf "$ARCHIVE" 2>/dev/null || true; } | head -n1 | sed 's|^\./||; s|/.*||')"
  say "== saved $PWD/$ARCHIVE; on the target host: tar xzf $ARCHIVE && cd ${top:-${ARCHIVE%.tar.gz}} && ./deploy.sh"
  exit 0
fi

cd "$WORK"
fetch_bundle
say "== $PRODUCT $VERSION -> $DIR"

# ── upgrade: what changes, before anything does ──────────────────────────────
# The version installed in $DIR: .env, else the gateway container, else the compose default.
installed_version() {
  local v c
  v="$(sed -n 's/^GATEWAY_IMAGE_TAG=//p' "$DIR/.env" | tail -1)"
  for c in rst-ai-copilot-for-zabbix-gateway rst-ai-copilot-for-zabbix-sso-gateway rst-zabbix-ai-copilot-gateway; do
    [ -n "$v" ] || v="$(docker inspect --format '{{.Config.Image}}' "$c" 2>/dev/null | sed 's/.*://')" || v=""
  done
  [ -n "$v" ] || v="$(sed -n 's/.*GATEWAY_IMAGE_TAG:-\([0-9][^}]*\)}.*/\1/p' "$DIR/docker-compose.prod.yml" 2>/dev/null | head -1)" || v=""
  printf '%s' "$v" | grep -E '^[0-9]+\.[0-9]+\.[0-9]+$' || true
}
if [ -f "$DIR/.env" ]; then
  RST_FROM_VERSION="$(installed_version)"
  # An earlier try of this same version that did not finish has already moved .env to it.
  read -r p_from p_to < "$DIR/.rst-update/installer-pending" 2>/dev/null || true
  [ -z "${p_from:-}" ] || [ "${p_to:-}" != "$RST_FROM_VERSION" ] || [ "$p_to" != "$VERSION" ] || RST_FROM_VERSION="$p_from"
  export RST_FROM_VERSION
  # The new version's deploy.sh prints the notes and asks (bundles up to 2.2.3 cannot).
  mkdir "$WORK/new"
  tar xzf "$ARCHIVE" -C "$WORK/new" --strip-components=1 --wildcards '*/deploy.sh' '*/CHANGELOG.md' 2>/dev/null || true
  if [ -n "$RST_FROM_VERSION" ] && grep -qs -- '--confirm-upgrade)' "$WORK/new/deploy.sh"; then
    yes=(); [ "$YES" = 0 ] || yes=(--yes)
    (cd "$WORK/new" && bash ./deploy.sh ${yes[@]+"${yes[@]}"} --confirm-upgrade "$RST_FROM_VERSION" "$VERSION" </dev/null) || exit 1
    export RST_UPGRADE_CONFIRMED=1
  fi
fi

# ── unpack into the fixed directory ──────────────────────────────────────────
# The archive carries no .env and no state/, so an existing install keeps both. Old image
# tars are removed first so deploy.sh loads only this version's images.
mkdir -p "$DIR"
rm -f "$DIR"/"$STEM"-images-*.tar "$DIR"/RST-Zabbix-AI-Copilot-images-*.tar   # + pre-2.0.2 leftovers
if ! tar xzf "$ARCHIVE" -C "$DIR" --strip-components=1; then
  if [ -n "${RST_FROM_VERSION:-}" ] && mkdir -p "$DIR/.rst-update/public" 2>/dev/null; then  # same line as deploy.sh writes
    now="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    printf '{"id":"installer-%s-%s","source":"installer","from":"%s","to":"%s","state":"failed","by":"root","started_at":"%s","finished_at":"%s","error":"解压安装包失败","running":"%s"}\n' \
      "$(date +%s)" "$$" "$RST_FROM_VERSION" "$VERSION" "$now" "$now" "$RST_FROM_VERSION" >> "$DIR/.rst-update/public/history.jsonl" || true
  fi
  fail "could not unpack $ARCHIVE into $DIR (disk full?). The running version was not touched; run this again."
fi
say "== unpacked; starting deploy.sh"
cd "$DIR"
rm -rf "$WORK"   # exec skips the EXIT trap
# curl | bash: stdin is this script itself; deploy.sh reads nothing, keep it that way.
exec ./deploy.sh ${SITE:+--site "$SITE"} </dev/null
