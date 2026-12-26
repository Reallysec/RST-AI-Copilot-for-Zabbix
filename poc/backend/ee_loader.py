# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""The core's only way into the Enterprise modules in ``ee/``."""

from __future__ import annotations

import importlib
import importlib.util
from types import ModuleType


def _find_ee() -> bool:
    # origin is None for a namespace package, i.e. a leftover directory with no
    # __init__ (an ``ee/__pycache__`` after the sources were removed).
    spec = importlib.util.find_spec(f"{__package__}.ee")
    return spec is not None and spec.origin is not None


# The open source build ships without ``ee/``. Settled once per process: the
# entitlement check reads it on every request.
EE_INSTALLED = _find_ee()


def load_ee(module: str) -> ModuleType | None:
    """``backend.ee.<module>``, or None in the open source build.

    Only the whole package may be missing. A module missing or failing to import
    inside an installed ``ee/`` is a broken build and raises."""
    if not EE_INSTALLED:
        return None
    return importlib.import_module(f"{__package__}.ee.{module}")
