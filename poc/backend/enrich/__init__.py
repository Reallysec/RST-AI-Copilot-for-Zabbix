# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Asset ledger (设备台账): Zabbix hosts + inventory merged with an imported CSV.

The Elastic version also kept an identity table; the Zabbix product is for
network operations, so only assets remain. Routes stay at
/api/admin/enrichment/* to keep the frontend contract shared with Elastic.
"""
