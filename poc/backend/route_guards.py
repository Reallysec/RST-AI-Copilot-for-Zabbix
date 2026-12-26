# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Small request guards shared by the APIRouter modules.

main.py has its own _check_index; routers can't import main (circular), so the
few lines live here.
"""

from __future__ import annotations

from fastapi import HTTPException

from . import index_whitelist
from . import license_state as ls


def check_index(index: str) -> None:
    if not index_whitelist.get().is_allowed(index):
        raise HTTPException(status_code=403, detail=f"主机组 '{index}' 不在白名单内（RST_INDEX_WHITELIST）")


def require_feature(feature: str) -> None:
    """Enterprise feature (license_state.ENTERPRISE_FEATURES): entitled license only."""
    if ls.premium_entitled(feature):
        return
    from .api_errors import ApiError
    raise ApiError("feature_needs_enterprise", 403, feature=feature)
