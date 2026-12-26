# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Real-time Zabbix problem/alert ingest.

Two sources land alerts in one SQLite store (``state/alerts.db``):
  - source A: incremental poll of Zabbix ``event.get`` (eventid cursor)
  - source B: Zabbix Webhook media type → POST /api/alerts/ingest (token verified)

Ingested alerts are deduped by Zabbix eventid, optionally summarized, streamed
to the UI over SSE and handed to the notify outbox when that module exists.
"""
