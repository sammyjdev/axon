"""I-01 S2, criteria 8-9: validity labels in ``.axon/context.md``, behind the same flag."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from axon.core.decision import Decision
from axon.hooks.file_bridge import update_context_file
from tests._validity_fake import FakeStore, NoActivity


@pytest.fixture
def store() -> FakeStore:
    return FakeStore()


def _d(**kw: Any) -> Decision:
    base: dict[str, Any] = dict(
        id="dec-0031",
        timestamp=datetime(2026, 10, 1, tzinfo=UTC),
        agent="claude-code",
        repo="myrepo",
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
    store.add(
        _d(id="dec-0057", summary="cache TTL 5 s", status="draft", timestamp=datetime(2026, 12, 6, tzinfo=UTC))
    )


async def test_labels_with_flag_on_and_nothing_dropped(
    store: FakeStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = tmp_path / "axon.toml"
    cfg.write_text("[recall]\nvalidity_labels = true\n", encoding="utf-8")
    monkeypatch.setenv("AXON_CONFIG", str(cfg))
    _seed(store)
    root = tmp_path / "myrepo"
    root.mkdir()
    text = (await update_context_file(root, store=store, activity=NoActivity())).read_text(encoding="utf-8")
    assert "`dec-0031` (active) — [in conflict with dec-0042, dec-0057] cache TTL 60 s" in text
    assert "`dec-0042` (active) — [in conflict with dec-0031, dec-0057] cache TTL 300 s" in text
    assert "dec-0057" in text  # named in a label; the draft itself is not listed (CTX-01)
    assert "`dec-0057`" not in text


async def test_flag_off_file_is_unchanged(
    store: FakeStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed(store)
    root = tmp_path / "myrepo"
    root.mkdir()
    monkeypatch.setenv("AXON_CONFIG", str(tmp_path / "missing.toml"))
    off = (await update_context_file(root, store=store, activity=NoActivity())).read_text(encoding="utf-8")
    assert "[in conflict" not in off and "[superseded" not in off
    assert "`dec-0031` (active) — cache TTL 60 s" in off
