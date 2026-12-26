# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Model-facing times follow the viewer's X-RST-Timezone; bad or missing zone → UTC."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import viewer_tz


def test_header_sets_zone_for_tool_output():
    app = FastAPI()
    app.add_middleware(viewer_tz.ViewerTimezoneMiddleware)
    app.get("/t")(lambda: {"iso": viewer_tz.iso(1791741000), "line": viewer_tz.prompt_line()})
    c = TestClient(app)
    r = c.get("/t", headers={"X-RST-Timezone": "Asia/Shanghai"}).json()
    assert r["iso"] == "2026-10-12T01:50:00+08:00"
    assert "Asia/Shanghai（UTC+08:00）" in r["line"]
    assert c.get("/t").json()["iso"].endswith("+00:00")
    assert c.get("/t", headers={"X-RST-Timezone": "../../etc/passwd"}).json()["iso"].endswith("+00:00")


def test_localize_rewrites_zabbix_clocks_and_keeps_seconds():
    doc = {"eventid": "1", "clock": "1791741000", "r_clock": "0", "hosts": [{"lastclock": 1791741000}], "name": "clock"}
    out = viewer_tz.localize(doc)
    assert out["clock"] == "2026-10-11T17:50:00+00:00" and out["clock_unix"] == 1791741000
    assert out["r_clock"] == "0" and "r_clock_unix" not in out
    assert out["hosts"][0]["lastclock_unix"] == 1791741000
    assert out["name"] == "clock" and doc["clock"] == "1791741000"
