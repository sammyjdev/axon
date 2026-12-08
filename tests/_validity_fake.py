"""An in-memory store for the I-01 label tests: the reads recall, the file bridge and axon_search
make, with no database (the real stores are covered by the `pg` suites on CI)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from axon.core.decision import Decision
from axon.store.pg_decision_repository import InjectableDecisions


class _NoLessons:
    async def catalog(self) -> list:
        return []


@dataclass
class _Bound:
    lessons: _NoLessons = field(default_factory=_NoLessons)


class NoActivity:
    async def recent_sessions(self, repo: str, limit: int = 1) -> list:
        return []


class FakeStore:
    def __init__(self, decisions: list[Decision] | None = None) -> None:
        self.decisions: list[Decision] = list(decisions or [])
        self.bound_store = _Bound()
        self.writes = 0

    async def init(self) -> None:
        return None

    def add(self, *decisions: Decision) -> None:
        self.decisions.extend(decisions)

    async def find_decisions_by_repo(self, repo: str, limit: int = 20) -> list[Decision]:
        rows = sorted((d for d in self.decisions if d.repo == repo), key=lambda d: d.timestamp, reverse=True)
        return rows[:limit]

    async def find_decisions_by_symbol(self, symbol_id: str) -> list[Decision]:
        return [d for d in self.decisions if symbol_id in d.symbols]

    async def find_injectable(self, repo: str, file: str | Path | None = None) -> InjectableDecisions:
        mine = await self.find_decisions_by_repo(repo, limit=10_000)
        return InjectableDecisions(
            active=[d for d in mine if d.status == "active"],
            draft_count=sum(1 for d in mine if d.status == "draft"),
        )

    async def save_session(self, *args, **kwargs) -> None:
        self.writes += 1
