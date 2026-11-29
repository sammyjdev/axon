"""The server's `_get_*_store` seams are thin wrappers of `open_store` (F1.1a [new A5])."""

from __future__ import annotations

import pytest

from axon.mcp import server


async def test_seams_wrap_open_store(monkeypatch: pytest.MonkeyPatch):
    import axon.store

    opened = []
    original = axon.store.open_store

    def open_store(identity: str):
        opened.append((identity, original(identity)))
        return opened[-1][1]

    monkeypatch.setattr(axon.store, "open_store", open_store)

    found = [
        server._get_session_store(), server._get_outcome_store(), server._get_lesson_store()
    ]

    [(identity, store)] = opened
    assert identity == "default"
    assert found[0] is store.sessions
    assert found[1] is store.outcomes
    assert found[2] is store.lessons


async def test_the_failure_store_of_a_tool_is_the_same_store(monkeypatch: pytest.MonkeyPatch):
    from axon.observability.traced_tool import _resolve_failure_store
    from axon.store import process_store

    assert _resolve_failure_store() is process_store().failures


async def test_a_new_dsn_is_a_new_store(monkeypatch: pytest.MonkeyPatch):
    from axon.store import process_store

    first = process_store()
    assert process_store() is first
    monkeypatch.setenv("AXON_PG_URL", "postgresql://made-up@127.0.0.1:1/x")

    assert process_store() is not first
    assert process_store().dsn == "postgresql://made-up@127.0.0.1:1/x"
