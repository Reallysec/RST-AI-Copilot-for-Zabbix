# Editions

[中文](EDITIONS.zh-CN.md)

RST AI Copilot for Zabbix is open core. The **Community Edition** is the open source
edition: free, licensed under the [AGPL-3.0](LICENSE), with no limit on users, queries,
problems or model calls. The **Enterprise Edition** adds the features below under a
[commercial license](LICENSE-COMMERCIAL.md).

There is one official bundle. It contains the open source core and the compiled
Enterprise modules, which stay locked without a license. Activating a license unlocks
them in place: no reinstall, no data migration. A build from this repository contains
the open source core only.

| | Community | Enterprise |
|---|:---:|:---:|
| **Smart query**: natural language to Zabbix API calls, multi-turn, explanations, Zabbix links, learned solutions | ✅ | ✅ |
| **Live problems**: Zabbix polling and webhook, summaries, change signals, acknowledge | ✅ | ✅ |
| **Alert correlation**: an alert storm collapsed to its root cause, AI scoring | ✅ | ✅ |
| **Problem investigation**: one round of context, impact chain, remote ping / traceroute run by hand | ✅ | ✅ |
| **Triggers and monitoring config**: trigger expressions, item keys, OIDs, templates, LLD, unsupported items | ✅ | ✅ |
| **Maintenance windows**: draft from one sentence, create, cancel | ✅ | ✅ |
| **Platform checkup**: AI reading of the Zabbix server's own health | ✅ | ✅ |
| **Reports and inspections** run by hand, report archive | ✅ | ✅ |
| **Network posture and topology**, impact on downstream devices | ✅ | ✅ |
| **Knowledge**: item dictionary, knowledge base, health baseline with device end-of-life, inventory | ✅ | ✅ |
| **Field masking**: cloud, private and offline modes | ✅ | ✅ |
| **Accounts**: local users, roles, local audit log | ✅ | ✅ |
| **Notifications**: Slack, Microsoft Teams, email, Feishu, DingTalk, WeCom | ✅ | ✅ |
| **Autonomous investigation**: the AI gathers evidence over several rounds | — | ✅ |
| **Investigation report**: conclusion and evidence, ready to hand over | — | ✅ |
| **Scheduled reports and inspections** with automatic delivery | — | ✅ |
| **Single sign-on** (OIDC) with group-to-role mapping, and Feishu QR sign-in | — | ✅ |
| **Separation of duties**: auditor role | — | ✅ |
| **Audit forwarding** to an external SIEM (syslog, webhook) | — | ✅ |
| **Automatic failover** between model providers | — | ✅ |
| **Offline license activation** for networks without internet access | — | ✅ |
| Users, queries, problems, model calls | unlimited | unlimited |
| Price | Free | US$4,800 per year for each installation |
| License | [AGPL-3.0](LICENSE) | [Commercial](LICENSE-COMMERCIAL.md), no AGPL obligations |
| Support | Community, best effort | As agreed in your order |

A 14-day trial unlocks every Enterprise feature on one host:
[console.reallysec.com](https://console.reallysec.com).

## Open source commitment

1. **We will not move a feature that is open source into Enterprise.**
2. **We will not cap users, queries, problems or model calls in the Community
   Edition**, or require registration or activation to run it.
3. **Your data stays yours.** When an Enterprise license ends you are back on the
   Community Edition, and nothing is deleted.

Every row marked ✅ under "Community" above is covered. New features may ship in
Enterprise only. If something has to be removed for security reasons, or because a
service it depends on shuts down, we remove it from both editions and say so in the
release notes. This is a statement of product policy; it does not amend either license.

## Questions

**Is everything in the official image open source?** No. It also contains the compiled
Enterprise modules, which are covered by the commercial license. To run open source code
only, build the image from this repository
(`docker build --build-arg BACKEND_STAGE=backend-plain -t rst-copilot .`); you get the
same features as the official image without a license.

**What happens when an Enterprise license expires?** For seven days nothing changes, so
that you can renew. After that the Enterprise features stop and everything else keeps
running: investigations use a single round, scheduled reports and inspections are
skipped, archived reports stay readable. Single sign-on stops too, so keep the local
administrator password: it is how you sign in to activate the renewed license.

**Our company does not allow AGPL software.** A paid Enterprise license covers the core
as well, without the AGPL's obligations. See Section 2.3 of the
[commercial license](LICENSE-COMMERCIAL.md).

**Does the Community Edition contact you?** It never contacts a license server. Once a
day it looks for a newer signed release on GitHub. The request names the product and the
running version; like any web request it also shows your IP address. Nothing else is sent,
and nothing goes to our own servers unless you point updates at our update site.
`RST_UPDATE_CHECK=0` turns the check off.

**How do I hear about new versions?** On GitHub choose Watch › Custom, then Releases and
Security alerts.
