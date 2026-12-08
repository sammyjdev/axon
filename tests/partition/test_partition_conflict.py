"""A natural key of another partition is refused, never merged (Fase 3, S2 crit 19).
Postgres only; runs in CI."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest

pytestmark = pytest.mark.pg

pytest.importorskip("testcontainers.postgres")
import asyncpg  # noqa: E402

from axon import provenance  # noqa: E402
from tests._store_helpers import fresh_database  # noqa: E402
from tests.partition import _rows as R  # noqa: E402

_NOW = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture
def dsn(monkeypatch):
    with fresh_database() as url:
        monkeypatch.setenv("AXON_PG_URL", url)
        yield url


def _writes(dsn: str) -> dict:
    """One write per natural key, each with the same key whatever the partition."""
    from axon.activity.models import ActivityEvent, ActivitySession
    from axon.core.decision import Decision
    from axon.store.pg_activity_repository import PostgresActivityRepository
    from axon.store.session_store import (
        ADR,
        CodeChange,
        SessionMemory,
        SessionNote,
        SessionStore,
    )

    async def sessions(call):
        store = SessionStore()
        await store.init()
        try:
            return await call(store)
        finally:
            await store.close()

    async def activity(call):
        repo = PostgresActivityRepository(dsn)
        await repo.ensure_schema()
        try:
            return await call(repo)
        finally:
            await repo.close()

    event = ActivityEvent(
        event_id="e1", harness="codex", source_id="src-e1", session_id="a1", occurred_at=_NOW,
        ingested_at=_NOW, kind="message", content={"text": "made up"}, coverage="full",
        redactions=[],
    )
    return {
        "decision id": lambda: sessions(lambda s: s.save_decision(Decision(
            id="dec-001", timestamp=_NOW, agent="manual", repo="p", summary="made up"))),
        "session id": lambda: sessions(lambda s: s.save_session("s1", "codex", "p")),
        "adr key": lambda: sessions(lambda s: s.save_adr(ADR(
            project="p", title="t", context="c", decision="d", rationale="r",
            created_at=_NOW))),
        "note digest": lambda: sessions(lambda s: s.save_note(SessionNote(
            project="p", body="made up", created_at=_NOW))),
        "memory digest": lambda: sessions(lambda s: s.save_session_memory(SessionMemory(
            project="p", summary="made up", raw_turns=1, created_at=_NOW))),
        "memory session id": lambda: sessions(lambda s: s.save_session_memory(SessionMemory(
            project="p", summary="made up", raw_turns=1, created_at=_NOW,
            session_id="harness-1"))),
        "compact session id": lambda: sessions(lambda s: s.save_session_memory(SessionMemory(
            project="p", summary="compact", raw_turns=0, created_at=_NOW,
            session_id="harness-1"))),
        "code change": lambda: sessions(lambda s: s.save_code_change(CodeChange(
            commit_hash="abc", file_path="f", diff_summary="made up", changed_at=_NOW))),
        "activity session": lambda: activity(lambda a: a.upsert_session(ActivitySession(
            session_id="a1", harness="codex", source_id="src", project="p", workspace=None,
            status="completed", coverage="full"))),
        "activity event": lambda: activity(lambda a: a.upsert_event(event)),
    }


async def _dumps(dsn: str) -> dict:
    con = await asyncpg.connect(dsn)
    try:
        return {t: await R.dump(con, t) for t in R.ITEM_TABLES}
    finally:
        await con.close()


def test_a_key_of_another_partition_is_refused_and_nothing_merges(dsn, monkeypatch):
    writes = _writes(dsn)
    for write in writes.values():
        asyncio.run(write())
    asyncio.run(writes["decision id"]())  # the same partition updates as before
    before = asyncio.run(_dumps(dsn))

    monkeypatch.setenv("AXON_PARTITION", "employer")
    provenance.reset_for_tests()
    codes = {}
    for name, write in writes.items():
        try:
            asyncio.run(write())
        except provenance.ScopeRefused as refused:
            codes[name] = refused.code
        else:
            codes[name] = "stored"

    assert codes == dict.fromkeys(writes, "partition_conflict")
    assert asyncio.run(_dumps(dsn)) == before
