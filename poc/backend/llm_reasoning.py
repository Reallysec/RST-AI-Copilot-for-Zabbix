# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""推理强度（「思考模式」）——一个意图，按供应商翻译成各家的参数。

为什么要有这一层：2025 年后的主流模型（豆包 / o-系 / GPT-5 / Claude / Qwen3 /
DeepSeek-R1 / Gemini 2.5）默认都先推理再作答。对告警调查这种活值得；对「把一句
话翻成 5 个问句」「起个会话标题」这种活，等 80 秒思考只换来 3 秒的输出。
实测 2026-09-14（ark-code-latest）：角度建议开思考首条 80–144s，关掉 1–2s；
NL→DSL 开思考首字 30s，有的问题 300s 都不出字。

调用方只说三档意图，不碰供应商细节：
    none  这活不需要推理，能关就关
    low   要一点，但别多想（NL→DSL 这种有明确输出格式的）
    high  真正需要推理的（分诊 / 调查 / 检测规则）
不传 = 不动，模型按自己的默认来。

供应商侧另有一个覆盖开关（llm_providers.yml 里每个 provider 的 `reasoning`）：
    auto  按调用方意图（默认）
    off / low / high  不管调用方说什么，一律这一档
给的是「我接的这个私有模型就是慢 / 就是要最准」的客户，不用找我们改代码。

翻译表只对认识的家族发参数；认不出来就什么都不发——发错参数被 400 比慢更糟。
路由层还有一道兜底：带了参数被 400，去掉参数再试一次。
"""
from __future__ import annotations

import re
from typing import Any, Literal

Level = Literal["none", "low", "high"]
LEVELS: tuple[str, ...] = ("none", "low", "high")
# provider 级覆盖的合法值。
PROVIDER_MODES: tuple[str, ...] = ("auto", "off", "low", "high")

# 只有这些 OpenAI 模型认 reasoning_effort；gpt-4o / gpt-4.1 收到会 400。
_OPENAI_REASONING_MODEL = re.compile(r"^(o[1-9]|gpt-5)")


def normalize_mode(value: Any) -> str:
    v = str(value or "auto").strip().lower()
    return v if v in PROVIDER_MODES else "auto"


def resolve(provider_mode: str, hint: str | None) -> str | None:
    """provider 覆盖 > 调用方意图 > 不动。返回 none/low/high 或 None（不发参数）。"""
    mode = normalize_mode(provider_mode)
    if mode == "off":
        return "none"
    if mode in ("low", "high"):
        return mode
    if hint in LEVELS:
        return hint
    return None


def from_request(value: str | None, default: str | None) -> str | None:
    """请求里的用户开关（"on" / "off" / None）→ 调用方意图。不传 = 这一步的默认档。"""
    if value == "on":
        return "high"
    if value == "off":
        return "none"
    return default


def detect_family(base_url: str, model: str, kind: str = "openai") -> str:
    """按 base_url / 模型名猜供应商家族。猜不出来 → unknown（不发任何参数）。"""
    u = (base_url or "").lower()
    m = (model or "").lower()
    if kind == "azure":
        return "openai"
    # 方舟（volces）上挂着第三方模型：kimi / glm / minimax 收到豆包的思考参数直接
    # 400 InvalidParameter（2026-09-18 实测），所以家族按模型名定，base_url 只在
    # 模型名认不出时兜底。
    if m.startswith(("doubao", "ark-", "seed-")):
        return "ark"
    if m.startswith("minimax") and ("minimaxi.com" in u or "minimax.io" in u):
        return "minimax"
    if m.startswith(("kimi", "glm", "minimax")):
        return "unknown"
    if "deepseek" in u or m.startswith("deepseek"):
        return "deepseek"
    if "volces.com" in u or "volcengine" in u:
        return "ark"
    if "dashscope" in u or "aliyuncs" in u:
        return "dashscope"
    if "anthropic" in u or m.startswith("claude"):
        return "anthropic"
    if "generativelanguage.googleapis" in u or m.startswith("gemini"):
        return "gemini"
    if "openrouter" in u:
        return "openrouter"
    # 百炼以外的 Qwen 基本是自建 vLLM / SGLang 或 RST AI Fabric（vLLM 前面的网关）：
    # 它们认 chat_template_kwargs，不认百炼的顶层 enable_thinking（vLLM 会忽略）。
    if m.startswith(("qwen", "qwq")):
        return "vllm"
    if "api.openai.com" in u or _OPENAI_REASONING_MODEL.match(m):
        return "openai"
    return "unknown"


def params_for(family: str, model: str, level: str) -> dict[str, Any]:
    """把一档意图翻成 chat.completions.create 的额外 kwargs。空 dict = 这家表达不了，
    按模型默认。"""
    m = (model or "").lower()
    if family == "ark":
        # 方舟认 reasoning_effort（2026-09-18 实测同一研判提示，ark-code-latest：
        # minimal 5.3s / low 8.4s / medium 9.6s / 不传 52s / thinking enabled 70s；
        # `thinking.type=auto` 400）。low 仍有少量推理增量，够 JSON 格式任务用。
        return {"reasoning_effort": {"none": "minimal", "low": "low", "high": "high"}[level]}
    if family == "openai":
        if not _OPENAI_REASONING_MODEL.match(m):
            return {}
        return {"reasoning_effort": {"none": "minimal", "low": "low", "high": "high"}[level]}
    if family == "dashscope":
        # Qwen3 系列认 enable_thinking；老模型忽略 extra_body 里不认识的键。
        return {"extra_body": {"enable_thinking": level != "none"}}
    if family == "vllm":
        # Qwen3 的 chat template 读 enable_thinking；不认这个变量的模板（Qwen2.5）直接忽略。
        return {"extra_body": {"chat_template_kwargs": {"enable_thinking": level != "none"}}}
    if family == "anthropic":
        if level == "none":
            return {"extra_body": {"thinking": {"type": "disabled"}}}
        budget = 1024 if level == "low" else 8192
        return {"extra_body": {"thinking": {"type": "enabled", "budget_tokens": budget}}}
    if family == "gemini":
        # OpenAI 兼容口只认 low / medium / high；关不掉，none 退成 low。
        return {"reasoning_effort": "low" if level in ("none", "low") else "high"}
    if family == "openrouter":
        if level == "none":
            return {"extra_body": {"reasoning": {"enabled": False}}}
        return {"extra_body": {"reasoning": {"effort": level}}}
    # deepseek：思考与否由模型名决定（deepseek-chat / deepseek-reasoner），没有参数。
    return {}


def always_params(family: str) -> dict[str, Any]:
    """无论推理档位都要带的参数。

    MiniMax 官方口（M2 起）默认把思考过程以 <think>…</think> 写进 content 开头，
    下游 JSON 解析直接失败；reasoning_split=True 把思考挪到 reasoning_details /
    reasoning_content，content 只剩答案（2026-10-06 实测 MiniMax-M3）。
    """
    if family == "minimax":
        return {"extra_body": {"reasoning_split": True}}
    return {}


def merge_params(kwargs: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    """把翻译出来的参数合进调用 kwargs；extra_body 是 dict 要合并，不能整个覆盖
    （调用方自己可能也带了 extra_body）。"""
    out = dict(kwargs)
    for k, v in extra.items():
        if k == "extra_body" and isinstance(out.get("extra_body"), dict):
            out["extra_body"] = {**out["extra_body"], **v}
        else:
            out[k] = v
    return out


# ── 内联 <think>…</think> ────────────────────────────────────────────────────
# vLLM 没开 --reasoning-parser 时（自建 vLLM、RST AI Fabric 后面的某些模型），Qwen3 /
# DeepSeek-R1 这类模型把思考过程原样写在 content 开头：`<think>…</think>\n\n答案`。
# 关思考（enable_thinking=false）的 Qwen3 也会留一个空的 `<think>\n\n</think>`。
# 下游全按 content 解析 JSON，所以路由层统一把它挪到 reasoning_content。
# 有些模板把开标签放进了提示词，输出里只剩一个孤立的 `</think>`：非流式也认这种。

_THINK_OPEN = "<think>"
_THINK_CLOSE = "</think>"


def split_think(text: str) -> tuple[str, str]:
    """(reasoning, content)。没有思考块时 reasoning 为空、content 原样返回。"""
    if not isinstance(text, str) or _THINK_CLOSE not in text:
        return "", text
    head = text.lstrip()
    if head.startswith(_THINK_OPEN):
        body = head[len(_THINK_OPEN):]
        end = body.find(_THINK_CLOSE)
        return body[:end].strip(), body[end + len(_THINK_CLOSE):].lstrip()
    if _THINK_OPEN not in text:
        end = text.find(_THINK_CLOSE)
        return text[:end].strip(), text[end + len(_THINK_CLOSE):].lstrip()
    return "", text


class ThinkTagSplitter:
    """流式版 split_think：标签可能被切在任意两个 chunk 之间（`<thi` + `nk>`）。

    feed() 每次返回 (reasoning 增量, content 增量)；流结束时 flush() 吐出扣着没发的
    尾巴。只认开头的 `<think>`：content 一旦以别的字开头，就原样透传到底。
    """

    def __init__(self) -> None:
        self._state = "start"  # start → think → after → content
        self._buf = ""

    def feed(self, text: str) -> tuple[str, str]:
        if not text:
            return "", ""
        if self._state == "content":
            return "", text
        self._buf += text
        if self._state == "start":
            head = self._buf.lstrip()
            if not head or (len(head) < len(_THINK_OPEN) and _THINK_OPEN.startswith(head)):
                return "", ""  # 还看不出来，先扣着
            if not head.startswith(_THINK_OPEN):
                out, self._buf, self._state = self._buf, "", "content"
                return "", out
            self._buf, self._state = head[len(_THINK_OPEN):], "think"
        if self._state == "think":
            end = self._buf.find(_THINK_CLOSE)
            if end < 0:
                keep = _partial_suffix(self._buf, _THINK_CLOSE)
                out = self._buf[: len(self._buf) - keep]
                self._buf = self._buf[len(self._buf) - keep:]
                return out, ""
            think, rest = self._buf[:end], self._buf[end + len(_THINK_CLOSE):]
            self._buf, self._state = rest, "after"
            content = self._after()
            return think, content
        return "", self._after()  # after

    def _after(self) -> str:
        # 闭标签后面那段换行不算答案；吃掉前导空白，见到第一个字就转透传。
        rest = self._buf.lstrip()
        self._buf = ""
        if rest:
            self._state = "content"
        return rest

    def flush(self) -> tuple[str, str]:
        buf, self._buf = self._buf, ""
        state, self._state = self._state, "content"
        if state == "think":
            return buf, ""  # 没收尾的思考块：按思考算，不进答案
        if state == "after":
            return "", buf.lstrip()
        return "", buf


def _partial_suffix(s: str, tag: str) -> int:
    """s 的结尾有多长是 tag 的前缀（要扣着等下一个 chunk）。"""
    for n in range(min(len(tag) - 1, len(s)), 0, -1):
        if s.endswith(tag[:n]):
            return n
    return 0
