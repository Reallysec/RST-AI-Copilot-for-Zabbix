# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Read-only guard for the LLM-generated Zabbix JSON-RPC call.

The model emits a `{"method": "...", "params": {...}}` object. We only ever
execute the read methods listed here; anything else is rejected before it can
reach the Zabbix API. Being read-only is not enough: usermacro.get, mediatype.get,
user.get or script.get return credentials.
"""

from typing import Any

_ALLOWED_METHODS = {
    "apiinfo.version",
    "problem.get", "event.get", "trigger.get", "item.get", "history.get", "trend.get",
    "host.get", "hostgroup.get", "template.get", "templategroup.get", "discoveryrule.get",
    "service.get", "sla.get", "httptest.get", "maintenance.get", "graph.get", "map.get",
    "proxy.get", "proxygroup.get", "hanode.get",
}

# Object fields that hold credentials. Refused in a call's filters (a search on
# them answers yes/no about the value) and dropped from the rows that come back.
SECRET_FIELDS = {
    "password", "privatekey", "publickey", "passphrase", "community", "securityname",
    "authpassphrase", "privpassphrase", "snmp_community", "snmpv3_authpassphrase",
    "snmpv3_privpassphrase", "ipmi_password", "http_password", "ssl_key_password",
    "tls_psk", "tls_psk_identity", "macros", "inheritedmacros", "headers", "posts",
    "query_fields", "parameters", "variables",
    "url", "http_proxy", "jmx_endpoint",  # may carry user:password@ or an API key in the query
    "params",  # of an item or preprocessing step: SQL, SSH commands, scripts
}


def strip_secrets(obj: Any) -> Any:
    """Copy of a Zabbix result without SECRET_FIELDS, at any depth."""
    if isinstance(obj, dict):
        return {k: strip_secrets(v) for k, v in obj.items() if str(k).lower() not in SECRET_FIELDS}
    if isinstance(obj, list):
        return [strip_secrets(v) for v in obj]
    return obj


# Defensive: explicitly named mutating verbs, rejected even if some future
# method were to end in `.get` by coincidence.
_FORBIDDEN_SUFFIXES = (
    ".create", ".update", ".delete", ".massadd", ".massupdate",
    ".massremove", ".import", ".export", ".login", ".logout", ".replacehostinterfaces",
)


def validate_dsl(dsl: dict[str, Any]) -> None:
    """Validate the generated Zabbix JSON-RPC call object."""
    if not isinstance(dsl, dict):
        raise ValueError("API 调用必须是 JSON 对象。")
    method = dsl.get("method")
    if not isinstance(method, str) or not method:
        raise ValueError("缺少 method 字段。")
    method_l = method.strip().lower()
    if any(method_l.endswith(s) for s in _FORBIDDEN_SUFFIXES):
        raise ValueError(f"禁止的写操作方法：{method}")
    if method not in _ALLOWED_METHODS:
        raise ValueError(f"不在允许的只读方法列表内：{method}")
    params = dsl.get("params", {})
    if params is not None and not isinstance(params, (dict, list)):
        raise ValueError("params 必须是对象或数组。")
    _scan(params, depth=0)


def _scan(obj: Any, depth: int) -> None:
    if depth > 30:
        raise ValueError("API 调用嵌套过深。")
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() in SECRET_FIELDS:
                raise ValueError(f"不允许按敏感字段查询：{k}")
            _scan(v, depth + 1)
    elif isinstance(obj, list):
        for item in obj:
            _scan(item, depth + 1)
