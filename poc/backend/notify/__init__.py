# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Notification pipeline: config + outbox + channel providers.

Producers feed one outbox:
  - report_scheduler          → periodic 运维报告 delivery (targets bound to the period)
  - inspection.engine         → 巡检报告 to the task's chosen targets
  - /api/investigate-alert/notify, /api/triage/escalate → 故障 / on-call push

The outbox worker renders per channel (feishu, dingtalk, wecom, teams, slack,
email), signs where the channel supports it, and retries with backoff. Delivery
is decoupled from generation so a channel outage never loses a report or push.
State lives in SQLite (``state/notify.db``).
"""
