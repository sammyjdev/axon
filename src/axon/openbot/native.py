"""The literal list of an agent's OpenBot memories, read from its transcripts (Fase 4,
crit 22). No database, no model, no rewrite of a text.

A transcript is a JSONL file of turns. OpenBot puts the essential memories in the prompt
in an `<openbot_saved_memories>` block: an `<agent_memories>` JSON list of
`{"id", "text", "origin"}` and the line "You have N saved memories; ...". The others come
back from `openbot.search_memories` as `{"memories": [{"id", "text", "createdAt", ...}]}`.
The newest file is read: its last block, and the search results after it, merged by id.
The format is internal to OpenBot, with no contract: when the count does not close, the
export is refused (`partial_export`), never guessed.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

BLOCK_OPEN = "<openbot_saved_memories>"
BLOCK_CLOSE = "</openbot_saved_memories>"
_LIST = re.compile(r"<agent_memories\b[^>]*>")
_TOTAL = re.compile(r"You have (\d+) saved memor")
SEARCH_TOOL = "search_memories"


@dataclass(frozen=True)
class NativeMemory:
    id: str
    text: str
    created_at: str | None

    def as_json(self) -> str:
        return json.dumps(
            {"id": self.id, "text": self.text, "created_at": self.created_at},
            ensure_ascii=False)


class PartialExport(Exception):
    """The list read does not hold all N memories, or there is no block."""

    code = "partial_export"

    def __init__(self, found: int, total: int | None) -> None:
        super().__init__("partial_export")
        self.found = found
        self.total = total


@dataclass
class Export:
    memories: list[NativeMemory]
    total: int


def newest_transcript(directory: Path) -> Path | None:
    files = [p for p in directory.glob("*.jsonl") if p.is_file()]
    if not files:
        return None
    return max(files, key=lambda p: (p.stat().st_mtime, p.name))


def _turns(path: Path) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                turn = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(turn, dict):
                yield turn


def _parts(turn: dict[str, Any]) -> list[Any]:
    message = turn.get("message")
    if not isinstance(message, dict):
        return []
    content = message.get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return content if isinstance(content, list) else []


def _texts(content: Any) -> Iterator[str]:
    """The text of a message part or of a tool result's content."""
    if isinstance(content, str):
        yield content
    elif isinstance(content, list):
        for part in content:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                yield part["text"]
            elif isinstance(part, str):
                yield part


def parse_block(text: str) -> tuple[list[NativeMemory], int] | None:
    """(memories, N) of the last `<openbot_saved_memories>` block in `text`, or None."""
    start = text.rfind(BLOCK_OPEN)
    if start < 0:
        return None
    end = text.find(BLOCK_CLOSE, start)
    block = text[start: end if end >= 0 else len(text)]
    total = _TOTAL.search(block)
    if total is None:
        return None
    memories: list[NativeMemory] = []
    opening = _LIST.search(block)
    if opening is not None:
        at = block.find("[", opening.end())
        if at >= 0:
            try:
                items, _ = json.JSONDecoder().raw_decode(block, at)
            except json.JSONDecodeError:
                return None
            for item in items if isinstance(items, list) else []:
                memory = _memory(item, created_key=None)
                if memory is not None:
                    memories.append(memory)
    return memories, int(total.group(1))


def _memory(item: Any, *, created_key: str | None) -> NativeMemory | None:
    if not isinstance(item, dict):
        return None
    memory_id, text = item.get("id"), item.get("text")
    if not isinstance(memory_id, str) or not isinstance(text, str):
        return None
    created = item.get(created_key) if created_key else None
    return NativeMemory(memory_id, text, created if isinstance(created, str) else None)


def _is_search(part: dict[str, Any]) -> bool:
    """A call of `openbot.search_memories`: direct, or through `openbot.tool_call`."""
    name = part.get("name") or ""
    if name.endswith(SEARCH_TOOL):
        return True
    arguments = part.get("input")
    return (name.endswith("tool_call") and isinstance(arguments, dict)
            and str(arguments.get("name", "")).endswith(SEARCH_TOOL))


def _search_results(content: Any) -> list[NativeMemory]:
    found: list[NativeMemory] = []
    for text in _texts(content):
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            continue
        items = payload.get("memories") if isinstance(payload, dict) else None
        for item in items if isinstance(items, list) else []:
            memory = _memory(item, created_key="createdAt")
            if memory is not None:
                found.append(memory)
    return found


def read_export(path: Path) -> Export:
    """The memories of the last block of `path` and of the searches after it."""
    block: tuple[list[NativeMemory], int] | None = None
    searches: list[NativeMemory] = []
    calls: set[str] = set()
    for turn in _turns(path):
        for part in _parts(turn):
            if not isinstance(part, dict):
                continue
            kind = part.get("type")
            if kind == "text" and BLOCK_OPEN in (part.get("text") or ""):
                parsed = parse_block(part["text"])
                if parsed is not None:
                    block, searches, calls = parsed, [], set()
            elif kind == "tool_use" and block is not None and _is_search(part):
                calls.add(str(part.get("id")))
            elif kind == "tool_result" and str(part.get("tool_use_id")) in calls:
                searches.extend(_search_results(part.get("content")))
    if block is None:
        raise PartialExport(0, None)
    listed, total = block
    merged: dict[str, NativeMemory] = {}
    for memory in [*listed, *searches]:
        known = merged.get(memory.id)
        if known is None or (known.created_at is None and memory.created_at is not None):
            merged[memory.id] = memory
    memories = list(merged.values())
    if len(memories) != total:
        raise PartialExport(len(memories), total)
    return Export(memories, total)
