<p align="center">
  <img src="poc/frontend/public/product-mark.svg" width="96" height="96" alt="RST AI Copilot for Zabbix">
</p>

<h1 align="center">RST AI Copilot for Zabbix</h1>

<p align="center">
  <b>Ask your network. Find the root cause.</b><br>
  Open source, self-hosted AI copilot for Zabbix that collapses alert storms into a single root cause, answers network questions in plain language, and proposes the fix —<br>
  read-only by default, every change confirmed, air-gap ready.
</p>

<p align="center">
  <a href="https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/releases"><img src="https://img.shields.io/github/v/release/reallysec/RST-AI-Copilot-for-Zabbix?label=release&color=D40000" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0-1BA9F5" alt="License: AGPL-3.0"></a>
  <img src="https://img.shields.io/badge/Zabbix-6.0%E2%80%937.4-D40000" alt="Zabbix 6.0 to 7.4">
  <img src="https://img.shields.io/badge/deploy-Docker-2496ED?logo=docker&logoColor=white" alt="Deploy with Docker">
  <a href="https://reallysec.com/en/docs/zabbix-ai-copilot"><img src="https://img.shields.io/badge/docs-reallysec.com-343741" alt="Documentation"></a>
</p>

<p align="center">
  <b>English</b> · <a href="README.zh-CN.md">简体中文</a> · <a href="https://reallysec.com/en/docs/zabbix-ai-copilot">Docs</a> · <a href="https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/releases">Download</a> · <a href="https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/issues">Report an issue</a>
</p>

<p align="center">
  <img src=".github/assets/chat-result.en.png" alt="Smart query: question, Zabbix API call and result table" width="92%">
</p>

## Why RST AI Copilot for Zabbix

- **Works with the Zabbix you have.** One Docker gateway next to your existing Zabbix server (6.0 to 7.4). No new data store, no agents; it talks to the Zabbix JSON-RPC API with a token you control.
- **Read-only first.** Queries go through a read-only API whitelist. Anything that changes Zabbix (acknowledging a problem, creating a trigger or a maintenance, running ping / traceroute) is an explicit operator action confirmed in a dialog, and generated triggers are created disabled. A host-group whitelist bounds what the model may see.
- **Your data stays in your network.** Field masking runs before anything reaches the model. Point it at Volcengine Ark, any OpenAI-compatible endpoint, or a local vLLM / Ollama for fully offline operation.
- **Every step is accountable.** Each login, query, model call and settings change is an audit event you can search.

## Quick start

You need a Linux host with Docker Engine 24+ and Compose v2, network access to the Zabbix API (`…/api_jsonrpc.php`) with an API token, an OpenAI-compatible LLM endpoint, and a hostname or IP address for the operators.

Install with one command:

```bash
curl -fsSL https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/releases/latest/download/install.sh | sudo bash
```

The script downloads the latest bundle, checks it against the signed release manifest, unpacks it into `/opt/rst-ai-copilot-for-zabbix` and runs `deploy.sh`. No account, registration or activation is needed. On an offline host, run it elsewhere with `--download-only` and carry the bundle over.

Or download the bundle from [Releases](https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/releases) yourself:

```bash
sha256sum -c RST-AI-Copilot-for-Zabbix-<version>.tar.gz.sha256
tar xzf RST-AI-Copilot-for-Zabbix-<version>.tar.gz
cd RST-AI-Copilot-for-Zabbix-<version> && ./deploy.sh
```

`deploy.sh` asks nothing: it loads the images, generates secrets and the `admin` password, starts the stack behind Caddy TLS and prints the address and password. The gateway is never exposed directly: Caddy is the only service that listens on the host. Open `https://<hostname-or-IP>/v2/`, sign in, and set the Zabbix connection and the model in the web UI.

By default the certificate comes from Caddy's internal CA, so the browser warns until you trust its root certificate. To use your own certificate, edit the `tls` line in `Caddyfile` (see the installation guide in the bundle, `docs/INSTALL.md`).

To build the image from source instead of using the official bundle:

```bash
docker build --build-arg BACKEND_STAGE=backend-plain -t rst-copilot .
```

**Updates**: once a day the gateway looks for a newer signed version on this repository's Releases. Nothing is installed until an administrator starts it: one click in Settings, or `sudo ./deploy/rst-update.sh` on the host, with a health check and automatic rollback. Before it installs, you see the release notes of every version you skip, and Settings keeps a history of the last three updates. `RST_UPDATE_CHECK=0` turns the check off.

**Upgrading from 2.0.1 or earlier**: 2.0.2 renamed the bundle, image and containers, so older gateways cannot update online to it. Upgrade once by hand: run the install command above (an existing `/opt/rst-zabbix-ai-copilot` install is upgraded in place), or unpack the bundle into the existing directory and run `./deploy.sh`, keeping `.env`. Stay in the existing directory: it names the data volumes and holds the license's host fingerprint. Online updates work again afterwards.

## Features

Everything below is open source, with no limit on users, queries, problems or model calls. You bring your own model.

- **Smart query**: natural language to Zabbix API calls (problems, events, items, history, triggers), result tables and trend charts, multi-turn follow-ups.
- **Live problems**: Zabbix problem polling or a Zabbix webhook media type, a summary per problem, change signals, acknowledge from the copilot.
- **Network posture and topology**: on-call overview of problems by severity and noisiest triggers; topology view with the fault's impact on downstream devices.
- **Context for the model**: item-key dictionary, runbook knowledge base (RAG), monitoring-health baseline with device end-of-life, device inventory.
- **Privacy controls**: field masking (cloud / private / offline), a host-group allowlist and per-task reasoning levels.
- **Notifications**: Feishu, DingTalk, WeCom, Teams, Slack and email.
- **Alert correlation**: an alert storm collapsed to its root cause, with AI scoring.
- **Problem investigation**: evidence, impact chain, next steps, remote ping / traceroute run by hand.
- **Triggers and monitoring config**: trigger expressions created disabled for review, item keys, OIDs, templates, LLD, unsupported-item diagnosis.
- **Maintenance windows**: one sentence to a maintenance draft, written to Zabbix only after you confirm.
- **Platform checkup**: the Zabbix server itself (queues, pollers, caches, HA nodes, proxies) with an AI reading.
- **Reports and inspections**: operations, capacity and SLA reports, run by hand and archived.

<table>
  <tr>
    <td width="50%"><img src=".github/assets/alerts.en.png" alt="Live problems"></td>
    <td width="50%"><img src=".github/assets/topology.en.png" alt="Topology with remote diagnostics"></td>
  </tr>
</table>

<table>
  <tr>
    <td width="50%"><img src=".github/assets/triage.en.png" alt="Alert storm collapsed to its root cause"></td>
    <td width="50%"><img src=".github/assets/maintenance.en.png" alt="Maintenance draft awaiting confirmation"></td>
  </tr>
</table>

## Enterprise

For teams that want the AI to do more of the work, or need it to fit the company's systems:

| | Community (open source) | Enterprise |
|---|:---:|:---:|
| Everything under [Features](#features) | ✅ | ✅ |
| **Autonomous investigation**: the AI gathers evidence over several rounds | — | ✅ |
| **Investigation reports**, **scheduled reports and inspections** | — | ✅ |
| **Single sign-on** (OIDC), Feishu QR sign-in, **separation of duties** | — | ✅ |
| **Audit forwarding** to a SIEM, **automatic model failover** | — | ✅ |
| **Offline license activation** | — | ✅ |
| Price | Free | US$4,800 per year for each installation |
| License | AGPL-3.0 | Commercial, no AGPL obligations |

The official bundle already contains the compiled Enterprise modules, locked. An administrator activates a license on the **Settings → License** page and they unlock in place, with no reinstall or data migration. [Start a 14-day trial](https://console.reallysec.com) · [Compare editions](EDITIONS.md)

<p align="center">
  <img src=".github/assets/investigation-report.en.png" alt="Problem investigation report" width="92%">
</p>

**Our commitment:** a feature that is open source will not move to Enterprise, and the Community Edition will not get limits on users, queries, problems or model calls. [Full text](EDITIONS.md#open-source-commitment)

## Architecture and data boundary

- Ingress: the operator browser on 443 only, through Caddy. Egress: the LLM endpoint, your Zabbix API, and a daily check for new releases on GitHub (`RST_UPDATE_CHECK=0` turns it off). Only an online-activated Enterprise license contacts `license.reallysec.com`.
- Read-only API whitelist on Zabbix; the host-group whitelist bounds what the model may query.
- Field masking runs before anything reaches the model; with a local model and update checks off, nothing leaves the network.
- Every login, query, model call and settings change is an audit event, forwardable to an external SIEM in the Enterprise edition.

## Supported versions

| Component | Supported |
|---|---|
| Zabbix | 6.0 LTS, 6.4, 7.0 LTS, 7.2 and 7.4 (JSON-RPC API with an API token) |
| LLM endpoint | Volcengine Ark, any OpenAI-compatible API, self-hosted vLLM / Ollama |
| Host | Linux with Docker Engine 24+ and Docker Compose v2 |

## Support

- **New versions and security fixes**: choose Watch › Custom on this repository and tick Releases and Security alerts.
- **Questions and bugs**: open an [issue](https://github.com/reallysec/RST-AI-Copilot-for-Zabbix/issues).
- **Security vulnerabilities**: do not open a public issue; follow the [security policy](SECURITY.md).
- **Contributing**: see the [contributing guide](CONTRIBUTING.md).

## License

The code in this repository is licensed under the [GNU AGPL-3.0](LICENSE) (AGPL-3.0-only). The Enterprise modules in the official bundle are not open source; they are covered by the [commercial license](LICENSE-COMMERCIAL.md), which also lets paying customers use the core without the AGPL's obligations. Third-party components: [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md). "RST", "Reallysec", "斯普朗克" and the product logos are [trademarks](TRADEMARKS.md).

Zabbix is a registered trademark of Zabbix LLC. RST AI Copilot for Zabbix is an independent product and is not affiliated with, endorsed by, or sponsored by Zabbix LLC; the name identifies the platform it works with.

© Anhui Reallysec Information Technology Ltd.
