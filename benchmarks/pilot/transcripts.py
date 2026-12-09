"""The pilot agent's turns, read from its transcripts (Fase 4, crit 32). Pure: no database,
no model. Texts are read to decide numbers and never leave this module's callers.

A transcript is JSONL. A turn starts at a user message that is not only tool results, and
holds the assistant's tool calls, their results and the final reply. AXON tools are the
`axon_*` tools of an MCP server whose name holds `axon`; native memory tools are OpenBot's
`search_memories`, `remember` and `forget_memory`, direct or through `tool_call`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from axon.openbot import native
from axon.validity.facts import fold

AXON_TOOLS = ("axon_recall", "axon_remember", "axon_forget", "axon_health")
NATIVE_SEARCH = "search_memories"
NATIVE_WRITES = ("remember",)
NATIVE_TOOLS = ("search_memories", "remember", "forget_memory")
_RECALL_LINE = re.compile(r"^- (dec-\d+) \(\d{4}-\d{2}-\d{2}\): (.*)$")


def parse_ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


@dataclass
class Call:
    tool: str  # `axon_recall`, `search_memories`, ...
    kind: str  # `axon` or `native`
    use_id: str
    at: datetime
    result_at: datetime | None = None
    error: bool = False
    items: list[tuple[str, str]] = field(default_factory=list)  # (id, text) returned

    @property
    def latency_ms(self) -> float | None:
        if self.result_at is None:
            return None
        return (self.result_at - self.at).total_seconds() * 1000


@dataclass
class Turn:
    start: datetime
    reply: str = ""
    reply_at: datetime | None = None
    calls: list[Call] = field(default_factory=list)
    memory_block: tuple[list[native.NativeMemory], int] | None = None


def tool_of(name: str, arguments: Any) -> tuple[str, str] | None:
    """(tool, kind) of a tool name, or None when it is no memory tool."""
    for tool in AXON_TOOLS:
        if name.endswith(f"__{tool}") and "axon" in name[: -len(tool)]:
            return tool, "axon"
    target = name
    if name.endswith("tool_call") and isinstance(arguments, dict):
        target = str(arguments.get("name", ""))
    for tool in NATIVE_TOOLS:
        if target.endswith(f"__{tool}") or target.endswith(f".{tool}") or target == tool:
            return tool, "native"
    return None


def _lines(path: Path) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict) and isinstance(row.get("message"), dict):
                yield row


def _content(row: dict[str, Any]) -> list[Any]:
    content = row["message"].get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return content if isinstance(content, list) else []


def _result_items(tool: str, content: Any) -> list[tuple[str, str]]:
    texts = list(native._texts(content))  # noqa: SLF001 - the same reading of a result
    items: list[tuple[str, str]] = []
    if tool == "axon_recall":
        for text in texts:
            for line in text.splitlines():
                found = _RECALL_LINE.match(line.strip())
                if found:
                    items.append((found.group(1), found.group(2)))
    elif tool == NATIVE_SEARCH:
        items = [(m.id, m.text) for m in native._search_results(content)]  # noqa: SLF001
    return items


def read_turns(paths: Iterable[Path]) -> list[Turn]:
    """Every turn of the transcripts, oldest first."""
    turns: list[Turn] = []
    pending: dict[str, Call] = {}
    for path in sorted(paths):
        current: Turn | None = None
        for row in _lines(path):
            stamp = row.get("timestamp")
            if not isinstance(stamp, str):
                continue
            at = parse_ts(stamp)
            role = row["message"].get("role")
            parts = _content(row)
            if role == "user":
                results = [p for p in parts if isinstance(p, dict)
                           and p.get("type") == "tool_result"]
                for part in results:
                    call = pending.pop(str(part.get("tool_use_id")), None)
                    if call is not None:
                        call.result_at = at
                        call.error = bool(part.get("is_error"))
                        call.items = _result_items(call.tool, part.get("content"))
                if len(results) < len(parts):
                    current = Turn(start=at)
                    turns.append(current)
                    for part in parts:
                        text = part.get("text") if isinstance(part, dict) else None
                        if text and native.BLOCK_OPEN in text:
                            current.memory_block = native.parse_block(text)
            elif role == "assistant" and current is not None:
                for part in parts:
                    if not isinstance(part, dict):
                        continue
                    if part.get("type") == "tool_use":
                        found = tool_of(str(part.get("name", "")), part.get("input"))
                        if found:
                            call = Call(found[0], found[1], str(part.get("id")), at)
                            current.calls.append(call)
                            pending[call.use_id] = call
                    elif part.get("type") == "text" and part.get("text"):
                        current.reply = part["text"]
                        current.reply_at = at
    return sorted(turns, key=lambda t: t.start)


# --- "used" (crit 32) -------------------------------------------------------------------

_WORD = re.compile(r"[a-z0-9]+")


def _words(text: str) -> list[str]:
    return _WORD.findall(fold(text))


def is_used(item_id: str, item_text: str, reply: str) -> bool:
    """The reply names the item's id, or holds a run of min(5, its word count) of its
    consecutive folded words, or holds at least 60% of its distinct folded words of 4+
    letters (with at least 3 such words)."""
    if not reply:
        return False
    if item_id and item_id in reply:
        return True
    item, said = _words(item_text), _words(reply)
    if not item:
        return False
    size = min(5, len(item))
    spoken = " " + " ".join(said) + " "
    for at in range(len(item) - size + 1):
        if " " + " ".join(item[at: at + size]) + " " in spoken:
            return True
    long_words = {w for w in item if len(w) >= 4}
    if len(long_words) >= 3:
        return len(long_words & set(said)) / len(long_words) >= 0.6
    return False
