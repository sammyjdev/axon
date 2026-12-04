"""The context file's lesson catalogue comes from the store it was given (F1.1a [new A3]).

Fakes only: no database.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

import axon.store
from axon.hooks.file_bridge import update_context_file
from axon.store.lessons import LessonHandle


class _Lessons:
    def __init__(self, trigger: str) -> None:
        self.trigger = trigger

    async def catalog(self) -> list[LessonHandle]:
        return [LessonHandle(id=uuid4(), kind="agent-error", triggers=[self.trigger])]


class _Store:
    def __init__(self, bound_store: object) -> None:
        self.bound_store = bound_store

    async def find_injectable(self, repo, file=None):
        from axon.store.pg_decision_repository import InjectableDecisions

        return InjectableDecisions(active=[], draft_count=0)


class _Activity:
    async def recent_sessions(self, repo, limit):
        return []


async def test_the_catalogue_comes_from_the_bound_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    asked: list[str] = []

    def process_store() -> SimpleNamespace:
        asked.append("process_store")
        return SimpleNamespace(lessons=_Lessons("from-the-process-store"))

    monkeypatch.setattr(axon.store, "process_store", process_store)
    bound = SimpleNamespace(lessons=_Lessons("from-the-bound-store"))

    path = await update_context_file(tmp_path, store=_Store(bound), activity=_Activity())

    text = path.read_text(encoding="utf-8")
    assert (len(asked), "from-the-bound-store" in text) == (0, True), text

    # without a bound store, as before
    path = await update_context_file(tmp_path, store=_Store(None), activity=_Activity())

    text = path.read_text(encoding="utf-8")
    assert (len(asked), "from-the-process-store" in text) == (1, True), text
