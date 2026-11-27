"""A refusal never leaves captured text in a spool (F0.4 criterion 28)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from axon.activity.models import ActivityEvent, ActivitySession, SourceCursor
from axon.activity.service import ActivityService
from axon.cli import pb
from axon.config.data_root import data_root
from axon.identity import IdentityMissingError, require_identity
from axon.store.session_store import SessionMemory, SessionStore

from ._helpers import record, spy

_DIRS = ("pending", "pending-quarantine", "activity-pending")


def _files() -> dict[str, int]:
    root = data_root()
    return {d: len(list((root / d).glob("*"))) for d in _DIRS}


async def test_save_with_spool_reraises(no_identity, monkeypatch):
    class _Store:
        def __init__(self, *_a):
            pass

        async def init(self):
            return None

        async def save_session_memory(self, _mem):
            require_identity(record=False)

    calls: list[str] = []
    spy(monkeypatch, calls, "axon.store.pending.write_pending")
    monkeypatch.setattr("axon.store.session_store.SessionStore", _Store)
    before = _files()

    with pytest.raises(IdentityMissingError):
        await pb._save_session_memory_with_spool(
            SessionMemory(project="p", summary="made up", raw_turns=0)
        )

    assert calls == []
    assert _files() == before


async def test_drain_refuses_without_quarantine(no_identity):
    pending = data_root() / "pending"
    pending.mkdir(parents=True)
    (pending / "session-1.json").write_text(
        '{"kind": "session_memory", "project": "p", "summary": "made up", '
        '"raw_turns": 0, "created_at": "2026-01-01T00:00:00+00:00"}',
        encoding="utf-8",
    )
    (pending / "bad.json").write_text("not json", encoding="utf-8")
    before = _files()

    with pytest.raises(IdentityMissingError):
        await SessionStore().drain_pending()

    assert _files() == before
    assert record()["count"] == 1


async def test_ingest_events_refuses_before_spool(no_identity):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    event = ActivityEvent(
        event_id="e1", harness="codex", source_id="src", session_id="s", occurred_at=now,
        ingested_at=now, kind="message", content={}, coverage="full", redactions=[],
    )
    cursor = SourceCursor(session_id="s", harness="codex", source_id="src", fingerprint="f:0")
    session = ActivitySession(
        session_id="s", harness="codex", source_id="src", project=None, workspace=None,
        status="completed", coverage="full",
    )
    before = _files()

    with pytest.raises(IdentityMissingError):
        await ActivityService(None).ingest_events([event], cursor=cursor, sessions=[session])

    assert _files() == before
    assert record()["count"] == 1
