"""Seeding the shipped corpus needs no session root (F0.4b criterion 25)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from axon.__main__ import app
from axon.mcp import server
from axon.policy.core import PolicyRegistry
from tests._restricted_tree import (
    WRITE_TOOLS,
    call_tool,
    forbid_mcp_stores,
    is_tree_denial,
    make_tree,
    set_session_root,
    skip_counts,
    skips_path,
)


class _Store:
    def __init__(self) -> None:
        self.saved: list = []

    async def init(self) -> None: ...

    async def close(self) -> None: ...

    async def get_by_source(self, _source: str) -> None: ...

    async def insert(self, lesson):
        self.saved.append(lesson)
        return lesson.id


def test_seed_without_session_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    tree = make_tree(tmp_path, monkeypatch)
    store = _Store()
    monkeypatch.setattr(server, "_get_lesson_store", lambda: store)
    decided: list[str] = []
    original = PolicyRegistry.decide_tool_action

    def spy(self, **kwargs):
        decided.append("policy")
        return original(self, **kwargs)

    monkeypatch.setattr(PolicyRegistry, "decide_tool_action", spy)
    monkeypatch.setattr(
        "axon.observability.traced_tool.mcp_write_verdict",
        lambda _bound: decided.append("verdict"),
        raising=False,
    )
    fixture = Path(__file__).parent.parent / "fixtures" / "lessons" / "agent-errors.json"
    data = json.loads(fixture.read_text(encoding="utf-8"))
    del data["lessons"][2:]
    corpus = tree.O / "agent-errors.json"
    corpus.write_text(json.dumps(data), encoding="utf-8")

    result = CliRunner().invoke(app, ["seed-lessons", "--corpus", str(corpus)])

    assert result.exit_code == 0, result.exception or result.output
    assert len(store.saved) == 2
    assert len(result.stdout.splitlines()) == 2
    assert decided == []
    assert callable(server._record_lesson_impl)
    assert not skips_path().exists()


async def test_mcp_record_lesson_still_gated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    tree = make_tree(tmp_path, monkeypatch)
    forbid_mcp_stores(monkeypatch)
    set_session_root(monkeypatch, tree.T)

    outcome = await call_tool("axon_record_lesson", WRITE_TOOLS["axon_record_lesson"])

    assert is_tree_denial(outcome, "tree"), outcome
    assert skip_counts() == {"mcp_write": {"denied": 1}}
