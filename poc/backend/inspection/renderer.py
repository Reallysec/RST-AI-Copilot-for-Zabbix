# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
from __future__ import annotations
from typing import Any, Callable

_SECTION_TITLES = {"overview": "概览", "trend": "环比", "findings": "异常项",
                   "problems": "未恢复问题", "suggestion": "处置建议"}
_SEV_NAMES = {"critical": "严重", "high": "高", "medium": "中", "low": "低"}

def _sec_overview(md: list[str], rr: dict[str, Any]) -> None:
    md.append(f"- 状态：`{rr['status']}` · 最高级别：`{rr['severity_max']}`")
    md.append(f"- 异常项：{len(rr['findings'])} · 未恢复问题：{len(rr['problems'])}")
    counts = rr.get("severity_counts") or {}
    if counts:
        parts = [f"{_SEV_NAMES.get(sev, sev)} {n}" for sev, n in counts.items()]
        md.append(f"- 分级：{' · '.join(parts)}")
    if rr.get("errors"):
        md.append(f"- ⚠️ 降级：{len(rr['errors'])} 项检查出错")

def _sec_trend(md: list[str], rr: dict[str, Any]) -> None:
    delta = rr.get("delta")
    if not delta:
        md.append("_首次巡检，无环比基线。_"); return
    md.append(f"- 新增 {len(delta['new'])} · 已恢复 {len(delta['resolved'])} · "
              f"持续 {delta['persisting_count']}（对比 {delta.get('prev_created_at') or '—'}）")
    for d in delta["new"]:
        md.append(f"- 🔺 新增 **{d.get('host', '?')}**：{d.get('detail', '')}")
    for d in delta["resolved"]:
        md.append(f"- ✅ 已恢复 **{d.get('host', '?')}**：{d.get('detail', '')}")

def _sec_findings(md: list[str], rr: dict[str, Any]) -> None:
    if not rr["findings"]:
        md.append("_无异常。_"); return
    md.append("| 主机 | 指标 | 当前值 | 阈值 | 级别 |")
    md.append("|---|---|---:|---:|---|")
    for f in rr["findings"]:
        md.append(f"| {f['host']} | {f['metric']} | {f['value']} | {f['threshold']} | {f['severity']} |")

def _sec_problems(md: list[str], rr: dict[str, Any]) -> None:
    if not rr["problems"]:
        md.append("_无未恢复问题。_"); return
    for p in rr["problems"]:
        md.append(f"- **{p['host']}**：{p['detail']}（{p['severity']}）")

def _sec_suggestion(md: list[str], rr: dict[str, Any]) -> None:
    md.append(rr.get("ai_summary") or "_无建议。_")

_RENDERERS: dict[str, Callable[[list[str], dict[str, Any]], None]] = {
    "overview": _sec_overview, "trend": _sec_trend, "findings": _sec_findings,
    "problems": _sec_problems, "suggestion": _sec_suggestion}

def render_markdown(template: dict[str, Any], run_result: dict[str, Any]) -> str:
    md: list[str] = [f"# {template.get('title') or '巡检报告'}", "",
                     f"- 任务：{run_result['task_name']}",
                     f"- 时间：{run_result['created_at']}", ""]
    for sec in template.get("sections", []):
        fn = _RENDERERS.get(sec)
        if not fn:
            continue
        md.append(f"## {_SECTION_TITLES.get(sec, sec)}"); md.append("")
        fn(md, run_result); md.append("")
    return "\n".join(md)
