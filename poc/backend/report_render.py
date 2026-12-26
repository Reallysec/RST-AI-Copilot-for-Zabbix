# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Markdown rendering for the network-ops report. Pure functions, no I/O.

Ported from the Elastic edition's report_render; the security sections are
replaced by link capacity / forecast / problem stats / availability / SLA, and
the AI-usage sections this repo already had live on as the appendix.
"""

from __future__ import annotations

from . import report_agg


def _kpi(label: str, value) -> str:
    return f"- **{label}**：{value}"


def _esc(s) -> str:
    return str(s if s is not None else "—").replace("|", "\\|")


def fmt_bps(v: float | None) -> str:
    if v is None:
        return "—"
    for unit, div in (("Gbps", 1e9), ("Mbps", 1e6), ("Kbps", 1e3)):
        if v >= div:
            return f"{v / div:.2f} {unit}"
    return f"{v:.0f} bps"


def fmt_dur(s: float | None) -> str:
    if s is None:
        return "—"
    s = int(s)
    if s >= 86400:
        return f"{s // 86400}天{s % 86400 // 3600}小时"
    if s >= 3600:
        return f"{s // 3600}小时{s % 3600 // 60}分"
    if s >= 60:
        return f"{s // 60}分{s % 60}秒"
    return f"{s}秒"


def _pct(v) -> str:
    return "—" if v is None else f"{v}%"


def _degraded_note(src: dict) -> list[str] | None:
    reason = (src or {}).get("degraded")
    if not reason:
        return None
    return [f"> ⚠️ 本节数据获取失败，下方数字**不代表真实情况**：{reason}", ""]


def _section_exec(ctx: dict) -> list[str]:
    p, links, av = ctx["problems"], ctx["links"], ctx["availability"]
    sev = {r["severity"]: r["count"] for r in p["severity"]}
    return [
        "## 一、摘要", "",
        _kpi("故障总数", f"{p['total']:,}"),
        _kpi("严重 + 灾难", f"{sev.get('严重', 0) + sev.get('灾难', 0):,}"),
        _kpi("MTTA / MTTR", f"{fmt_dur(p['mtta_s'])} / {fmt_dur(p['mttr_s'])}"),
        _kpi(f"利用率 ≥ {links['busy_threshold_pct']:g}% 的链路", len(links["busy"])),
        _kpi("平均可用性（ICMP）", _pct(av["avg_pct"])),
        "",
    ]


def _link_table(rows: list[dict], with_left: bool = False) -> list[str]:
    head = "| 主机 | 接口 | 带宽 | P95 入 | P95 出 | P95 利用率 |"
    sep = "|---|---|---:|---:|---:|---:|"
    if with_left:
        head, sep = head + " 预计满载 |", sep + "---:|"
    out = [head, sep]
    for x in rows:
        line = (f"| {_esc(x['host'])} | {_esc(x['name'] or x['interface'])} | {fmt_bps(x['speed_bps'])} | "
                f"{fmt_bps(x['in_p95_bps'])} | {fmt_bps(x['out_p95_bps'])} | {_pct(x['util_pct'])} |")
        if with_left:
            line += f" {x['days_left']} 天 |"
        out.append(line)
    return out + [""]


def _section_links(ctx: dict) -> list[str]:
    links = ctx["links"]
    lines = ["## 二、链路容量", ""]
    note = _degraded_note(links)
    if note:
        return lines + note
    if not links["total"]:
        return lines + ["_本周期没有接口流量趋势数据（net.if.in/out）。_", ""]
    lines += [_kpi("统计接口数", links["total"]),
              _kpi("口径", "小时趋势均值的 P95；利用率取入/出方向较高者 ÷ 接口速率"), "",
              f"**Top {len(links['top'])} 繁忙链路**", ""]
    lines += _link_table(links["top"])
    if links["busy"]:
        lines += [f"**P95 利用率 ≥ {links['busy_threshold_pct']:g}% 的链路：{len(links['busy'])} 条**", ""]
        lines += _link_table(links["busy"])
    return lines


def _section_forecast(ctx: dict) -> list[str]:
    links = ctx["links"]
    lines = ["## 三、容量预测", "",
             f"> 按本周期小时趋势做线性拟合（同 Zabbix timeleft），列出 {report_agg.FORECAST_HORIZON_DAYS:g} 天内预计满载的链路。", ""]
    note = _degraded_note(links)
    if note:
        return lines + note
    if not links["forecast"]:
        return lines + ["_预测期内没有链路会满载。_", ""]
    return lines + _link_table(links["forecast"], with_left=True)


def _section_problems(ctx: dict) -> list[str]:
    p = ctx["problems"]
    lines = ["## 四、故障统计", ""]
    note = _degraded_note(p)
    if note:
        return lines + note
    if not p["total"]:
        return lines + ["_本周期无故障。_", ""]
    lines += [
        _kpi("故障数", f"{p['total']:,}（已恢复 {p['resolved']:,} · 未恢复 {p['open']:,} · 已确认 {p['acknowledged']:,}）"),
        _kpi("MTTA（平均确认时长）", fmt_dur(p["mtta_s"])),
        _kpi("MTTR（平均恢复时长）", fmt_dur(p["mttr_s"])),
        _kpi("严重度分布", " / ".join(f"{r['severity']} {r['count']}" for r in p["severity"] if r["count"]) or "—"),
        "", "**Top 触发器**", "", "| 触发器 | 严重度 | 次数 |", "|---|---|---:|",
    ]
    lines += [f"| {_esc(t['name'])} | {t['severity']} | {t['count']:,} |" for t in p["top_triggers"]]
    lines += ["", "**Top 主机**", "", "| 主机 | 故障数 |", "|---|---:|"]
    lines += [f"| {_esc(h['host'])} | {h['count']:,} |" for h in p["top_hosts"]]
    return lines + [""]


def _section_availability(ctx: dict) -> list[str]:
    av = ctx["availability"]
    lines = ["## 五、可用性", ""]
    note = _degraded_note(av)
    if note:
        return lines + note
    if not av["hosts"]:
        return lines + ["_没有 ICMP ping（icmpping）监控项的趋势数据。_", ""]
    lines += [_kpi("统计主机数", av["hosts"]), _kpi("平均可用性", _pct(av["avg_pct"])), ""]
    if av["worst"]:
        lines += ["| 主机 | 可用性 |", "|---|---:|"]
        lines += [f"| {_esc(r['host'])} | {r['availability_pct']}% |" for r in av["worst"]]
        lines.append("")
    return lines


def render_sla(sla: dict) -> list[str]:
    lines = ["## 六、SLA 可用性", ""]
    note = _degraded_note(sla)
    if note:
        return lines + note
    if not sla["slas"]:
        return lines + ["_Zabbix 中未配置 SLA。_", ""]
    for s in sla["slas"]:
        lines += [f"**{_esc(s['name'])}**（SLO {_pct(s['slo'])}）", "",
                  "| 服务 | SLI | 停机 | 排除停机 | 达标 |", "|---|---:|---:|---:|---|"]
        for r in s["services"]:
            met = "—" if r["slo_met"] is None else ("是" if r["slo_met"] else "**否**")
            lines.append(f"| {_esc(r['name'])} | {_pct(r['sli'])} | {fmt_dur(r['downtime_s'])} | "
                         f"{len(r['excluded_downtimes'])} | {met} |")
        lines.append("")
    return lines


def _section_appendix(ctx: dict) -> list[str]:
    au = ctx["audit"]
    lines = ["## 附录 · AI 用量与系统健康", ""]
    note = _degraded_note(au)
    if note:
        return lines + note
    lines += [
        _kpi("总调用", f"{au['total']:,} 次"),
        _kpi("成功率", f"{au['success_rate'] * 100:.1f}%（{au['success']:,} success / {au['fail']:,} fail）"),
        _kpi("独立用户", f"{au['unique_users']} 名"),
        _kpi("独立主机组", f"{au['unique_indexes']} 个"),
    ]
    if au.get("avg_duration_ms") is not None:
        lines.append(_kpi("平均响应", f"{au['avg_duration_ms']} ms"))
    lines.append("")
    if au["by_action"]:
        lines += ["| action | 次数 | success | fail |", "|---|---:|---:|---:|"]
        lines += [f"| `{r['action']}` | {r['count']:,} | {r['success']:,} | {r['fail']:,} |" for r in au["by_action"]]
        lines.append("")
    if au["top_indexes"]:
        lines += ["**Top 主机组**：", *[f"- `{r['index']}` · {r['count']:,} 次" for r in au["top_indexes"]], ""]
    if au["top_users"]:
        lines += ["**Top 用户**：", *[f"- `{r['user']}` · {r['count']:,} 次" for r in au["top_users"]], ""]
    lines += ["**LLM Provider 健康**", "", "| id | model | enabled | total | failed | last error |",
              "|---|---|---:|---:|---:|---|"]
    for p in ctx.get("providers", []):
        last_err = _esc((p.get("last_error") or "—")[:60] or "—")
        lines.append(f"| `{p['id']}` | `{p['model']}` | {p['enabled']} | "
                     f"{p.get('total_calls', 0):,} | {p.get('total_failures', 0):,} | {last_err} |")
    return lines + [""]


def assemble_markdown(ctx: dict) -> str:
    md = [
        f"# {ctx['label']}网络运维报告", "",
        _kpi("生成时间", ctx["generated_at"]),
        _kpi("周期", f"{ctx['label']} ({ctx['start_at']} → {ctx['end_at']})"),
        _kpi("License 状态", f"`{ctx.get('license_status')}` · type=`{ctx.get('license_type') or '—'}`"),
        "",
    ]
    degraded = report_agg.collect_degraded(ctx)
    if degraded:
        md += ["> ⚠️ **本报告数据不完整。** 以下数据源获取失败，相关章节的数字为占位零值，不代表真实情况：", ""]
        md += [f">   - {d['label']}：{d['reason']}" for d in degraded]
        md.append("")
    md += _section_exec(ctx)
    md += _section_links(ctx)
    md += _section_forecast(ctx)
    md += _section_problems(ctx)
    md += _section_availability(ctx)
    if ctx.get("sla") is not None:
        md += render_sla(ctx["sla"])
    md += _section_appendix(ctx)
    md += ["---", "_由 RST AI Copilot for Zabbix 自动生成。请人工复核后再分发。_"]
    return "\n".join(md)
