# Production image for the RST AI Copilot for Zabbix Gateway.
#
# Stages:
#   1. frontend         — build the React (v2) UI with Node, output /build/dist
#   2. compiler         — Cython-compile ee/ and the core modules around it
#                         into native .so extensions (obfuscation)
#   3. backend-plain    — plaintext backend passthrough (debug builds only)
#   4. backend-selected — alias that resolves to (2) or (3) via BACKEND_STAGE
#   5. base             — assemble the FastAPI gateway, bundle the built UI
#
# By default the Enterprise modules (poc/backend/ee/, licensing included) and the
# core modules around them ship as compiled .so binaries. See
# poc/backend/_cython_build.py.
#
# Used by the root-level docker-compose.yml (bundled Zabbix, PoC) and
# docker-compose.prod.yml (customer's existing Zabbix + Caddy TLS).
# Build from the project root:  docker build -t rst-ai-copilot-for-zabbix-gateway .
#
# Debug (un-obfuscated) build:
#   docker build --build-arg BACKEND_STAGE=backend-plain -t rst-ai-copilot-for-zabbix-gateway:debug .

# Global ARG — selects which backend the final image bundles. Declared in the
# global scope so it can be expanded by a `FROM` line (the documented
# workaround for `--from` not supporting variable expansion).
ARG BACKEND_STAGE=compiler

# ─── Stage 1: build the React (v2) frontend → /build/dist ───────────────────
FROM node:22-slim AS frontend

WORKDIR /build

# Install deps first (cached unless package.json / lockfile change).
# `npm install` (not `npm ci`) — the lockfile is generated on Windows and omits
# Linux-only optional deps (@emnapi/runtime etc.); npm install resolves them.
COPY poc/frontend/package.json poc/frontend/package-lock.json ./
RUN npm install --no-audit --no-fund

# Build the SPA. `npm run build` = tsc -b && vite build.
COPY poc/frontend/ ./
# src/lib/licenseTerms.ts imports ../../../../LICENSE-COMMERCIAL.md; from /build/src/lib that is /.
COPY LICENSE-COMMERCIAL.md /LICENSE-COMMERCIAL.md
RUN npm run build

# ─── Stage 2: Cython-compile ee/ and the modules around it → native .so ─────
# The module list is in poc/backend/_cython_build.py. The poc/ source tree itself
# stays plaintext for dev / eval.
#
# IMPORTANT: this stage MUST use the same Python minor version as the `base`
# stage below (3.13) — a Cython .so is ABI-bound to one (platform, python)
# pair. python:3.13-slim already ships the CPython development headers.
FROM python:3.13-slim AS compiler

ENV PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY poc/requirements-build.txt ./
RUN pip install -r requirements-build.txt

COPY poc/backend ./backend
# Compiles the target modules to <module>.cpython-313-*.so and deletes the
# corresponding .py source + Cython .c intermediates. Fails the build loudly
# if any target does not produce a .so.
RUN python backend/_cython_build.py

# ─── Stage 3: plaintext backend passthrough ──────────────────────────────────
# Selected with  --build-arg BACKEND_STAGE=backend-plain  to ship plain Python:
# the open source build, or troubleshooting.
FROM scratch AS backend-plain
COPY poc/backend /build/backend

# ─── Stage 4: resolve which backend the final image bundles ─────────────────
# `FROM` supports ARG expansion; `COPY --from` does not — so this alias stage
# lets the `base` stage COPY from a fixed name regardless of BACKEND_STAGE.
FROM ${BACKEND_STAGE} AS backend-selected

# ─── Stage 4b: host updater (Go, static) ────────────────────────────────────
# The one-click upgrade's root systemd service on the HOST (updater/).
# It ships inside the gateway image so a verified image is the single
# source of the next updater + vendor compose files: the running updater copies
# them out of /usr/local/share/rst-zabbix/deploy after loading a new release.
FROM --platform=$BUILDPLATFORM golang:1.26 AS updater
ARG TARGETARCH
WORKDIR /src
COPY updater/go.mod updater/go.sum* ./
RUN go mod download
COPY updater/ ./
ARG VERSION=0.0.0
RUN CGO_ENABLED=0 GOOS=linux GOARCH=${TARGETARCH:-amd64} go build -trimpath -ldflags "-s -w -X main.Version=${VERSION}"       -o /out/rst-zabbix-updater ./cmd/rst-zabbix-updater

# ─── Stage 5: Python FastAPI gateway ────────────────────────────────────────
FROM python:3.13-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Build deps for cryptography (RSA-PSS verifier needs cffi / openssl).
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
        build-essential libffi-dev libssl-dev curl \
 && rm -rf /var/lib/apt/lists/*

COPY poc/requirements.txt /app/requirements.txt
RUN pip install -r /app/requirements.txt

# Backend — compiled by default, or plaintext (backend-plain)
# when built with --build-arg BACKEND_STAGE=backend-plain.
COPY --from=backend-selected /build/backend /app/backend
# main.py writes eval/failed_cases.yaml here.
RUN mkdir -p /app/eval
COPY poc/keys    /app/keys

# v2 frontend — built in stage 1. main.py serves it from /app/frontend/dist.
COPY --from=frontend /build/dist /app/frontend/dist

# The license texts travel with the image.
COPY LICENSE NOTICE LICENSE-COMMERCIAL.md THIRD-PARTY-NOTICES.md /app/licenses/
# Release notes for the update page (backend/update_notes.py), readable offline.
COPY CHANGELOG.md /app/CHANGELOG.md

# Vendor deploy files + the host updater, for the updater to take from a verified
# image (see stage 4b). Never read by the gateway itself.
COPY docker-compose.prod.yml docker-compose.sso.yml Caddyfile Caddyfile.sso /usr/local/share/rst-zabbix/deploy/
COPY updater/deploy/install-updater.sh updater/deploy/rst-zabbix-updater.service /usr/local/share/rst-zabbix/deploy/
COPY --from=updater /out/rst-zabbix-updater /usr/local/share/rst-zabbix/deploy/rst-zabbix-updater

# All writable runtime state lands in /app/state so a single mounted volume
# persists it across container restarts (see docker-compose.yml).
RUN mkdir -p /app/state

# Image defaults. ZABBIX_URL points at the bundled zabbix-web service (base
# compose); the prod stack overrides it to the customer's Zabbix in .env.
ENV ZABBIX_URL=http://zabbix-web:8080/api_jsonrpc.php \
    PYTHONPATH=/app \
    RST_SETTINGS_FILE=/app/state/settings.yml \
    RST_LLM_CONFIG=/app/state/llm_providers.yml \
    RST_DASHBOARDS_FILE=/app/state/dashboards.yml \
    RST_INSPECTION_FILE=/app/state/inspection.yml \
    RST_AUDIT_DB=/app/state/audit.db \
    RST_LICENSE_FILE=/app/state/license.key \
    RST_SERVER_GUID_FILE=/app/state/server_guid

EXPOSE 8000

# Liveness probe — /healthz is always 200 while the process is up.
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD curl -fs --noproxy '*' http://localhost:8000/healthz || exit 1

CMD ["python", "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
