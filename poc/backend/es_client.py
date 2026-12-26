# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Back-compat shim.

The Copilot's data backend is now Zabbix (see zabbix_client.py). This module
preserves the old `es_client` import surface so the rest of the gateway keeps
working unchanged:

    from .es_client import _get_es, ping, close_es, get_mapping, execute_search

All names below are re-exported from zabbix_client. Modules that still call
ES-specific methods on the object returned by `_get_es()` are being migrated
to the JSON-RPC client method-by-method.
"""

from .zabbix_client import (  # noqa: F401
    _get_es,
    close_es,
    execute_search,
    get_mapping,
    ping,
)
