# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Empty user/email fields (Zabbix system actions, blank owners) must mask, not crash."""
from backend.field_masking import MODE_CLOUD, mask_doc


def test_empty_user_and_email_fields_survive_masking():
    for mode in (MODE_CLOUD, "private"):
        out = mask_doc({"username": "", "owner": "", "acknowledges": [{"username": "", "email": "@corp.local"}]}, mode)
        assert out["username"] == "" and out["owner"] == ""
        assert out["acknowledges"][0]["username"] == ""
