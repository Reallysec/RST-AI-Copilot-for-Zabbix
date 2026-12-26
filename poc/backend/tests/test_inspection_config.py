# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import pytest
from backend.inspection import config as cfg


def test_load_missing_returns_defaults(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_INSPECTION_FILE", str(tmp_path / "none.yml"))
    c = cfg.load()
    ids = {ch["id"] for ch in c["checks"]}
    assert {"cpu_high", "mem_high", "disk_high", "host_down", "net_unreachable"} <= ids
    assert c["templates"][0]["id"] == "default"


def test_save_roundtrip_and_validate(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_INSPECTION_FILE", str(tmp_path / "insp.yml"))
    c = cfg.load()
    saved = cfg.save(c)
    assert cfg.load()["checks"][0]["id"] == saved["checks"][0]["id"]


def test_reject_bad_comparator(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_INSPECTION_FILE", str(tmp_path / "insp.yml"))
    c = cfg.load()
    c["checks"][0]["comparator"] = "bogus"
    with pytest.raises(ValueError):
        cfg.save(c)


def test_reject_duplicate_task_id(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_INSPECTION_FILE", str(tmp_path / "insp.yml"))
    c = cfg.load()
    c["tasks"] = [{"id": "d", "name": "a", "cron": "0 8 * * *", "checks": []},
                  {"id": "d", "name": "b", "cron": "0 9 * * *", "checks": []}]
    with pytest.raises(ValueError):
        cfg.save(c)


def test_load_missing_defaults_timezone_to_utc(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_INSPECTION_FILE", str(tmp_path / "none.yml"))
    c = cfg.load()
    assert c["timezone"] == "UTC"


def test_save_roundtrip_preserves_timezone(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_INSPECTION_FILE", str(tmp_path / "insp.yml"))
    c = cfg.load()
    c["timezone"] = "Asia/Shanghai"
    saved = cfg.save(c)
    assert saved["timezone"] == "Asia/Shanghai"
    assert cfg.load()["timezone"] == "Asia/Shanghai"


def test_reject_bad_timezone(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_INSPECTION_FILE", str(tmp_path / "insp.yml"))
    c = cfg.load()
    c["timezone"] = "Not/AZone"
    with pytest.raises(ValueError):
        cfg.save(c)


def test_save_blank_timezone_falls_back_to_utc(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_INSPECTION_FILE", str(tmp_path / "insp.yml"))
    c = cfg.load()
    c["timezone"] = ""
    saved = cfg.save(c)
    assert saved["timezone"] == "UTC"


# --- M1: 显式空 checks 列表应被尊重，而非回退默认 ---

def test_empty_checks_list_is_preserved(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_INSPECTION_FILE", str(tmp_path / "insp.yml"))
    c = cfg.load()
    c["checks"] = []
    cfg.save(c)
    assert cfg.load()["checks"] == []  # 禁用全部检查项应持久生效，不被 DEFAULT_CHECKS 覆盖


def test_missing_checks_key_falls_back_to_defaults(tmp_path, monkeypatch):
    p = tmp_path / "insp.yml"
    p.write_text("tasks: []\n", encoding="utf-8")  # 无 checks 键
    monkeypatch.setenv("RST_INSPECTION_FILE", str(p))
    ids = {ch["id"] for ch in cfg.load()["checks"]}
    assert "cpu_high" in ids  # 键缺失时仍回退默认


# --- M3: channels 校验 ---

def _feishu_ch(**over):
    base = {"id": "f1", "type": "feishu", "webhook_url": "https://open.feishu.cn/x", "secret": ""}
    base.update(over)
    return base


def test_save_accepts_valid_feishu_channel(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_INSPECTION_FILE", str(tmp_path / "insp.yml"))
    c = cfg.load()
    c["channels"] = [_feishu_ch()]
    assert cfg.save(c)["channels"][0]["id"] == "f1"


def test_reject_channel_missing_id(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_INSPECTION_FILE", str(tmp_path / "insp.yml"))
    c = cfg.load()
    c["channels"] = [_feishu_ch(id="")]
    with pytest.raises(ValueError):
        cfg.save(c)


def test_reject_channel_bad_type(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_INSPECTION_FILE", str(tmp_path / "insp.yml"))
    c = cfg.load()
    c["channels"] = [_feishu_ch(type="dingtalk")]
    with pytest.raises(ValueError):
        cfg.save(c)


def test_reject_channel_non_https_webhook(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_INSPECTION_FILE", str(tmp_path / "insp.yml"))
    c = cfg.load()
    c["channels"] = [_feishu_ch(webhook_url="http://insecure/x")]
    with pytest.raises(ValueError):
        cfg.save(c)


def test_reject_duplicate_channel_id(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_INSPECTION_FILE", str(tmp_path / "insp.yml"))
    c = cfg.load()
    c["channels"] = [_feishu_ch(), _feishu_ch()]
    with pytest.raises(ValueError):
        cfg.save(c)
