# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""更新说明和更新记录：更新前列出每个版本的说明，更新后提示一次，更新页显示最近三次更新。

说明只有一个来源 CHANGELOG.md：随镜像发布（离线也能看），发版时由
scripts/publish-updates.sh 调用本文件写进签名清单的 ``release_notes``：

    python3 poc/backend/update_notes.py 2.3.0        （JSON 写到标准输出，新的在前）

因此本文件只用标准库，也不依赖 backend 里的其他模块。

更新记录由宿主机写（updater/、deploy/rst-update.sh、deploy.sh），每次更新一行 JSON，在安装目录
``.rst-update/public/history.jsonl``。这个目录只有宿主机能写，容器里是只读挂载。
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Iterable

Entry = dict[str, str]  # version, published_at, notes_zh, notes_en

BEFORE_ZH, BEFORE_EN = "升级前请注意", "Before you upgrade"
_EN_HEADINGS = {BEFORE_EN, "New", "Improvements", "Fixes", "Security", "Upgrade notes"}
#: 到这个版本为止的说明中英文混排，拆开会漏掉共用的命令，所以整段显示。
_LAST_MIXED = (2, 2, 3)

HISTORY_FILE = "history.jsonl"
SHOWN_UPDATES = 3
SHOWN_VERSIONS = 3
MAX_CHANGELOG = 2 << 20
_MAX_HISTORY = 256 << 10
_MAX_NOTES = 64 << 10
_MAX_ENTRIES = 100

_VERSION = re.compile(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}")
_RELEASE = re.compile(r"^## \[?(\d+\.\d+\.\d+)\]?(?:\s*-\s*(\d{4}-\d{2}-\d{2}))?.*$", re.M)
_HEADING = re.compile(r"^###\s+(.+?)\s*$")


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(x) for x in version.split("."))


def _valid(version: Any) -> bool:
    return isinstance(version, str) and _VERSION.fullmatch(version) is not None


def _sections(text: str) -> list[tuple[str, str]]:
    """[(小节标题, 含标题行的原文)]；第一个标题之前的内容标题为空。代码块里的 ### 不算标题。"""
    out: list[tuple[str, list[str]]] = [("", [])]
    fenced = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        m = None if fenced else _HEADING.match(line)
        if m:
            out.append((m.group(1), []))
        out[-1][1].append(line)
    return [(h, "\n".join(ls).strip()) for h, ls in out if "\n".join(ls).strip()]


# ─────────────────────────────── 说明 ───────────────────────────────

def parse_changelog(text: str) -> list[Entry]:
    """CHANGELOG.md 里的每个正式版本，新的在前。"""
    text = text.replace("\r\n", "\n")
    heads = list(_RELEASE.finditer(text))
    out: list[Entry] = []
    for m in heads:
        rest = text[m.end():]
        stop = re.search(r"^(## |\[[^\]]+\]: )", rest, re.M)
        body = (rest[: stop.start()] if stop else rest).strip()
        zh, en = body, ""
        if _key(m.group(1)) > _LAST_MIXED:
            parts = _sections(body)
            zh = "\n\n".join(t for h, t in parts if h not in _EN_HEADINGS)
            en = "\n\n".join(t for h, t in parts if h in _EN_HEADINGS)
        out.append({"version": m.group(1), "published_at": f"{m.group(2)}T00:00:00Z" if m.group(2) else "",
                    "notes_zh": zh, "notes_en": en})
    return sorted(out, key=lambda e: _key(e["version"]), reverse=True)


_bundled: list[Entry] | None = None


def bundled() -> list[Entry]:
    """随本版本发布的说明。镜像里是 /app/CHANGELOG.md，源码目录里在仓库根。"""
    global _bundled
    if _bundled is None:
        here = Path(__file__).resolve().parent
        _bundled = []
        for d in (here.parent, here.parent.parent):
            try:
                _bundled = parse_changelog((d / "CHANGELOG.md").read_text(encoding="utf-8"))
                break
            except OSError:
                continue
    return _bundled


def clean(raw: Any) -> list[Entry]:
    """外来的 release_notes（清单、离线包）里格式正确的条目。"""
    out: list[Entry] = []
    for e in raw[:_MAX_ENTRIES] if isinstance(raw, list) else []:
        if not isinstance(e, dict) or not _valid(e.get("version")):
            continue
        entry = {"version": e["version"]}
        for k in ("published_at", "notes_zh", "notes_en"):
            v = e.get(k)
            entry[k] = v[:_MAX_NOTES] if isinstance(v, str) else ""
        out.append(entry)
    return out


def merge(*sources: Iterable[Entry]) -> list[Entry]:
    """按版本合并，先给的优先；新的在前。"""
    by: dict[str, Entry] = {}
    for src in sources:
        for e in src:
            by.setdefault(e["version"], e)
    return sorted(by.values(), key=lambda e: _key(e["version"]), reverse=True)


def between(entries: list[Entry], after: str, upto: str) -> list[Entry]:
    """after < 版本 <= upto。"""
    if not _valid(after) or not _valid(upto):
        return []
    return [e for e in entries if _key(after) < _key(e["version"]) <= _key(upto)]


def view(entries: list[Entry], lang: str) -> dict[str, Any]:
    """给界面：before = 各版本的「升级前请注意」，versions = 其余内容。没有这种语言就用另一种。"""
    before, versions = [], []
    for e in entries:
        zh, en = e["notes_zh"], e["notes_en"]
        parts = _sections((en or zh) if lang == "en" else (zh or en))
        warn = [t.split("\n", 1)[1].strip() for h, t in parts if h in (BEFORE_ZH, BEFORE_EN) and "\n" in t]
        if warn:
            before.append({"version": e["version"], "notes": "\n\n".join(warn)})
        versions.append({"version": e["version"], "published_at": e["published_at"],
                         "notes": "\n\n".join(t for h, t in parts if h not in (BEFORE_ZH, BEFORE_EN))})
    return {"before": before, "versions": versions}


# ─────────────────────────────── 更新记录 ───────────────────────────────

_STATES = {"succeeded", "failed", "rolled_back", "rollback_failed", "interrupted"}
_SOURCES = {"online", "offline", "installer", "cli"}


def history() -> list[dict[str, str]]:
    """宿主机写的更新记录，新的在前；坏行跳过。"""
    p = Path(os.environ.get("RST_ZABBIX_HISTORY_DIR") or "/var/lib/rst-zabbix/history") / HISTORY_FILE
    try:
        with p.open("rb") as f:
            f.seek(max(0, p.stat().st_size - _MAX_HISTORY))
            lines = f.read(_MAX_HISTORY).splitlines()
    except OSError:
        return []
    out: list[dict[str, str]] = []
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not isinstance(r, dict) or r.get("state") not in _STATES or r.get("source") not in _SOURCES:
            continue
        rec = {k: r[k][:2000] if isinstance(r.get(k), str) else "" for k in
               ("id", "source", "from", "to", "state", "by", "started_at", "finished_at", "error", "running")}
        if rec["id"] and _valid(rec["from"]) and _valid(rec["to"]):
            out.append(rec)
    return out[::-1]


def main() -> int:
    if len(sys.argv) != 2 or not _valid(sys.argv[1].removeprefix("v")):
        print("usage: update_notes.py <version, e.g. 2.3.0>", file=sys.stderr)
        return 2
    version = sys.argv[1].removeprefix("v")
    entries = [e for e in bundled() if _key(e["version"]) <= _key(version)]
    if not entries or entries[0]["version"] != version:
        print(f"CHANGELOG.md has no '## [{version}]' section", file=sys.stderr)
        return 1
    if not entries[0]["notes_zh"] or not entries[0]["notes_en"]:
        print(f"CHANGELOG.md {version} needs both Chinese and English notes", file=sys.stderr)
        return 1
    if (f"### {BEFORE_ZH}" in entries[0]["notes_zh"]) != (f"### {BEFORE_EN}" in entries[0]["notes_en"]):
        print(f"CHANGELOG.md {version}: '{BEFORE_ZH}' and '{BEFORE_EN}' must both be there or both be missing", file=sys.stderr)
        return 1
    sys.stdout.reconfigure(encoding="utf-8")  # Windows 控制台默认 GBK
    json.dump(entries, sys.stdout, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
