# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Monitored-item dictionary / host-group browser.

Given a host group, return:
  - number of hosts in the group (doc_count)
  - a flat list of item keys with their value type
  - the latest value(s) seen for each key across hosts (samples)
  - how many distinct values a key currently has (cardinality_approx)

Used by the frontend to help users discover item keys before forming a
question. Read-only — only Zabbix item.get, no LLM call.
"""

import logging
import os
from collections import Counter
from typing import Any

from .zabbix_client import VALUE_TYPE_LABELS, get_client, resolve_group_ids

logger = logging.getLogger("rst.field_dict")


def _max_fields() -> int:
    raw = os.environ.get("RST_FIELD_DICT_MAX", "").strip()
    try:
        return max(50, int(raw)) if raw else 500
    except ValueError:
        return 500


async def get_field_dictionary(
    index: str, sample_size: int = 5, max_fields: int | None = None, q: str | None = None
) -> dict[str, Any]:
    cli = get_client()
    cap = max_fields if max_fields is not None else _max_fields()
    group_ids = await resolve_group_ids(index)
    if not group_ids:
        raise ValueError(f"主机组 '{index}' 不存在")

    item_params: dict[str, Any] = {
        "output": ["itemid", "key_", "name", "value_type", "units", "lastvalue"],
        "groupids": group_ids,
        "selectHosts": ["name"],
        "monitored": True,
        "sortfield": "key_",
    }
    # Push the search down to Zabbix so it matches across the WHOLE group's
    # items (by key_ OR name), not just the first `cap` alphabetical keys we
    # would otherwise truncate to. This is what makes large templates findable.
    if q and q.strip():
        term = q.strip()
        item_params["search"] = {"key_": term, "name": term}
        item_params["searchByAny"] = True
        # Default Zabbix `search` is substring (LIKE %term%) — exactly what we
        # want. Only switch to wildcard semantics if the user typed a '*';
        # enabling wildcards unconditionally turns a plain term into a near-
        # exact match and silently returns nothing.
        if "*" in term:
            item_params["searchWildcardsEnabled"] = True

    items = await cli.call("item.get", item_params) or []

    # Group items by key across hosts.
    by_key: dict[str, dict[str, Any]] = {}
    hosts_seen: set[str] = set()
    for it in items:
        key = it.get("key_", "")
        if not key:
            continue
        for h in it.get("hosts", []) or []:
            if h.get("name"):
                hosts_seen.add(h["name"])
        slot = by_key.setdefault(key, {
            "type": VALUE_TYPE_LABELS.get(int(it.get("value_type", 4)), "text"),
            "name": it.get("name", ""),
            "units": it.get("units", ""),
            "values": [],
        })
        lv = it.get("lastvalue")
        if lv is not None and lv != "":
            slot["values"].append(str(lv))

    total_keys = len(by_key)
    truncated = total_keys > cap

    fields: list[dict[str, Any]] = []
    for key in sorted(by_key.keys())[:cap]:
        slot = by_key[key]
        counts = Counter(slot["values"])
        samples = [
            {"value": v, "count": c}
            for v, c in counts.most_common(sample_size)
        ]
        fields.append({
            "name": key,
            "type": slot["type"],
            # Human label + unit of the item (first host's), so the dictionary
            # reads "CPU utilization (%)" next to `system.cpu.util`.
            "item_name": slot["name"],
            "units": slot["units"],
            "cardinality_approx": len(counts) if counts else None,
            "samples": samples,
        })

    return {
        "index": index,
        "doc_count": len(hosts_seen),
        "fields": fields,
        "truncated": truncated,
        "total_fields_in_mapping": total_keys,
    }
