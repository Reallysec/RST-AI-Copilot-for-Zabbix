# Contributing

Bug reports, feature requests and pull requests are welcome, in English or Chinese.

- **Security issues** go to the private channel in [SECURITY.md](SECURITY.md), never to a
  public issue.
- For anything bigger than a small fix, open an issue first so that we can agree on the
  approach before you spend time on it.
- Enterprise features are developed outside this repository. Pull requests here change the
  open source core only. See [EDITIONS.md](EDITIONS.md) for what belongs where.

## Development

You need Docker, Python 3.13 and Node 22, and Go 1.26 for the host updater.

```bash
# The whole stack with a demo Zabbix, on http://localhost:18765/v2/
cp .env.example .env
mkdir -p state && openssl rand -hex 16 > state/machine-id
docker compose up -d --build
```

To work on the code:

```bash
# A demo Zabbix on http://localhost:8080 (Admin / zabbix), which the backend uses by default
docker compose -f poc/zabbix-docker/docker-compose.yml up -d

# Backend on :8000
cd poc
pip install -r requirements.txt -r requirements-dev.txt
python -m uvicorn backend.main:app --port 8000 --reload

# Frontend on http://localhost:5173/v2/, forwarding /api to :8000
cd poc/frontend
npm ci && npm run dev
```

Before opening a pull request, run what your change touches:

```bash
cd poc && python -m pytest -q
cd poc/frontend && npx eslint . && npx vitest run && npm run build
cd updater && go vet ./... && go test ./...
python3 scripts/spdx.py      # adds the license header to new source files
```

CI runs everything.

## Pull requests

- One change per pull request. Say what changed, why, and how you tested it.
- Commit messages follow `<type>: <description>`, where type is one of `feat`, `fix`,
  `refactor`, `docs`, `test`, `chore`, `perf`, `ci`.
- If an AI tool wrote part of the change, review it as your own work and mention it.
- This repository is published from our development tree, one commit per release. We apply an
  accepted pull request there and credit you in the commit and the release notes; the pull
  request is then closed and the change appears here with the next release.

## Contributor License Agreement

Before we can accept your first pull request, read the [Contributor License Agreement](CLA.md)
and post the comment it gives you. Once is enough for all later contributions. If you
contribute for your employer, see Section 8 of the CLA.

Why: the core is licensed under the AGPL-3.0, and we also offer it under a commercial license.
The CLA lets us include your contribution in both. You keep the copyright in your work.
