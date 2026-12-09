"""Every stored row carries the process partition and the declared origin
(Fase 3, S1 crit 6, 7). Real Postgres; runs in CI."""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime

import pytest

pytestmark = pytest.mark.pg

import asyncpg  # noqa: E402

from axon import provenance  # noqa: E402

_NOW = datetime(2026, 1, 1, tzinfo=UTC)
_COLS = "identity_partition, origin_agent, origin_session, origin_commit, source_session"
ITEM_TABLES = (
    "decisions", "adr", "sessions", "session_memory", "session_note", "code_change",
    "failure_record", "outcome_record", "activity_sessions", "activity_events",
    "activity_evidence_links", "lessons",
)


@pytest.fixture
def dsn() -> str:
    """The shared test database: its item tables are emptied before each test."""
    url = os.environ["AXON_PG_URL"]
    if "axon_tests_have_no_database" in url:
        pytest.skip("needs the test Postgres container")
    return url


@pytest.fixture
def fresh(dsn, monkeypatch):
    """A new empty database as the default store (`lessons` is not emptied between
    tests in the shared one)."""
    from tests._store_helpers import fresh_database

    with fresh_database() as url:
        monkeypatch.setenv("AXON_PG_URL", url)
        yield url


async def _rows(dsn: str, sql: str, *args) -> list[dict]:
    con = await asyncpg.connect(dsn)
    try:
        return [dict(r) for r in await con.fetch(sql, *args)]
    finally:
        await con.close()


async def _counts(dsn: str) -> dict[str, int]:
    con = await asyncpg.connect(dsn)
    try:
        found = {}
        for table in ITEM_TABLES:
            if await con.fetchval("SELECT to_regclass($1)", f"public.{table}") is None:
                found[table] = 0
                continue
            found[table] = await con.fetchval(f"SELECT count(*) FROM public.{table}")  # noqa: S608
        return found
    finally:
        await con.close()


async def _write_everything(dsn: str) -> None:
    """One write per repository method that stores an item."""
    from axon.activity.models import ActivityEvent, ActivitySession, SourceCursor
    from axon.core.decision import Decision
    from axon.models.lesson import LessonRecord
    from axon.store.failure_store import FailureRecord, FailureStore
    from axon.store.lessons import LessonStore
    from axon.store.outcome_store import OutcomeRecord, OutcomeStore
    from axon.store.pg_activity_repository import PostgresActivityRepository
    from axon.store.session_store import ADR, CodeChange, SessionMemory, SessionNote, SessionStore

    store = SessionStore()
    await store.init()
    await store.add_decision(
        Decision(id="dec-001", timestamp=_NOW, agent="manual", repo="p", summary="made up",
                 git_hash="d" * 40)
    )
    await store.save_adr(ADR(project="p", title="t", context="c", decision="d", rationale="r"))
    await store.save_session("s1", "codex", "p")
    await store.save_session_memory(SessionMemory(project="p", summary="made up", raw_turns=1))
    await store.save_session_memory(
        SessionMemory(project="p", summary="keyed", raw_turns=2, session_id="harness-7")
    )
    await store.save_note(SessionNote(project="p", body="made up"))
    await store.save_code_change(
        CodeChange(commit_hash="abc", file_path="f", diff_summary="made up")
    )
    await store.close()

    activity = PostgresActivityRepository(dsn)
    await activity.ensure_schema()
    await activity.upsert_session(
        ActivitySession(
            session_id="a1", harness="codex", source_id="src", project="p", workspace=None,
            status="completed", coverage="full",
        )
    )
    event = ActivityEvent(
        event_id="e1", harness="codex", source_id="src-e1", session_id="a1", occurred_at=_NOW,
        ingested_at=_NOW, kind="message", content={"text": "made up"}, coverage="full",
        redactions=[],
    )
    await activity.replay_spooled_event(
        event,
        SourceCursor(session_id="a1", harness="codex", source_id="src", fingerprint="f:0"),
        byte_offset=0,
    )
    await activity.record_evidence_link(
        target_type="session_note", target_id="1", session_id="a1", turn_id=None,
        event_id=None, relation="record-supported",
    )
    await activity.add_commit_link(commit="c" * 40, session_id="a1", event_id=None)
    await activity.close()

    failures = FailureStore(dsn)
    await failures.init()
    await failures.save_failure(
        FailureRecord(project="p", operation="o", error_message="made up", probable_cause="x",
                      tags=[])
    )
    await failures.close()
    outcomes = OutcomeStore(dsn)
    await outcomes.init()
    await outcomes.save_outcome(
        OutcomeRecord(project="p", context="ship", summary="s", outcome="o", tags=[])
    )
    await outcomes.close()
    lessons = LessonStore(dsn)
    await lessons.init()
    await lessons.insert(
        LessonRecord(kind="agent-error", triggers=["t"], mistake="a made-up mistake", tell="t",
                     fix="f", source="s")
    )
    await lessons.close()


def test_every_write_carries_the_partition_and_the_origin(fresh):
    dsn = fresh
    scope = provenance.require_scope()

    asyncio.run(_write_everything(dsn))

    sessions = asyncio.run(_rows(
        dsn, "SELECT id, origin_agent, identity_partition, process_kind"
        " FROM provenance.process_session WHERE id = $1", scope.session))
    assert sessions == [{
        "id": scope.session, "origin_agent": "test-agent", "identity_partition": "personal",
        "process_kind": scope.kind,
    }]
    commits = {"code_change": "abc", "decisions": "d" * 40}
    for table in ITEM_TABLES:
        rows = asyncio.run(_rows(dsn, f"SELECT {_COLS} FROM public.{table}"))  # noqa: S608
        assert rows, table
        for row in rows:
            assert row["identity_partition"] == "personal", (table, row)
            assert row["origin_agent"] == "test-agent", (table, row)
            assert row["origin_session"] == scope.session, (table, row)
            if table == "activity_evidence_links":
                assert row["origin_commit"] in (None, "c" * 40), row
            else:
                assert row["origin_commit"] == commits.get(table), (table, row)

    links = asyncio.run(_rows(
        dsn, "SELECT target_type, origin_commit, source_session FROM activity_evidence_links"
        " ORDER BY id"))
    assert [(r["target_type"], r["origin_commit"]) for r in links] == [
        ("session_note", None), ("commit", "c" * 40)
    ]
    # the external session: the activity session, the keyed memory; else none
    for table in ("activity_sessions", "activity_events", "activity_evidence_links"):
        sources = asyncio.run(_rows(dsn, f"SELECT source_session FROM public.{table}"))  # noqa: S608
        assert {r["source_session"] for r in sources} == {"a1"}, table
    memories = asyncio.run(_rows(
        dsn, "SELECT summary, source_session FROM session_memory ORDER BY summary"))
    assert [(m["summary"], m["source_session"]) for m in memories] == [
        ("keyed", "harness-7"), ("made up", None)
    ]
    for table in ("decisions", "adr", "sessions", "session_note", "code_change",
                  "failure_record", "outcome_record", "lessons"):
        sources = asyncio.run(_rows(dsn, f"SELECT source_session FROM public.{table}"))  # noqa: S608
        assert {r["source_session"] for r in sources} == {None}, table


def test_axon_session_id_is_stored_as_the_source_session(fresh, monkeypatch):
    dsn = fresh
    from axon.store.session_store import SessionNote, SessionStore

    monkeypatch.setenv("AXON_SESSION_ID", "outer-1")
    provenance.reset_for_tests()

    async def run() -> None:
        store = SessionStore()
        await store.init()
        await store.save_note(SessionNote(project="p", body="made up"))
        await store.close()

    asyncio.run(run())

    rows = asyncio.run(_rows(dsn, "SELECT source_session FROM session_note"))
    assert rows == [{"source_session": "outer-1"}]
    stored = asyncio.run(_rows(
        dsn, "SELECT source_session FROM provenance.process_session WHERE id = $1",
        provenance.require_scope().session))
    assert stored == [{"source_session": "outer-1"}]


def test_the_tool_agent_argument_does_not_set_the_origin(dsn):
    from axon.mcp import server

    async def run() -> None:
        await server.mcp.call_tool("axon_session_start", {"agent": "codex", "repo": "p"})

    asyncio.run(run())

    rows = asyncio.run(_rows(dsn, f"SELECT agent, {_COLS} FROM sessions"))  # noqa: S608
    assert len(rows) == 1
    assert rows[0]["agent"] == "codex"  # the harness label, as before
    assert rows[0]["origin_agent"] == "test-agent"
    assert rows[0]["identity_partition"] == "personal"


def test_an_upsert_keeps_the_first_origin(fresh, monkeypatch):
    dsn = fresh
    from axon.store.session_store import SessionMemory, SessionStore

    async def save(summary: str) -> None:
        store = SessionStore()
        await store.init()
        await store.save_session_memory(
            SessionMemory(project="p", summary=summary, raw_turns=1, session_id="harness-1")
        )
        await store.close()

    asyncio.run(save("first"))
    first = provenance.require_scope().session
    monkeypatch.setenv("AXON_AGENT", "another-agent")
    provenance.reset_for_tests()
    asyncio.run(save("second"))

    rows = asyncio.run(_rows(dsn, "SELECT origin_agent, origin_session FROM session_memory"))
    assert rows == [{"origin_agent": "test-agent", "origin_session": first}]


async def _work_writes(dsn: str) -> list[str]:
    """Every repository write that takes a project, on the work project `workp`;
    returns the code each refused with."""
    from axon.activity.models import ActivitySession
    from axon.core.decision import Decision
    from axon.store.failure_store import FailureRecord, FailureStore
    from axon.store.outcome_store import OutcomeRecord, OutcomeStore
    from axon.store.pg_activity_repository import PostgresActivityRepository
    from axon.store.session_store import ADR, SessionMemory, SessionNote, SessionStore

    store = SessionStore()
    await store.init()
    activity = PostgresActivityRepository(dsn)
    await activity.ensure_schema()
    failures = FailureStore(dsn)
    await failures.init()
    outcomes = OutcomeStore(dsn)
    await outcomes.init()
    writes = [
        lambda: store.add_decision(
            Decision(id="dec-001", timestamp=_NOW, agent="manual", repo="workp", summary="m")),
        lambda: store.save_adr(
            ADR(project="workp", title="t", context="c", decision="d", rationale="r")),
        lambda: store.save_session("s1", "codex", "workp"),
        lambda: store.save_session_memory(
            SessionMemory(project="workp", summary="m", raw_turns=1)),
        lambda: store.save_session_memory(
            SessionMemory(project="workp", summary="m", raw_turns=1, session_id="h-1")),
        lambda: store.save_note(SessionNote(project="workp", body="m")),
        lambda: activity.upsert_session(ActivitySession(
            session_id="a1", harness="codex", source_id="src", project="workp",
            workspace=None, status="completed", coverage="full")),
        lambda: failures.save_failure(FailureRecord(
            project="workp", operation="o", error_message="m", probable_cause="x", tags=[])),
        lambda: outcomes.save_outcome(OutcomeRecord(
            project="workp", context="ship", summary="s", outcome="o", tags=[])),
    ]
    codes = []
    try:
        for write in writes:
            try:
                await write()
            except provenance.ScopeRefused as refused:
                codes.append(refused.code)
            else:
                codes.append("stored")
    finally:
        await store.close()
        await activity.close()
        await failures.close()
        await outcomes.close()
    return codes


def test_a_work_project_from_personal_stores_nothing(fresh, monkeypatch):
    dsn = fresh
    monkeypatch.setenv("AXON_WORK_PROJECTS", "workp")
    before = asyncio.run(_counts(dsn))

    codes = asyncio.run(_work_writes(dsn))

    assert codes == ["partition_mismatch"] * 9
    assert asyncio.run(_counts(dsn)) == before


def test_a_work_project_from_employer_is_stored(fresh, monkeypatch):
    dsn = fresh
    monkeypatch.setenv("AXON_WORK_PROJECTS", "workp")
    monkeypatch.setenv("AXON_PARTITION", "employer")
    provenance.reset_for_tests()

    codes = asyncio.run(_work_writes(dsn))

    assert codes == ["stored"] * 9
    rows = asyncio.run(_rows(dsn, "SELECT DISTINCT identity_partition FROM adr"))
    assert rows == [{"identity_partition": "employer"}]


def test_save_adr_of_a_work_project_from_personal_through_the_tool(dsn, monkeypatch):
    from mcp.server.mcpserver.exceptions import ToolError

    from axon.mcp import server

    monkeypatch.setenv("AXON_WORK_PROJECTS", "workp")
    before = asyncio.run(_counts(dsn))
    args = {"project": "workp", "title": "t", "context": "c", "decision": "d",
            "rationale": "r"}

    async def run():
        return await server.mcp.call_tool("save_adr", args)

    with pytest.raises(ToolError) as raised:
        asyncio.run(run())

    assert isinstance(raised.value.__cause__, provenance.ScopeRefused), raised.value.__cause__
    assert raised.value.__cause__.code == "partition_mismatch"
    assert asyncio.run(_counts(dsn)) == before
