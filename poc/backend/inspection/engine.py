# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
from __future__ import annotations
import asyncio, json, logging, uuid
from datetime import datetime, timezone
from typing import Any
from backend import zabbix_client
from backend.llm_router import get_router
from backend.inspection import checks, renderer, store, notify

logger = logging.getLogger("rst.inspection.engine")
_SEV_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}

def _new_id() -> str:
    return uuid.uuid4().hex

def _max_severity(findings: list[dict[str, Any]]) -> str:
    if not findings:
        return "low"
    return max(findings, key=lambda f: _SEV_RANK.get(f.get("severity", "low"), 0))["severity"]

def _prev_items(prev: dict[str, Any] | None) -> tuple[list[dict[str, Any]], str | None]:
    """从上轮报告 payload_json 解析 findings+problems；解析失败当作无基线。"""
    if not prev:
        return [], None
    try:
        payload = json.loads(prev.get("payload_json") or "{}")
        items = list(payload.get("findings") or []) + list(payload.get("problems") or [])
        return items, prev.get("created_at")
    except (ValueError, TypeError) as e:  # noqa: BLE001
        logger.warning(f"prev payload parse failed: {e}")
        return [], prev.get("created_at")

def _identity(item: dict[str, Any]) -> tuple:
    return (item.get("host"), item.get("metric"), item.get("detail"))

def compute_delta(current: list[dict[str, Any]], previous: list[dict[str, Any]],
                  *, prev_created_at: str | None) -> dict[str, Any]:
    """环比：对比当前与上轮 items（身份键 host+metric+detail）。"""
    prev_keys = {_identity(p) for p in previous}
    curr_keys = {_identity(c) for c in current}
    new = [c for c in current if _identity(c) not in prev_keys]
    resolved = [p for p in previous if _identity(p) not in curr_keys]
    persisting = len(curr_keys & prev_keys)
    return {"new": new, "resolved": resolved, "persisting_count": persisting,
            "prev_created_at": prev_created_at}

def severity_counts(items: list[dict[str, Any]]) -> dict[str, int]:
    """按 severity 计数，仅含非零级别，键顺序 critical→high→medium→low。"""
    tally: dict[str, int] = {}
    for it in items:
        sev = it.get("severity", "low")
        tally[sev] = tally.get(sev, 0) + 1
    return {sev: tally[sev] for sev in ("critical", "high", "medium", "low") if sev in tally}

async def _ai_summary(run_result: dict[str, Any], template: dict[str, Any]) -> str:
    system = template.get("ai_tone_prompt") or "你是资深运维工程师，语气务实简洁。"
    delta = run_result.get("delta")
    facts = json.dumps({"severity_counts": run_result.get("severity_counts", {}),
                        "delta": {"new": [d.get("detail") for d in delta["new"]],
                                  "resolved": [d.get("detail") for d in delta["resolved"]],
                                  "persisting_count": delta["persisting_count"]} if delta else None,
                        "findings": run_result["findings"][:20],
                        "problems": run_result["problems"][:20]}, ensure_ascii=False)
    try:
        resp, _ = await get_router().chat_completion(messages=[
            {"role": "system", "content": system + " 有 delta 环比时先点出新增异常的可能根因与变化趋势，"
         "再给处置建议；基于事实写 120-200 字中文，纯文本。"},
            {"role": "user", "content": facts}])
        return resp.choices[0].message.content.strip()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ai summary failed: {e}")
        return "（AI 摘要生成失败，见明细。）"

async def run(task: dict[str, Any], config: dict[str, Any], *, notify_enabled: bool = True) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    checks_by_id = {c["id"]: c for c in config.get("checks", [])}
    selected = [checks_by_id[cid] for cid in task.get("checks", [])
                if cid in checks_by_id and checks_by_id[cid].get("enabled", True)]
    default_group = task.get("host_group", "")

    zabbix_ok = await zabbix_client.ping()
    results = await asyncio.gather(*[checks.run_check(c, default_group) for c in selected]) if zabbix_ok else []

    findings, problems, errors = [], [], []
    if not zabbix_ok:
        errors.append("Zabbix 不可达")
    for res in results:
        if res["error"]:
            errors.append(f"{res['check_id']}: {res['error']}")
        target = problems if res["type"] == "problem_summary" else findings
        target.extend(res["findings"])

    all_items = findings + problems
    severity_max = _max_severity(all_items)
    counts = severity_counts(all_items)
    template = next((t for t in config.get("templates", []) if t["id"] == task.get("template")),
                    config.get("templates", [{}])[0])
    # status：fail（severity 触达 template 告警阈值）> degraded（有 error）> ok
    alert_rank = _SEV_RANK.get(template.get("alert_severity", "high"), 2)
    breach = bool(all_items) and _SEV_RANK.get(severity_max, 0) >= alert_rank
    status = "fail" if breach else ("degraded" if errors else "ok")
    prev = await store.latest_for_task(task["id"])
    prev_items, prev_created_at = _prev_items(prev)
    delta = compute_delta(all_items, prev_items, prev_created_at=prev_created_at) if prev else None
    run_result = {"task_name": task.get("name", task["id"]), "created_at": now, "status": status,
                  "severity_max": severity_max, "severity_counts": counts, "delta": delta,
                  "findings": findings, "problems": problems, "errors": errors}
    run_result["ai_summary"] = await _ai_summary(run_result, template)
    markdown = renderer.render_markdown(template, run_result)

    report = {"id": _new_id(), "task_id": task["id"], "task_name": run_result["task_name"],
              "created_at": now, "status": status, "severity_max": severity_max,
              "findings_count": len(findings) + len(problems),
              "summary": run_result["ai_summary"], "markdown": markdown,
              "payload_json": json.dumps({"findings": findings, "problems": problems,
                                          "errors": errors}, ensure_ascii=False)}
    await store.insert(report)

    if notify_enabled:
        await notify.dispatch(task.get("channels", []), config, report)
    return report
