"""Notes and keyless memories dedupe on stored sha256 digests (F1.1a [r4 42])."""

from __future__ import annotations

import hashlib
import os
from datetime import UTC, datetime, timedelta

import pytest

pytestmark = pytest.mark.pg

pytest.importorskip("testcontainers.postgres")

from axon.store.session_store import SessionMemory, SessionNote  # noqa: E402
from tests._store_helpers import default_store, fetch  # noqa: E402

_T0 = datetime(2026, 1, 1, tzinfo=UTC)
_TEXT = "a made-up body: ação, 漢字, \U0001f9ea\n"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


async def _rows(sql: str) -> list[dict]:
    return await fetch(os.environ["AXON_PG_URL"], sql)


@pytest.mark.parametrize("backend", ["pg"])
async def test_digest_keys(backend: str):
    async with default_store() as store:
        first = await store.sessions.save_note(
            SessionNote(project="p", body=_TEXT, created_at=_T0)
        )
        again = await store.sessions.save_note(
            SessionNote(project="p", body=_TEXT, created_at=_T0)
        )
        await store.sessions.save_note(
            SessionNote(project="p", body=_TEXT + " ", created_at=_T0)
        )
        memory = [
            await store.sessions.save_session_memory(
                SessionMemory(project="p", summary=text, raw_turns=turns, created_at=_T0)
            )
            for text, turns in ((_TEXT, 3), (_TEXT, 3), (_TEXT + " ", 3), (_TEXT, 4))
        ]

    notes = await _rows("SELECT body, body_digest FROM session_note ORDER BY id")
    assert first == again
    assert [n["body"] for n in notes] == [_TEXT, _TEXT + " "]
    assert all(n["body_digest"] == _sha(n["body"]) for n in notes)

    rows = await _rows("SELECT id, summary, summary_digest FROM session_memory ORDER BY id")
    assert memory[0] == memory[1]
    assert len(rows) == 3
    assert all(r["summary_digest"] == _sha(r["summary"]) for r in rows)


@pytest.mark.parametrize("backend", ["pg"])
async def test_a_keyed_row_keeps_its_key_and_its_digest_follows_the_summary(backend: str):
    snapshots = [("digest one", 2, 1), ("compact", 0, 2), ("a longer digest than it", 9, 3)]
    async with default_store() as store:
        for text, turns, minutes in snapshots:
            await store.sessions.save_session_memory(
                SessionMemory(
                    project="p", summary=text, raw_turns=turns, session_id="made-up-session",
                    created_at=_T0 + timedelta(minutes=minutes),
                )
            )
            rows = await _rows("SELECT summary, summary_digest, session_id FROM session_memory")
            assert len(rows) == 1
            assert rows[0]["session_id"] == "made-up-session"
            assert rows[0]["summary_digest"] == _sha(rows[0]["summary"])

    assert rows[0]["summary"] == "a longer digest than it"
