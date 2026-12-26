# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Tiny stand-in for ZabbixClient: answers JSON-RPC calls from per-method handlers."""


class FakeZabbix:
    def __init__(self, handlers):
        self.handlers = handlers  # method -> list | callable(params) -> result
        self.calls = []

    async def call(self, method, params=None):
        self.calls.append((method, params or {}))
        h = self.handlers.get(method)
        if h is None:
            return []
        if isinstance(h, Exception):
            raise h
        return h(params or {}) if callable(h) else h

    def params_of(self, method):
        return [p for m, p in self.calls if m == method]
