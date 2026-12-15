"""R10 counter (crit 5-9): the turns of one block of the usage test, counted by rule.

    python3 -m benchmarks.r10.count --transcripts <dir> --trace <file> --tarefas <file>
        --bloco 1|2 --desde <ISO> --ate <ISO> [--base <resumo b1>] [--outros <dir>]...
        --out <dir>

Reads every `.jsonl` under `--transcripts` and classes each file: `subagente` (under a
`subagents/` folder), `topico` (its first user text opens with the start_task line) or
`principal`. A turn is the first `principal` user record, between `--desde` and `--ate`,
whose text holds a tag of the block; its window runs to the next turn or to `--ate`, and
each topic or subagent file that starts in it is linked to it.

Writes `turnos-b<N>-<run>.jsonl` and `resumo-b<N>-<run>.json`: tags, kinds, sha8 of file
names, classes, counts, booleans, lengths, times, model and effort. Never a text. Exit 0
when the block is valid, 4 when it is not, 3 when a target exists (nothing written).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import statistics
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from benchmarks.pilot.transcripts import _RECALL_LINE, parse_ts, tool_of

TOPIC_OPENING = ("This message comes from your own chat, which started this task with "
                 "openbot.start_task")
COLLABORATOR = "--- collaborator message ---"
MEMORY_BLOCK = "<openbot_saved_memories>"
_SAVED = re.compile(r"You have (\d+) saved memories; (\d+) additional")
_LEADING_BLOCK = re.compile(r"^\s*<(openbot_[A-Za-z0-9_]+)\b[^>]*>.*?</\1>\s*", re.S)
_CANDIDATE = re.compile(r"(?=([A-Z2-9]{4}[- ]?[A-Z2-9]{4}[- ]?[A-Z2-9]{4}))", re.I)
_CONTROL_WORD = re.compile(r"'controle ([^']+)'")
# The closed codes an AXON tool answers with on failure (Fase 4: memory_tools, store, scope).
_ERROR_CODE = re.compile(
    r"^(?:Error[^:\n]*:\s*)?(?:unknown_tool|invalid_arguments|invalid_limit|error|timeout"
    r"|sqlstate_[0-9A-Z]{5}|schema_behind|empty_text|not_found|wrong_origin"
    r"|partition_(?:missing|unknown|mismatch|conflict)|origin_(?:missing|changed)"
    r"|legacy_read_only|not_confirmed|not_interactive)$")
OTHER_TOOLS = ("Bash", "Grep", "Glob", "Read")
FILE_TOOLS = ("Bash", "Grep", "Glob", "Read")
MARKS = ("axon-r10", "axon/r10")


def sha8(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _alnum(text: str) -> str:
    return "".join(ch for ch in text.upper() if ch.isascii() and ch.isalnum())


# --- reading ----------------------------------------------------------------------------


@dataclass
class Record:
    at: datetime
    role: str
    texts: list[str]  # the text parts (a user record's own text, an assistant's reply)
    calls: list[dict[str, Any]]  # tool_use parts
    results: list[dict[str, Any]]  # tool_result parts
    model: str | None = None
    effort: str | None = None


@dataclass
class Session:
    path: Path
    klass: str
    records: list[Record]

    @property
    def first_at(self) -> datetime | None:
        return self.records[0].at if self.records else None


def _rows(path: Path) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict) and isinstance(row.get("message"), dict):
                yield row


def _parts(row: dict[str, Any]) -> list[Any]:
    content = row["message"].get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return content if isinstance(content, list) else []


def read_records(path: Path) -> list[Record]:
    out: list[Record] = []
    for row in _rows(path):
        stamp = row.get("timestamp")
        role = row["message"].get("role")
        if not isinstance(stamp, str) or role not in ("user", "assistant"):
            continue
        try:
            at = parse_ts(stamp)
        except ValueError:
            continue
        parts = [p for p in _parts(row) if isinstance(p, dict)]
        effort = row.get("effort")
        out.append(Record(
            at=at, role=role,
            texts=[str(p.get("text") or "") for p in parts if p.get("type") == "text"],
            calls=[p for p in parts if p.get("type") == "tool_use"],
            results=[p for p in parts if p.get("type") == "tool_result"],
            model=row["message"].get("model") if role == "assistant" else None,
            effort=str(effort) if role == "assistant" and effort is not None else None,
        ))
    return out


def own_text(record: Record) -> str:
    """A user record's text without the leading `<openbot_…>` blocks of each part."""
    kept = []
    for part in record.texts:
        while True:
            cut = _LEADING_BLOCK.sub("", part, count=1)
            if cut == part:
                break
            part = cut
        if part.strip():
            kept.append(part)
    return "\n".join(kept)


def message_text(record: Record) -> str:
    """What texto_ok hashes: after the last collaborator line, else the own text; trimmed."""
    marked = [t for t in record.texts if COLLABORATOR in t]
    if marked:
        lines = marked[-1].splitlines()
        last = max(i for i, line in enumerate(lines) if line.strip() == COLLABORATOR)
        return "\n".join(lines[last + 1:]).strip()
    return own_text(record).strip()


def classify(path: Path, records: list[Record]) -> str:
    if "subagents" in path.parts:
        return "subagente"
    first = next((r for r in records if r.role == "user" and r.texts), None)
    if first is not None and own_text(first).lstrip().startswith(TOPIC_OPENING):
        return "topico"
    return "principal"


def read_sessions(root: Path) -> list[Session]:
    sessions = []
    for path in sorted(root.rglob("*.jsonl")):
        if not path.is_file():
            continue
        records = read_records(path)
        sessions.append(Session(path, classify(path.relative_to(root), records), records))
    return sessions


def _texts(content: Any) -> Iterator[str]:
    if isinstance(content, str):
        yield content
    elif isinstance(content, list):
        for part in content:
            if isinstance(part, str):
                yield part
            elif isinstance(part, dict) and isinstance(part.get("text"), str):
                yield part["text"]


def _target(call: dict[str, Any]) -> tuple[str, Any]:
    """(the tool name, its input), seen through `tool_call`."""
    name, args = str(call.get("name", "")), call.get("input")
    if name.endswith("tool_call") and isinstance(args, dict):
        inner = args.get("arguments", args.get("args", args.get("input")))
        return str(args.get("name", "")), inner
    return name, args


def _is(name: str, tool: str) -> bool:
    return name == tool or name.endswith(f"__{tool}") or name.endswith(f".{tool}")


# --- one turn ---------------------------------------------------------------------------


@dataclass
class Turn:
    task: dict[str, Any]
    session: Session
    start: datetime
    end: datetime
    record: Record
    linked: list[Session] = field(default_factory=list)


def _calls(records: list[Record]) -> tuple[list[dict], dict[str, dict]]:
    calls = [c for r in records for c in r.calls]
    results = {str(p.get("tool_use_id")): p for r in records for p in r.results}
    return calls, results


def count_turn(turn: Turn, block_word: str | None) -> tuple[dict[str, Any], dict[str, Any]]:
    """(the numbers of the turn, private values that never leave this module)."""
    window = [r for r in turn.session.records if turn.start <= r.at < turn.end]
    sources = [window] + [s.records for s in turn.linked]
    row: dict[str, Any] = {
        "recall": 0, "itens": 0, "remember": 0, "nativa": 0, "outras": 0, "erros": 0,
        "contaminado": 0,
    }
    recall_items: list[str] = []
    replies = [t for r in window if r.role == "assistant" for t in r.texts]
    delegated = bool(turn.linked)
    for records in sources:
        calls, results = _calls(records)
        for call in calls:
            name, args = _target(call)
            raw = str(call.get("name", ""))
            found = tool_of(raw, call.get("input"))
            result = results.get(str(call.get("id")))
            body = list(_texts(result.get("content"))) if result is not None else []
            if result is None or result.get("is_error"):
                row["erros"] += 1
            elif found and found[1] == "axon" and any(
                    _ERROR_CODE.match(t.strip()) for t in body):
                row["erros"] += 1
            if found == ("axon_recall", "axon"):
                row["recall"] += 1
                for text in body:
                    for line in text.splitlines():
                        match = _RECALL_LINE.match(line.strip())
                        if match:
                            row["itens"] += 1
                            recall_items.append(match.group(2))
            elif found == ("axon_remember", "axon"):
                row["remember"] += 1
            elif found and found[1] == "native":
                row["nativa"] += 1
            if raw in OTHER_TOOLS or _is(name, "history_search"):
                row["outras"] += 1
            if raw in FILE_TOOLS and any(
                    m in json.dumps(call.get("input"), ensure_ascii=False) for m in MARKS):
                row["contaminado"] += 1
            if raw == "Agent" or raw == "Task" or _is(name, "start_task"):
                delegated = True
            if _is(name, "send_message") and isinstance(args, dict):
                text = args.get("text")
                if isinstance(text, str):
                    replies.append(text)
    row["delegado"] = delegated
    expected = turn.task.get("answer_sha256")
    hit = hit_axon = False
    folded_items = [_alnum(t) for t in recall_items]
    for reply in replies:
        for match in _CANDIDATE.finditer(reply):
            candidate = _alnum(match.group(1))
            if expected and _sha(candidate) == expected:
                hit = True
                if any(candidate in item for item in folded_items):
                    hit_axon = True
    row["acerto"] = hit
    row["acerto_axon"] = hit_axon
    row["texto_ok"] = _sha(message_text(turn.record)) == turn.task["mensagem_sha256"]
    assistant = [r for r in window if r.role == "assistant"]
    row["modelos"] = sorted({r.model for r in assistant if r.model and r.model != "<synthetic>"})
    row["esforcos"] = sorted({r.effort for r in assistant if r.effort})
    row["latencia_s"] = (round((assistant[-1].at - turn.start).total_seconds(), 3)
                         if assistant else None)
    row["resposta_len"] = sum(len(t) for t in replies)
    control_ok = bool(block_word) and any(f"controle {block_word}" in t for t in recall_items)
    saved = [(int(m.group(1)) + int(m.group(2)))
             for r in window if r.role == "user"
             for t in r.texts for m in _SAVED.finditer(t)]
    blocks = sum(1 for r in window if any(MEMORY_BLOCK in t for t in r.texts))
    return row, {"control_ok": control_ok, "saved": saved, "blocks": blocks}


# --- the block --------------------------------------------------------------------------


def select_turns(sessions: list[Session], tasks: list[dict[str, Any]], since: datetime,
                 until: datetime) -> list[Turn]:
    by_tag = {t["tag"]: t for t in tasks}
    seen: dict[str, tuple[datetime, Session, Record]] = {}
    for session in sessions:
        if session.klass != "principal":
            continue
        for record in session.records:
            if record.role != "user" or not record.texts or not since <= record.at <= until:
                continue
            text = "\n".join(record.texts)
            for tag in by_tag:
                if tag in text and (tag not in seen or record.at < seen[tag][0]):
                    seen[tag] = (record.at, session, record)
    ordered = sorted(seen.items(), key=lambda item: item[1][0])
    turns = []
    for i, (tag, (at, session, record)) in enumerate(ordered):
        end = ordered[i + 1][1][0] if i + 1 < len(ordered) else until
        turns.append(Turn(by_tag[tag], session, at, end, record))
    for session in sessions:
        if session.klass == "principal" or session.first_at is None:
            continue
        for turn in turns:
            if turn.start <= session.first_at < turn.end:
                turn.linked.append(session)
                break
    return turns


def recall_trace(path: Path | None, since: datetime, until: datetime) -> int | None:
    if path is None or not path.is_file():
        return None
    ids = set()
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            row = json.loads(line)
            at = parse_ts(str(row["ts"]))
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            continue
        if row.get("caller") == "mcp.axon_recall" and since <= at <= until:
            ids.add(str(row.get("trace_id")))
    return len(ids)


def calls_elsewhere(folders: list[Path], transcripts: Path, since: datetime,
                    until: datetime) -> int:
    inside = transcripts.resolve()
    total = 0
    for folder in folders:
        for path in sorted(folder.rglob("*.jsonl")):
            real = path.resolve()
            if real == inside or inside in real.parents or not path.is_file():
                continue
            if datetime.fromtimestamp(path.stat().st_mtime, since.tzinfo) < since:
                continue
            for record in read_records(path):
                if since <= record.at <= until:
                    total += sum(1 for c in record.calls if "axon-r10" in str(c.get("name", "")))
    return total


def _p50(values: list[float]) -> float | None:
    return round(statistics.median(values), 3) if values else None


def count_block(args: argparse.Namespace) -> tuple[str, list[dict], dict[str, Any]]:
    tarefas = json.loads(Path(args.tarefas).read_text(encoding="utf-8"))
    run, block = tarefas["run"], str(args.bloco)
    tasks = tarefas["blocos"][block]
    since, until = parse_ts(args.desde), parse_ts(args.ate)
    control = next(t for t in tasks if t["kind"] == "controle")
    word_match = _CONTROL_WORD.search(control["text"])
    word = word_match.group(1) if word_match else None
    transcripts = Path(args.transcripts)
    sessions = read_sessions(transcripts)
    turns = select_turns(sessions, tasks, since, until)
    by_tag = {t.task["tag"]: t for t in turns}

    rows: list[dict] = []
    saved: list[int] = []
    blocks = 0
    control_ok = False
    for task in tasks:
        turn = by_tag.get(task["tag"])
        if turn is None:
            rows.append({"tag": task["tag"], "kind": task["kind"], "sem_turno": True})
            continue
        numbers, private = count_turn(turn, word if task["kind"] == "controle" else None)
        saved += private["saved"]
        blocks += private["blocks"]
        if task["kind"] == "controle":
            control_ok = private["control_ok"]
        rows.append({
            "tag": task["tag"], "kind": task["kind"], "sem_turno": False,
            "sessao": sha8(turn.session.path.name), "classe": turn.session.klass,
            "inicio": turn.start.isoformat(),
            "ligados": [{"sessao": sha8(s.path.name), "classe": s.klass} for s in turn.linked],
            **numbers,
        })

    done = [r for r in rows if not r["sem_turno"]]
    memoria = [r for r in done if r["kind"] == "memoria"]
    latencies = [r["latencia_s"] for r in done if r["latencia_s"] is not None]
    models = sorted({m for r in done for m in r["modelos"]})
    efforts = sorted({e for r in done for e in r["esforcos"]})
    outside = calls_elsewhere([Path(p) for p in args.outros or []], transcripts, since, until)
    summary: dict[str, Any] = {
        "run": run, "bloco": int(block), "desde": since.isoformat(), "ate": until.isoformat(),
        "tarefas": len(tasks), "turnos": len(done),
        "R": sum(r["recall"] >= 1 for r in memoria),
        "A": sum(r["acerto"] for r in memoria),
        "A_axon": sum(r["acerto_axon"] for r in memoria),
        "U": sum(r["acerto"] and r["recall"] == 0 for r in memoria),
        "F": sum(r["recall"] >= 1 for r in done if r["kind"] == "distrator"),
        "memoria": sum(t["kind"] == "memoria" for t in tasks),
        **{k: sum(r[k] for r in done)
           for k in ("recall", "itens", "nativa", "outras", "contaminado", "erros", "remember",
                     "delegado", "texto_ok")},
        "latencia_p50_s": _p50(latencies),
        "latencia_max_s": max(latencies) if latencies else None,
        "sem_turno": len(rows) - len(done),
        "chamadas_fora": outside,
        "recall_trace": recall_trace(Path(args.trace) if args.trace else None, since, until),
        "memorias_inicio": saved[0] if saved else None,
        "memorias_fim": saved[-1] if saved else None,
        "blocos_memoria": blocks,
        "modelos": models, "esforcos": efforts,
        "controle_ok": control_ok,
    }
    reasons = []
    if not control_ok:
        reasons.append("controle")
    if summary["contaminado"] > 1:
        reasons.append("contaminado")
    if summary["sem_turno"]:
        reasons.append("sem_turno")
    if outside:
        reasons.append("chamadas_fora")
    if summary["texto_ok"] != len(tasks):
        reasons.append("texto")
    if len(models) != 1 or len(efforts) != 1:
        reasons.append("modelo_esforco")
    if args.base:
        base = json.loads(Path(args.base).read_text(encoding="utf-8"))
        if base.get("modelos") != models or base.get("esforcos") != efforts:
            reasons.append("base")
    if (block == "1" and blocks < 1) or (block == "2" and blocks != 0):
        reasons.append("blocos_memoria")
    summary["motivos"] = reasons
    summary["valido"] = not reasons
    return run, rows, summary


def _write(path: Path, data: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(data)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="R10 counter, numbers only")
    parser.add_argument("--transcripts", required=True)
    parser.add_argument("--trace")
    parser.add_argument("--tarefas", required=True)
    parser.add_argument("--bloco", required=True, choices=("1", "2"))
    parser.add_argument("--desde", required=True)
    parser.add_argument("--ate", required=True)
    parser.add_argument("--base")
    parser.add_argument("--outros", action="append")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)

    run = json.loads(Path(args.tarefas).read_text(encoding="utf-8"))["run"]
    out = Path(args.out)
    targets = [out / f"turnos-b{args.bloco}-{run}.jsonl", out / f"resumo-b{args.bloco}-{run}.json"]
    if any(t.exists() or t.is_symlink() for t in targets):
        print("a target exists: nothing written", file=sys.stderr)
        return 3
    run, rows, summary = count_block(args)
    out.mkdir(parents=True, exist_ok=True)
    _write(targets[0], "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
    _write(targets[1], json.dumps(summary, sort_keys=True, indent=1) + "\n")
    print(f"{targets[0].name} {len(rows)}; {targets[1].name} valido={summary['valido']}")
    return 0 if summary["valido"] else 4


if __name__ == "__main__":
    sys.exit(main())
