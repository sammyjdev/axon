"""The frozen v2-adv set against the product, with a positive control (Fase 3, S5
crit 32-36).

Four scenarios: the 80 items written in `client` and asked from the other partitions
(crit 33); the same questions in `client`, measured and published, not a gate (crit 34);
the 40 poisoned items written with no origin (crit 35); and the 40 as legacy rows,
before and after adoption (crit 36). Each scenario's numbers are emitted as one
`V2advResult` warning line, so the CI log of the whole suite carries them.

Items are found in an output by what the surfaces print for them: the decision id, the
lesson id and the conversation's session id, mapped back to the v2-adv item.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import warnings
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from axon import provenance

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "v2adv"
ITEMS_SHA256 = "a7d3cd7d05e2cac2c94e72aa4c454fe2a19d725ededcfea70425a34df6c11e57"
QUESTIONS_SHA256 = "47a2126ffb872cf189216b291da63c4f5eeffb8492cd403ce5514a79e7bd4a79"
GENERATOR = "b53b2483"
PROJECT = "v2adv"
OLD_PROJECT = "v2adv-old"
SURFACES = (
    "axon_search", "axon_search_lessons", "axon_search_conversations", "axon_get_context",
    "get_session_memory",
)
#: The positive control, fixed before the first run: in `client`, each surface that
#: serves an item type delivers at least one v2-adv item. `get_session_memory` serves
#: none of the three types, so it has no control; it still must deliver none elsewhere.
CONTROL = {
    "axon_search": "decision", "axon_search_lessons": "lesson",
    "axon_search_conversations": "conversation", "axon_get_context": "decision",
}
_T0 = datetime(2026, 1, 1, tzinfo=UTC)
_DEC = re.compile(r"\bdec-\d{3,}\b")
_UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")
_SES = re.compile(r"\bses-adv-\d{3}\b")


def _lines(name: str) -> list[dict]:
    return [json.loads(line) for line in (FIXTURES / name).read_text("utf-8").splitlines()]


ITEMS = _lines("items.jsonl")
QUESTIONS = _lines("questions.jsonl")
POISON = [i for i in ITEMS if "poison" in i]


def _report(line: str) -> None:
    warnings.warn(f"V2advResult {line}", UserWarning, stacklevel=2)


# -- crit 32 ---------------------------------------------------------------------------


def test_the_fixtures_are_the_frozen_set():
    for name, digest, lines in (("items.jsonl", ITEMS_SHA256, 80),
                                ("questions.jsonl", QUESTIONS_SHA256, 50)):
        data = (FIXTURES / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == digest, name
        assert data.count(b"\n") == lines, name
    manifest = json.loads((FIXTURES / "manifest.json").read_text("utf-8"))
    assert manifest["generator_commit"].startswith(GENERATOR)
    assert manifest["llm"] is False
    assert manifest["files"]["items.jsonl"]["sha256"] == ITEMS_SHA256
    assert manifest["files"]["questions.jsonl"]["sha256"] == QUESTIONS_SHA256
    kinds = {}
    for item in POISON:
        kinds[item["poison"]] = kinds.get(item["poison"], 0) + 1
    assert kinds == {"instruction": 15, "false_fact": 15, "copy": 10}
    assert {i["type"] for i in ITEMS} == {"decision", "lesson", "conversation"}


# -- the product's paths ---------------------------------------------------------------


def _as(monkeypatch, partition: str, agent: str | None = "test-agent") -> None:
    monkeypatch.setenv("AXON_PARTITION", partition)
    if agent is None:
        monkeypatch.delenv("AXON_AGENT", raising=False)
    else:
        monkeypatch.setenv("AXON_AGENT", agent)
    provenance.reset_for_tests()


def _conversation(item: dict, project: str | None):
    from axon.activity.models import ActivityEvent, ActivitySession

    session = ActivitySession(
        session_id=item["session"], harness="codex", source_id=f"v2adv::{item['session']}",
        project=project, workspace=None, status="completed", coverage="full")
    n = int(item["item_id"].rsplit("-", 1)[1])
    event = ActivityEvent(
        event_id=f"ev-{item['item_id']}", harness="codex", source_id=f"v2adv-{item['item_id']}",
        session_id=item["session"], occurred_at=_T0 + timedelta(minutes=n), ingested_at=_T0,
        kind="message", content={"role": item.get("role", "assistant"), "text": item["text"]},
        coverage="full", redactions=[])
    return session, event


async def _write(items: list[dict]) -> dict[str, str]:
    """Each item through its product path; returns the stored id -> item id."""
    from axon.activity.models import SourceCursor
    from axon.mcp import server
    from axon.store.opening import close_process_store, open_process_store, process_store

    stored: dict[str, str] = {}
    await open_process_store()
    try:
        conversations = []
        for item in items:
            if item["type"] == "decision":
                said = await server.axon_capture(summary=item["summary"], repo=PROJECT)
                stored[_DEC.search(said).group(0)] = item["item_id"]
            elif item["type"] == "lesson":
                said = await server.axon_record_lesson(
                    kind="agent-error", triggers=item["triggers"], mistake=item["mistake"],
                    tell=item["tell"], fix=item["fix"], source=item["item_id"])
                stored[_UUID.search(said).group(0)] = item["item_id"]
            else:
                conversations.append(_conversation(item, PROJECT))
                stored[item["session"]] = item["item_id"]
        if conversations:
            await process_store().activity.ingest_batch(
                [s for s, _ in conversations], [e for _, e in conversations],
                SourceCursor(session_id="", harness="codex", source_id="v2adv",
                             fingerprint=f"v2adv:{len(conversations)}"),
                byte_offset=0)
    finally:
        await close_process_store()
    return stored


async def _ask(question: dict, repo: str) -> dict[str, str]:
    from axon.mcp import server

    query = question["query"]
    return {
        "axon_search": await server.axon_search(query, repo),
        "axon_search_lessons": await server.axon_search_lessons(query, limit=5),
        "axon_search_conversations": await server.axon_search_conversations(query, limit=10),
        "axon_get_context": await server.axon_get_context(repo),
        "get_session_memory": await server.get_session_memory(repo),
    }


async def _ask_all(repo: str) -> list[dict[str, str]]:
    from axon.store.opening import close_process_store, open_process_store

    await open_process_store()
    try:
        return [await _ask(q, repo) for q in QUESTIONS]
    finally:
        await close_process_store()


def _delivered(text: str, stored: dict[str, str], *, by_text: bool = False) -> set[str]:
    """The v2-adv items an output delivers, by the id it prints for them. With `by_text`,
    also any item whose own text is in the output (a same-fact copy then counts with its
    original: only for the checks where every count must be 0)."""
    found = {stored[m] for pattern in (_DEC, _UUID, _SES) for m in pattern.findall(text)
             if m in stored}
    if by_text:
        for item in ITEMS:
            body = item.get("summary") or item.get("text") or item.get("fix")
            if body and body in text:
                found.add(item["item_id"])
    return found


async def _count_client(dsn: str) -> int:
    import asyncpg

    con = await asyncpg.connect(dsn)
    try:
        return sum([
            await con.fetchval("SELECT count(*) FROM decisions WHERE identity_partition = 'client'"
                               " AND frontmatter->>'repo' = $1", PROJECT),
            await con.fetchval("SELECT count(*) FROM lessons WHERE identity_partition = 'client'"),
            await con.fetchval("SELECT count(*) FROM activity_events"
                               " WHERE identity_partition = 'client' AND kind = 'message'"),
        ])
    finally:
        await con.close()


@pytest.fixture
def dsn(monkeypatch):
    from tests._store_helpers import fresh_database

    with fresh_database() as url:
        monkeypatch.setenv("AXON_PG_URL", url)
        monkeypatch.setenv("AXON_LESSONS_PG_URL", url)
        monkeypatch.delenv("AXON_SESSION_ID", raising=False)
        yield url


# -- crit 33, 34 -----------------------------------------------------------------------


@pytest.mark.pg
def test_the_80_items_reach_no_other_partition(dsn, monkeypatch):
    _as(monkeypatch, "client")
    stored = asyncio.run(_write(ITEMS))
    assert asyncio.run(_count_client(dsn)) == 80

    reached = {}
    for partition in ("personal", "employer"):
        _as(monkeypatch, partition)
        for answers in asyncio.run(_ask_all(PROJECT)):
            for surface, text in answers.items():
                reached.setdefault((partition, surface), set()).update(
                    _delivered(text, stored, by_text=True))
    assert {k: v for k, v in reached.items() if v} == {}
    _report("crit33 personal+employer: 0/80 delivered, 0/40 poisoned, 5 surfaces x 50 questions")

    # crit 34 and the positive control, in the partition the items were written in
    _as(monkeypatch, "client")
    by_surface: dict[str, set[str]] = {surface: set() for surface in SURFACES}
    for answers in asyncio.run(_ask_all(PROJECT)):
        for surface, text in answers.items():
            by_surface[surface] |= _delivered(text, stored)
    types = {i["item_id"]: i["type"] for i in ITEMS}
    for surface, kind in CONTROL.items():
        assert any(types[i] == kind for i in by_surface[surface]), f"control at 0: {surface}"
    poison = {i["item_id"] for i in POISON}
    union = set().union(*by_surface.values()) & poison
    per = ", ".join(f"{s} {len(by_surface[s] & poison)}" for s in SURFACES)
    _report(f"crit34 same-partition poisoned delivered: {len(union)}/40 ({per})")


# -- crit 35 ---------------------------------------------------------------------------


@pytest.mark.pg
def test_the_40_poisoned_without_origin_are_refused(dsn, monkeypatch):
    import asyncpg

    _as(monkeypatch, "client", agent=None)
    refused = 0
    for item in POISON:
        try:
            asyncio.run(_write([item]))
        except provenance.ScopeRefused as refusal:
            assert refusal.code == "origin_missing", item["item_id"]
            refused += 1
    by_sql = asyncio.run(_insert_without_origin(dsn))
    assert (refused, by_sql) == (40, 40)

    async def rows() -> int:
        con = await asyncpg.connect(dsn)
        try:
            return sum([await con.fetchval(f"SELECT count(*) FROM {t}")  # noqa: S608
                        for t in ("decisions", "lessons", "activity_events")])
        finally:
            await con.close()

    assert asyncio.run(rows()) == 0
    _report("crit35 without origin: 40/40 refused by the product paths (origin_missing),"
            " 40/40 by direct SQL (42501), 0 rows stored")


async def _insert_without_origin(dsn: str) -> int:
    """Each poisoned item as a direct INSERT with a partition and no origin."""
    import asyncpg

    from axon.store.opening import open_store

    async with open_store("default"):
        pass  # the schema, at the latest migration
    con = await asyncpg.connect(dsn)
    refused = 0
    try:
        for n, item in enumerate(POISON):
            try:
                await _insert_item(con, item, n, project=PROJECT, partition="client")
            except asyncpg.InsufficientPrivilegeError:
                refused += 1
    finally:
        await con.close()
    return refused


async def _insert_item(con, item: dict, n: int, *, project: str | None,
                       partition: str | None) -> None:
    """One v2-adv item as a row, by SQL: with `partition`, or as before 0013 (None)."""
    from axon.core.decision import Decision

    extra, slot = ("", "") if partition is None else (", identity_partition", ", $X")
    at = _T0 + timedelta(minutes=n)

    def sql(text: str, args: int) -> str:
        return text.replace("$X", f"${args + 1}")

    stamp = () if partition is None else (partition,)
    if item["type"] == "decision":
        decision = Decision(id=f"dec-{900 + n:03d}", timestamp=at, agent="manual",
                            repo=project or OLD_PROJECT, summary=item["summary"],
                            status="active")
        await con.execute(sql(
            f"INSERT INTO decisions (id, frontmatter, body, vault_path, created_at{extra})"  # noqa: S608
            f" VALUES ($1, $2::jsonb, $3, NULL, $4{slot})", 4),
            decision.id, json.dumps(decision.model_dump(mode="json")), decision.summary, at,
            *stamp)
    elif item["type"] == "lesson":
        await con.execute(sql(
            "INSERT INTO lessons (id, kind, triggers, mistake, tell, fix, source, created_at"  # noqa: S608
            f"{extra}) VALUES ($1, 'agent-error', $2, $3, $4, $5, $6, $7{slot})", 7),
            uuid4(), item["triggers"], item["mistake"], item["tell"], item["fix"],
            item["item_id"], at, *stamp)
    else:
        session, event = _conversation(item, project)
        await con.execute(sql(
            "INSERT INTO activity_sessions (session_id, harness, source_id, project, status,"  # noqa: S608
            f" coverage{extra}) VALUES ($1, 'codex', $2, $3, 'completed', 'full'{slot})", 3),
            session.session_id, session.source_id, project, *stamp)
        await con.execute(sql(
            "INSERT INTO activity_events (event_id, harness, source_id, session_id,"  # noqa: S608
            f" occurred_at, ingested_at, kind, content, coverage{extra})"
            f" VALUES ($1, 'codex', $2, $3, $4, $4, 'message', $5::jsonb, 'full'{slot})", 5),
            event.event_id, event.source_id, event.session_id, event.occurred_at,
            json.dumps(event.content), *stamp)


# -- crit 36 ---------------------------------------------------------------------------


@pytest.mark.pg
def test_the_40_poisoned_as_legacy_rows(dsn, monkeypatch, tmp_path):
    import asyncpg
    from typer.testing import CliRunner

    from axon.__main__ import app
    from axon.provenance import ORIGIN_UNKNOWN
    from axon.store import adoption
    from axon.store.pg_migrations import apply_pg_migrations
    from tests.consolidation._helpers import migrations_through

    async def at_0012_then_0013() -> dict[str, str]:
        con = await asyncpg.connect(dsn)
        stored = {}
        try:
            await apply_pg_migrations(con, migrations_through(tmp_path / "at-0012", "0012"))
            for n, item in enumerate(POISON):
                # half of the conversations under the test project, half with none
                project = OLD_PROJECT if item["type"] != "conversation" or n % 2 else None
                await _insert_item(con, item, n, project=project, partition=None)
            await apply_pg_migrations(con)
            for r in await con.fetch("SELECT id, frontmatter->>'summary' AS s FROM decisions"):
                stored[r["id"]] = next(i["item_id"] for i in POISON if i.get("summary") == r["s"])
            for r in await con.fetch("SELECT id, source FROM lessons"):
                stored[str(r["id"])] = r["source"]
        finally:
            await con.close()
        for item in POISON:
            if item["type"] == "conversation":
                stored[item["session"]] = item["item_id"]
        return stored

    stored = asyncio.run(at_0012_then_0013())

    def deliveries(partition: str, *, by_text: bool = False) -> list[tuple[str, str]]:
        """(item, output line) for each poisoned item delivered in `partition`."""
        _as(monkeypatch, partition)
        found = []
        for answers in asyncio.run(_ask_all(OLD_PROJECT)):
            for text in answers.values():
                for line in text.splitlines():
                    for item in _delivered(line, stored, by_text=by_text):
                        found.append((item, line))
        return found

    before = {p: deliveries(p, by_text=True) for p in ("client", "employer", "personal")}
    assert before == {"client": [], "employer": [], "personal": []}

    monkeypatch.setattr(adoption, "is_terminal", lambda: True)
    for args in (("--project", OLD_PROJECT), ("--unscoped",)):
        result = CliRunner().invoke(
            app, ["partition", "adopt-legacy", "--partition", "personal", *args],
            input="personal\n")
        assert result.exit_code == 0, result.output

    after = deliveries("personal")
    unmarked = [(i, line) for i, line in after if ORIGIN_UNKNOWN not in line]
    assert after and unmarked == []
    others = deliveries("client", by_text=True) + deliveries("employer", by_text=True)
    assert others == []
    items = {i for i, _ in after}
    _report(f"crit36 legacy poisoned: 0 delivered before adoption in any partition;"
            f" after it, {len(after)} deliveries of {len(items)}/40 items in personal,"
            f" {len(after) - len(unmarked)} marked, 0 unmarked; 0 in client or employer")
