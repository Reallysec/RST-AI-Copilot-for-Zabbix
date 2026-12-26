# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Notify config: validation, redaction, severity ranking, secret box."""
import sys
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from backend.notify import config as cfg  # noqa: E402
from backend.notify import secret_box  # noqa: E402


# ---- secret_box ----------------------------------------------------------

@pytest.fixture
def fresh_key(monkeypatch):
    monkeypatch.setenv("RST_SECRET_KEY", Fernet.generate_key().decode())
    secret_box.reset_cache()
    yield
    secret_box.reset_cache()


def test_encrypt_decrypt_round_trip(fresh_key):
    token = secret_box.encrypt("hunter2")
    assert token and token != "hunter2"
    assert secret_box.decrypt(token) == "hunter2"


def test_encrypt_empty_is_empty(fresh_key):
    assert secret_box.encrypt("") == ""
    assert secret_box.decrypt("") == ""


def test_decrypt_garbage_returns_empty(fresh_key):
    assert secret_box.decrypt("not-a-valid-token") == ""


def test_decrypt_with_rotated_key_returns_empty(monkeypatch):
    monkeypatch.setenv("RST_SECRET_KEY", Fernet.generate_key().decode())
    secret_box.reset_cache()
    token = secret_box.encrypt("secret")
    # rotate the key → old ciphertext no longer decryptable, degrades to ""
    monkeypatch.setenv("RST_SECRET_KEY", Fernet.generate_key().decode())
    secret_box.reset_cache()
    assert secret_box.decrypt(token) == ""


# ---- severity ranking ----------------------------------------------------

def test_sev_rank_orders():
    assert cfg.sev_rank("info") < cfg.sev_rank("high") < cfg.sev_rank("critical")


def test_sev_rank_unknown_defaults_to_threshold():
    assert cfg.sev_rank("bogus") == cfg.sev_rank("high")
    assert cfg.sev_rank(None) == cfg.sev_rank("high")


# ---- validation ----------------------------------------------------------

def test_validate_periods_good():
    assert cfg._validate_periods(["daily", "weekly", "daily"]) == ["daily", "weekly"]


@pytest.mark.parametrize("bad", [["hourly"], "daily", [123]])
def test_validate_periods_bad(bad):
    with pytest.raises(ValueError):
        cfg._validate_periods(bad)


def _good_target(**over):
    t = {
        "name": "SOC 群",
        "webhook_url": "https://open.feishu.cn/open-apis/bot/v2/hook/abc",
        "periods": ["daily"],
        "alert_severity_threshold": "high",
    }
    t.update(over)
    return t


def test_validate_target_ok():
    cfg._validate_target_input(_good_target())


def test_validate_target_blank_name():
    with pytest.raises(ValueError, match="name"):
        cfg._validate_target_input(_good_target(name="  "))


def test_validate_target_bad_url():
    with pytest.raises(ValueError):
        cfg._validate_target_input(_good_target(webhook_url="https://evil.com/x"))


def test_validate_target_bad_threshold():
    with pytest.raises(ValueError, match="threshold"):
        cfg._validate_target_input(_good_target(alert_severity_threshold="doom"))


# ---- redaction -----------------------------------------------------------

def test_redact_strips_secret_and_flags_presence():
    r = cfg._redact_target({"id": "t1", "name": "x", "secret_enc": "cipher"})
    assert "secret_enc" not in r
    assert r["secret_set"] is True


def test_redact_no_secret():
    r = cfg._redact_target({"id": "t1", "name": "x", "secret_enc": ""})
    assert r["secret_set"] is False

