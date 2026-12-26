# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""/v2/{path} is served without a login: it must never leave the dist folder."""
from urllib.parse import unquote

import pytest

from backend import main


@pytest.fixture
def dist(tmp_path, monkeypatch):
    d = tmp_path / "frontend" / "dist"
    d.mkdir(parents=True)
    (d / "index.html").write_text("index")
    (d / "logo.svg").write_text("logo")
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "users.db").write_text("secret")
    (tmp_path / "frontend" / "dist-old").mkdir()
    (tmp_path / "frontend" / "dist-old" / "a").write_text("secret")
    monkeypatch.setattr(main, "_dist", d)
    return d


@pytest.mark.parametrize("path", [
    "../../state/users.db", "%2e%2e/%2e%2e/state/users.db", "..%2f..%2fstate%2fusers.db",
    "x/../../../state/users.db", "../dist-old/a", "nope/deep/link", "", "a\x00b", "a" * 5000,
])
def test_paths_outside_dist_get_index(dist, path):
    assert main._dist_file(unquote(path)) == dist.resolve() / "index.html"


def test_absolute_path_gets_index(dist, tmp_path):
    assert main._dist_file(str(tmp_path / "state" / "users.db")) == dist.resolve() / "index.html"


def test_real_file_is_served(dist):
    assert main._dist_file("logo.svg") == dist.resolve() / "logo.svg"
