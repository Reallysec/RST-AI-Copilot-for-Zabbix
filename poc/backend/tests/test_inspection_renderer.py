# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
from backend.inspection import renderer

def test_render_respects_section_order_and_toggle():
    tmpl = {"title": "巡检", "sections": ["findings", "overview"], "ai_tone_prompt": ""}
    rr = {"task_name": "每日", "created_at": "2026-07-03T00:00:00+00:00", "status": "ok",
          "severity_max": "high", "ai_summary": "摘要文本",
          "findings": [{"host": "web-1", "metric": "cpu", "value": 92, "threshold": 85,
                        "severity": "high", "detail": "cpu=92"}],
          "problems": [], "errors": []}
    md = renderer.render_markdown(tmpl, rr)
    assert md.index("## 异常项") < md.index("## 概览")   # findings 在 overview 前
    assert "web-1" in md and "suggestion" not in md          # 未开启的 section 不出现


def test_overview_renders_severity_buckets():
    tmpl = {"title": "巡检", "sections": ["overview"], "ai_tone_prompt": ""}
    rr = {"task_name": "每日", "created_at": "2026-07-03T00:00:00+00:00", "status": "ok",
          "severity_max": "critical", "ai_summary": "", "findings": [], "problems": [],
          "errors": [], "severity_counts": {"critical": 2, "high": 5, "medium": 1}}
    md = renderer.render_markdown(tmpl, rr)
    assert "分级：" in md
    assert "严重 2" in md and "高 5" in md and "中 1" in md
    assert "低" not in md   # 0 值级别省略


def test_overview_no_severity_line_when_missing_key():
    tmpl = {"title": "巡检", "sections": ["overview"], "ai_tone_prompt": ""}
    rr = {"task_name": "每日", "created_at": "2026-07-03T00:00:00+00:00", "status": "ok",
          "severity_max": "low", "ai_summary": "", "findings": [], "problems": [], "errors": []}
    md = renderer.render_markdown(tmpl, rr)   # 缺 severity_counts 键，不报错
    assert "分级：" not in md


def _rr(delta):
    return {"task_name": "每日", "created_at": "2026-07-04T00:00:00+00:00", "status": "ok",
            "severity_max": "low", "ai_summary": "", "findings": [], "problems": [],
            "errors": [], "delta": delta}


def test_trend_section_first_run_baseline():
    tmpl = {"title": "巡检", "sections": ["trend"], "ai_tone_prompt": ""}
    md = renderer.render_markdown(tmpl, _rr(None))
    assert "## 环比" in md and "首次巡检" in md


def test_trend_section_with_delta():
    tmpl = {"title": "巡检", "sections": ["trend"], "ai_tone_prompt": ""}
    delta = {"new": [{"host": "h3", "metric": "disk", "detail": "disk=88"}],
             "resolved": [{"host": "h2", "metric": "mem", "detail": "mem=95"}],
             "persisting_count": 1, "prev_created_at": "2026-07-03T00:00:00+00:00"}
    md = renderer.render_markdown(tmpl, _rr(delta))
    assert "新增 1" in md and "已恢复 1" in md and "持续 1" in md
    assert "disk=88" in md and "mem=95" in md


def test_trend_section_missing_key_safe():
    tmpl = {"title": "巡检", "sections": ["trend"], "ai_tone_prompt": ""}
    rr = _rr(None); del rr["delta"]           # 旧 payload 无 delta 键
    md = renderer.render_markdown(tmpl, rr)    # 不报错
    assert "## 环比" in md
