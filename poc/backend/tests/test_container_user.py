# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""网关进程不以 root 运行，老部署升级后仍读得到自己的数据和硬件标识。

这里只钉声明；老卷升级、回退、再升级要用真实镜像验证（见引入本文件的 PR）。
"""
from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent.parent.parent


def _read(name: str) -> str:
    return (_ROOT / name).read_text(encoding="utf-8")


def test_image_starts_through_the_entrypoint():
    df = _read("Dockerfile")
    assert "useradd -r -u 10001" in df
    assert 'ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]' in df
    assert not re.search(r"^USER ", df, re.M)  # 老部署的卷归 root，必须先以 root 启动


def test_entrypoint_drops_only_the_server():
    # 入口脚本靠命令里的 uvicorn 认出服务进程；CMD 改了写法就会一直以 root 跑。
    assert re.search(r'^CMD \[.*"uvicorn"', _read("Dockerfile"), re.M)
    assert '*" uvicorn "*' in _read("docker-entrypoint.sh")


def test_updater_gives_the_spool_to_the_gateway_user():
    uid = re.search(r"^RST_UID=(\d+)$", _read("docker-entrypoint.sh"), re.M).group(1)
    assert f'flag.Int("spool-uid", {uid},' in _read("updater/cmd/rst-zabbix-updater/main.go")


def test_entrypoint_reads_the_machine_id_like_the_sdk():
    sdk = _ROOT / "poc/backend/ee/rstlic_client.py"
    if not sdk.exists():  # 开源版没有 ee/
        return
    body = sdk.read_text(encoding="utf-8").split("def _linux_machine_id", 1)[1].split("def ", 1)[0]
    paths = re.findall(r"'(/[^']+)'", body)
    sh = _read("docker-entrypoint.sh").split("machine_id() {", 1)[1].split("done'", 1)[0]
    assert re.findall(r"/(?:etc|var|sys)/[\w/-]+", sh) == paths
