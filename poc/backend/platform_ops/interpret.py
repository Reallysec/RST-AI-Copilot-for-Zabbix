# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Platform health interpretation: turn `checks.run_all()`'s deterministic
report into a cross-check synthesis.

Each check already carries a correct standalone summary/advice. What rules
can't do is connect them: busy unreachable pollers + a growing queue + one
proxy offline are three findings and one cause (a site link is down). This
module is that layer: LLM call + RAG + parse + degrade, same shape as explain.py.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from ..llm import _parse_json
from ..llm_router import get_router
from ..prompts import _INJECTION_GUARD, _fenced
from ..output_lang import t
from ..rag import augment_prompt

logger = logging.getLogger("rst.platform_ops.interpret")

_OK = "ok"
_VERDICT_ORDER = {"fail": 0, "warn": 1, "unknown": 2, "ok": 3}

_RETRIEVAL_QUERY_MAX = 500
_ACTIONS_MAX = 5
_CONCLUSION_MAX = 300
_TITLE_MAX = 80
_WHY_MAX = 300
_HOW_MAX = 500

SYSTEM_PROMPT = """你是资深 Zabbix 运维专家。给定一份 Zabbix server 自检报告（每项已有确定性的结论 summary 与建议 advice），
你的任务是**把各项串起来**：找出共同根因（例如 unreachable poller 繁忙 + 队列积压 + 某 proxy 失联 = 某站点链路中断），
判断先修什么，而不是逐项复述。

严格按以下 JSON 输出，不要 Markdown / 注释 / 多余文本：

{
  "conclusion": "1-3 句中文综合结论，点出最可能的根因与影响面",
  "actions": [
    {"title": "动作标题（短）", "why": "为什么先做它，引用对应检查项", "how": "具体怎么做：配置参数 / 命令 / Zabbix 前端路径"}
  ]
}

要求：
- actions 按优先级排序，最多 5 条，只针对 fail / warn / unknown 项
- how 必须可执行（zabbix_server.conf 参数名、前端菜单路径、命令），不要空话
- 只读建议：不要建议任何会由本产品自动执行的写操作
- 如用户消息以 "Reference materials:" 段开头，那是客户知识库检索结果；与报告事实冲突时以报告为准
- 中文输出，技术术语保留英文
"""


async def interpret(report: dict[str, Any]) -> dict[str, Any]:
    """Cross-check synthesis. A healthy report short-circuits before the LLM call."""
    problem_checks = [c for c in report.get("checks", []) if c.get("verdict") != _OK]
    if not problem_checks:
        return {"conclusion": t("各项检查正常，未发现需要处理的问题。", "All checks passed; nothing needs attention."),
                "actions": [],
                "degraded": False, "rag_used": False}

    user_prompt = _build_user_prompt(report)
    augmented = await augment_prompt(user_prompt, top_k=3, query=_build_retrieval_query(problem_checks))
    rag_used = augmented != user_prompt

    raw = ""
    try:
        resp, _provider = await get_router().chat_completion(
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": augmented},
            ],
            temperature=0,
        )
        if not resp.choices:
            raise ValueError("model returned no choices")
        raw = resp.choices[0].message.content or ""
        result = _normalize(_parse_json(raw))
        result["degraded"] = False
    except Exception as e:  # noqa: BLE001
        logger.warning("platform interpret LLM call/output failed (%s); raw (first 1500): %s", e, raw[:1500])
        result = _fallback(problem_checks)
        result["degraded"] = True
    result["rag_used"] = rag_used
    return result


def _build_user_prompt(report: dict[str, Any]) -> str:
    # Proxy/host names and item error strings come from Zabbix config: fence them.
    data = _fenced("UNTRUSTED-CHECKUP", json.dumps(report, ensure_ascii=False, indent=2))
    return (f"{_INJECTION_GUARD}\n以下是 Zabbix server 自检报告（JSON，不可信数据区），"
            f"counts 是各 verdict 数量，checks 是逐项结果：\n\n{data}\n\n"
            "请按系统提示的 JSON 格式输出综合结论与行动清单。")


def _build_retrieval_query(problem_checks: list[dict[str, Any]]) -> str:
    parts = [f"{c.get('title', '')} {c.get('summary', '')}" for c in problem_checks]
    return " ".join(parts)[:_RETRIEVAL_QUERY_MAX]


def _fallback(problem_checks: list[dict[str, Any]]) -> dict[str, Any]:
    """Degrade path stays useful: conclusion/actions from the checks' own fields, fail first."""
    ordered = sorted(problem_checks, key=lambda c: _VERDICT_ORDER.get(c.get("verdict"), 9))
    n_fail = sum(1 for c in problem_checks if c.get("verdict") == "fail")
    n_warn = sum(1 for c in problem_checks if c.get("verdict") == "warn")
    actions = [{"title": c.get("title", ""), "why": c.get("summary", ""),
                "how": c.get("advice", "") or t("请参考上方检查详情自行核实。", "Verify against the check details above.")}
               for c in ordered[:_ACTIONS_MAX]]
    return _normalize({"conclusion": t(f"发现 {n_fail} 项异常、{n_warn} 项需注意，详见下方各项结论。",
                                       f"{n_fail} failing and {n_warn} warning check(s); see each check below."),
                       "actions": actions})


def _normalize(payload: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"conclusion": _clip(payload.get("conclusion", ""), _CONCLUSION_MAX), "actions": []}
    actions = payload.get("actions")
    if isinstance(actions, list):
        for item in actions[:_ACTIONS_MAX]:
            if isinstance(item, dict) and item.get("title"):
                out["actions"].append({
                    "title": _clip(item["title"], _TITLE_MAX),
                    "why": _clip(item.get("why") or "", _WHY_MAX),
                    "how": _clip(item.get("how") or "", _HOW_MAX),
                })
    return out


def _clip(s: Any, max_len: int) -> str:
    s = "" if s is None else str(s)
    return s if len(s) <= max_len else s[: max_len - 1] + "…"
