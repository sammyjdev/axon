"""Agent memories between OpenBot and AXON (Fase 4, S5, crit 22-25).

- `axon openbot export-native --transcripts <dir>`: the literal list, JSONL on stdout,
  `exported <n> of <N>` on stderr; exit 4 `partial_export` when it does not close.
- `axon import openbot-memories --agent <a> <file>`: one decision per memory in
  `openbot-<a>`, origin `import-openbot`; `--check --terms` writes nothing.
- `axon export openbot-memories ...` (a doc type of `axon export`): the way back, to a
  0600 file.
- `axon pilot r11 --project <p>`: numbers only.

Texts go to stdout or to a file, never to stderr; the store's outputs print ids and sha8.
"""

from __future__ import annotations

import asyncio
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import typer

openbot_app = typer.Typer(help="What AXON reads of OpenBot (Fase 4)")
import_app = typer.Typer(help="Import items from another tool (Fase 4)")
pilot_app = typer.Typer(help="Counts of the memory pilot (Fase 4)")


@openbot_app.command("export-native")
def export_native(
    transcripts: str = typer.Option(..., "--transcripts", help="The agent's transcript folder"),
) -> None:
    """Write the agent's memories, read literally from its newest transcript, as JSONL
    `{"id", "text", "created_at"}` to stdout. Exit 4 `partial_export` with nothing on
    stdout when fewer than the N of "You have N saved memories" are found."""
    from axon.openbot import native

    path = native.newest_transcript(Path(transcripts))
    try:
        if path is None:
            raise native.PartialExport(0, None)
        export = native.read_export(path)
    except native.PartialExport as partial:
        total = "?" if partial.total is None else partial.total
        typer.echo(f"partial_export: exported {partial.found} of {total}", err=True)
        raise typer.Exit(4) from None
    for memory in export.memories:
        typer.echo(memory.as_json())
    typer.echo(f"exported {len(export.memories)} of {export.total}", err=True)


def _created(value: object) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("created_at")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _items(path: Path) -> list[tuple[int, dict | None]]:
    """(line number, item or None when the line is not a memory) per non-blank line."""
    out: list[tuple[int, dict | None]] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            out.append((number, None))
            continue
        ok = (isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"]
              and isinstance(item.get("text"), str))
        out.append((number, item if ok else None))
    return out


@import_app.command("openbot-memories")
def import_openbot_memories(
    file: str = typer.Argument(..., help="JSONL of export-native"),
    agent: str = typer.Option(..., "--agent", help="The agent whose memories these are"),
    exclude_id: list[str] = typer.Option(  # noqa: B008 - typer's way
        [], "--exclude-id", help="Leave this memory out (repeatable)"),
    check: bool = typer.Option(False, "--check", help="Print for the triage; write nothing"),
    terms: list[str] = typer.Option(  # noqa: B008
        [], "--terms", help="With --check: a file of terms to flag (repeatable)"),
) -> None:
    """Import an agent's OpenBot memories as decisions of `openbot-<agent>`, origin
    `import-openbot` (run with AXON_AGENT=import-openbot). A memory already imported is
    skipped, and one with a secret of a known shape is refused (`secret_detected`). With
    --check nothing is written: each item's id, sha8 and text is printed, or the code
    `secret_detected` in place of the text, and `MATCH <id> <term>` for each term it
    holds."""
    from axon.openbot.rules import load_terms, matching_terms, sha8
    from axon.store.memory import IMPORT_ORIGIN, project_of
    from axon.store.secret_filter import has_secret

    if os.environ.get("AXON_AGENT", "").strip() != IMPORT_ORIGIN:
        typer.echo(f"wrong_origin: run with AXON_AGENT={IMPORT_ORIGIN}", err=True)
        raise typer.Exit(1)
    if terms and not check:
        typer.echo("--terms goes with --check", err=True)
        raise typer.Exit(1)
    items = _items(Path(file))
    excluded = set(exclude_id)
    if check:
        words: list[str] = []
        for path in terms:
            words += [t for t in load_terms(Path(path).read_text(encoding="utf-8").splitlines())
                      if t not in words]
        for number, item in items:
            if item is None:
                typer.echo(f"refused line {number}")
                continue
            mark = " (excluded)" if item["id"] in excluded else ""
            if has_secret(item["text"]):  # the code in place of the text, no MATCH line
                typer.echo(f"{item['id']} {sha8(item['text'])}{mark}: secret_detected")
                continue
            typer.echo(f"{item['id']} {sha8(item['text'])}{mark}: {item['text']}")
            for term in matching_terms(item["text"], words):
                typer.echo(f"MATCH {item['id']} {term}")
        typer.echo(f"checked {len(items)}, nothing written")
        return

    project = project_of(agent)
    from axon.store import open_store
    from axon.store.memory import MemoryError as Refused

    async def run() -> tuple[int, int, int]:
        imported = skipped = refused = 0
        async with open_store("default") as opened:
            for number, item in items:
                if item is None:
                    typer.echo(f"refused line {number}")
                    refused += 1
                    continue
                digest = sha8(item["text"])
                if item["id"] in excluded:
                    typer.echo(f"excluded {item['id']} {digest}")
                    skipped += 1
                    continue
                try:
                    created = _created(item.get("created_at"))
                    stored, decision = await opened.memory.import_item(
                        project, item["id"], item["text"], created)
                except (ValueError, Refused) as exc:
                    code = getattr(exc, "code", "bad_created_at")
                    if code == "wrong_origin":
                        raise
                    typer.echo(f"refused {item['id']} {digest} {code}")
                    refused += 1
                    continue
                if stored:
                    typer.echo(f"imported {item['id']} {digest} as {decision}")
                    imported += 1
                else:
                    typer.echo(f"skipped {item['id']} {digest} (already {decision})")
                    skipped += 1
        return imported, skipped, refused

    try:
        imported, skipped, refused = asyncio.run(run())
    except Refused as refusal:
        typer.echo(refusal.code, err=True)
        raise typer.Exit(1) from None
    typer.echo(f"imported {imported}, skipped {skipped}, refused {refused}")


def export_openbot_memories(agent: str | None, origin: str | None, since: str | None,
                            out: str | None) -> None:
    """`axon export openbot-memories`: the decisions of `openbot-<agent>` by `origin` since
    `since`, JSONL to a new 0600 file (crit 24). Exit 3 when the file exists."""
    from axon.openbot.rules import sha8
    from axon.store import open_store
    from axon.store.memory import project_of

    if not (agent and origin and since and out):
        typer.echo("openbot-memories needs --agent, --origin, --since and --out", err=True)
        raise typer.Exit(1)
    try:
        start = _created(since)
    except ValueError:
        typer.echo("--since: an ISO date or time", err=True)
        raise typer.Exit(1) from None
    target = Path(out)
    if target.exists():
        typer.echo(f"{target} exists: nothing written", err=True)
        raise typer.Exit(3)

    async def read() -> list[tuple[str, str, datetime]]:
        async with open_store("default") as opened:
            return await opened.memory.written_since(project_of(agent), origin, start)

    rows = asyncio.run(read())
    try:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        typer.echo(f"{target} exists: nothing written", err=True)
        raise typer.Exit(3) from None
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        for memory_id, text, created in rows:
            handle.write(json.dumps(
                {"id": memory_id, "text": text,
                 "created_at": created.astimezone(UTC).isoformat()},
                ensure_ascii=False) + "\n")
    for memory_id, text, _ in rows:
        typer.echo(f"{memory_id} {sha8(text)}")
    typer.echo(f"exported {len(rows)}")


@pilot_app.command("r11")
def r11(
    project: str = typer.Option(..., "--project", help="e.g. openbot-nora"),
) -> None:
    """JSON with the decisions of PROJECT in this partition and how many are dated status,
    in total, per origin agent and per UTC creation date. No text (crit 25)."""
    from axon.provenance import read_partition
    from axon.store import open_store
    from axon.store.memory import r11_counts

    async def read():
        async with open_store("default") as opened:
            return await opened.memory.all_of(project)

    memories = asyncio.run(read())
    typer.echo(json.dumps(r11_counts(project, read_partition(), memories), sort_keys=True))
