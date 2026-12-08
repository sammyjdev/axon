"""I-01 S2, criteria 8-9: validity labels in ``axon_search``, behind ``[recall] validity_labels``."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from axon.core.decision import Decision
from axon.mcp import server
from tests._validity_fake import FakeStore


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeStore:
    s = FakeStore()
    monkeypatch.setattr(server, "_get_session_store", lambda: s)
    monkeypatch.setattr(server, "discover_vault", lambda **_: tmp_path / "vault")
    return s


def _d(**kw: Any) -> Decision:
    base: dict[str, Any] = dict(
        id="dec-0031",
        timestamp=datetime(2026, 10, 1, tzinfo=UTC),
        agent="claude-code",
        repo="axon",
        summary="cache TTL 60 s",
        status="active",
    )
    base.update(kw)
    return Decision(**base)


def _seed(store: FakeStore) -> None:
    store.add(_d())
    store.add(
        _d(id="dec-0042", summary="cache TTL 300 s", timestamp=datetime(2026, 11, 14, tzinfo=UTC))
    )


async def test_search_labels_with_flag_on(
    store: FakeStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = tmp_path / "axon.toml"
    cfg.write_text("[recall]\nvalidity_labels = true\n", encoding="utf-8")
    monkeypatch.setenv("AXON_CONFIG", str(cfg))
    _seed(store)
    out = await server.axon_search(query="cache ttl", repo="axon")
    lines = sorted(out.splitlines())
    assert lines == [
        "- dec-0031 (active): [superseded by dec-0042 on 2026-11-14] cache TTL 60 s",
        "- dec-0042 (active): cache TTL 300 s",
    ]


async def test_search_unchanged_with_flag_off(
    store: FakeStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AXON_CONFIG", str(tmp_path / "missing.toml"))
    _seed(store)
    out = await server.axon_search(query="cache ttl", repo="axon")
    assert sorted(out.splitlines()) == [
        "- dec-0031 (active): cache TTL 60 s",
        "- dec-0042 (active): cache TTL 300 s",
    ]


async def test_get_context_carries_the_label(
    store: FakeStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = tmp_path / "axon.toml"
    cfg.write_text("[recall]\nvalidity_labels = true\n", encoding="utf-8")
    monkeypatch.setenv("AXON_CONFIG", str(cfg))
    _seed(store)
    label = "[superseded by dec-0042 on 2026-11-14] cache TTL 60 s"
    # axon_session_start and axon_handoff render the same recall_context text; their write
    # paths (sessions, the trace store) need the database and are covered by the pg suites.
    assert label in await server.axon_get_context(repo="axon")
