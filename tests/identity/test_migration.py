"""Declaring an identity on a machine with data (F0.4 criteria 25, 26). Real Postgres."""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime

import asyncpg
import pytest
from typer.testing import CliRunner

from axon.__main__ import app
from tests.conftest import _AXON_TABLES

from ._helpers import transcript

runner = CliRunner()
_NOW = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture
def dsn() -> str:
    url = os.environ["AXON_PG_URL"]
    if "axon_tests_have_no_database" in url:
        pytest.skip("needs the test Postgres container")
    return url


async def _seed(dsn: str) -> None:
    """One made-up row in every table AXON writes today."""
    from axon.activity.models import ActivityEvent, ActivitySession, SourceCursor
    from axon.store.pg_activity_repository import PostgresActivityRepository
    from axon.core.decision import Decision
    from axon.store.failure_store import FailureRecord, FailureStore
    from axon.store.outcome_store import OutcomeRecord, OutcomeStore
    from axon.store.session_store import ADR, CodeChange, SessionMemory, SessionNote, SessionStore

    store = SessionStore()
    await store.init()
    await store.add_decision(
        Decision(id="dec-001", timestamp=_NOW, agent="manual", repo="client-x", summary="made up")
    )
    await store.save_adr(
        ADR(project="client-x", title="t", context="c", decision="d", rationale="r")
    )
    await store.save_session("s1", "manual", "client-x")
    await store.save_session_memory(SessionMemory(project="p", summary="made up", raw_turns=1))
    await store.save_note(SessionNote(project="p", body="made up"))
    await store.save_code_change(
        CodeChange(commit_hash="abc", file_path="f", diff_summary="made up")
    )
    await store.close()

    activity = PostgresActivityRepository(dsn)
    await activity.ensure_schema()
    event = ActivityEvent(
        event_id="e1", harness="codex", source_id="src", session_id="a1", occurred_at=_NOW,
        ingested_at=_NOW, kind="message", content={"text": "made up"}, coverage="full",
        redactions=[],
    )
    await activity.upsert_session(
        ActivitySession(
            session_id="a1", harness="codex", source_id="src", project="p", workspace=None,
            status="completed", coverage="full",
        )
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
    await activity.close()

    failures = FailureStore(dsn)
    await failures.init()
    await failures.save_failure(
        FailureRecord(
            project="p", operation="o", error_message="made up", probable_cause="x", tags=[]
        )
    )
    outcomes = OutcomeStore(dsn)
    await outcomes.init()
    await outcomes.save_outcome(
        OutcomeRecord(project="p", context="ship", summary="s", outcome="o", tags=[])
    )


async def _snapshot(dsn: str) -> dict[str, tuple[int, str | None]]:
    con = await asyncpg.connect(dsn)
    try:
        found: dict[str, tuple[int, str | None]] = {}
        for table in _AXON_TABLES:
            if await con.fetchval("SELECT to_regclass($1)", table) is None:
                continue
            # S608: {table} comes from the _AXON_TABLES constant, never from input, and SQL
            # cannot bind an identifier as a parameter.
            # https://docs.astral.sh/ruff/rules/hardcoded-sql-expression/
            row = await con.fetchrow(
                f"SELECT count(*), md5(string_agg(t::text, ',' ORDER BY t::text)) "  # noqa: S608
                f"FROM {table} t"
            )
            found[table] = (row[0], row[1])
        return found
    finally:
        await con.close()


@pytest.mark.pg
def test_bootstrap_identity_touches_no_data(dsn, _identity_declared, monkeypatch):
    asyncio.run(_seed(dsn))
    before = asyncio.run(_snapshot(dsn))
    for table in (
        "decisions", "adr", "sessions", "session_memory", "session_note", "code_change",
        "failure_record", "outcome_record", "activity_sessions", "activity_events",
        "activity_cursors", "activity_evidence_links",
    ):
        assert before[table][0] >= 1, table
    _identity_declared.unlink()

    def database(*_a, **_kw):
        raise AssertionError("the migration command opened a database connection")

    with monkeypatch.context() as patched:
        patched.setattr(asyncpg, "connect", database)
        patched.setattr(asyncpg, "create_pool", database)
        result = runner.invoke(
            app,
            ["bootstrap", "--identity", "--restricted-root", "none", "--work-projects", "client-x"],
        )

    assert result.exit_code == 0, result.output
    assert _identity_declared.is_file()
    assert asyncio.run(_snapshot(dsn)) == before


@pytest.mark.pg
def test_skipped_then_declared_backfills_activity(dsn, no_identity, tmp_path):
    transcripts = tmp_path / "claude"
    transcripts.mkdir()
    transcript(transcripts / "s-1.jsonl", tmp_path / "mine")
    backfill = [
        "activity", "backfill", "--claude-dir", str(transcripts),
        "--codex-dir", str(tmp_path / "no-codex"),
    ]

    refused = runner.invoke(app, backfill)
    assert refused.exit_code == 1, refused.output

    declared = runner.invoke(
        app, ["bootstrap", "--identity", "--restricted-root", "none", "--work-projects", "none"]
    )
    assert declared.exit_code == 0, declared.output
    result = runner.invoke(app, backfill)

    assert result.exit_code == 0, result.output

    async def events() -> int:
        con = await asyncpg.connect(dsn)
        try:
            return await con.fetchval("SELECT count(*) FROM activity_events")
        finally:
            await con.close()

    assert asyncio.run(events()) >= 2
