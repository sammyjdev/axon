"""What a store offers, whatever keeps it (F1.1a door 3). Postgres is the only backend.

Callers outside `axon.store` use these and no driver: every SQL statement stays behind
them.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple, Protocol
from uuid import UUID

if TYPE_CHECKING:
    from axon.activity.models import (
        ActivityEvent,
        ActivityFilters,
        ActivitySession,
        RecentSession,
        SourceCursor,
    )
    from axon.core.decision import Decision
    from axon.models.lesson import LessonRecord
    from axon.store.failure_store import FailureRecord
    from axon.store.lessons import LessonHandle
    from axon.store.outcome_store import OutcomeRecord
    from axon.store.pending import DrainResult
    from axon.store.pg_decision_repository import InjectableDecisions
    from axon.store.session_store import ADR, CodeChange, SessionMemory, SessionNote


class ActivitySize(NamedTuple):
    """The bytes the activity events take, and what measured them."""

    size_bytes: int
    size_source: str


class SessionRepository(Protocol):
    async def init(self) -> None: ...

    async def close(self) -> None: ...

    async def save_session_memory(self, mem: SessionMemory) -> int: ...

    async def get_session_memories(self, project: str, limit: int = 3) -> list[SessionMemory]: ...

    async def duplicate_session_memories(self) -> list[tuple[str, int, list[int]]]: ...

    async def save_note(self, note: SessionNote) -> int: ...

    async def get_notes(self, project: str, limit: int = 10) -> list[SessionNote]: ...

    async def save_code_change(self, change: CodeChange) -> None: ...

    async def get_recent_changes(self, file_path: str, limit: int = 5) -> list[CodeChange]: ...

    async def save_session(
        self, session_id: str, agent: str, repo: str, *, context_payload: str = ""
    ) -> None: ...

    async def end_session(self, session_id: str) -> str | None: ...

    async def drain_pending(self) -> DrainResult: ...


class DecisionRepository(Protocol):
    async def close(self) -> None: ...

    async def save_decision(self, decision: Decision) -> None: ...

    async def add_decision(self, decision: Decision) -> Decision: ...

    async def next_decision_id(self) -> str: ...

    async def find_decisions_by_symbol(self, symbol_id: str) -> list[Decision]: ...

    async def find_decision_by_git_hash(
        self, git_hash: str, *, repo: str | None = None
    ) -> Decision | None: ...

    async def find_decisions_by_git_hash(self, git_hash: str) -> list[Decision]: ...

    async def find_decisions_by_repo(self, repo: str, limit: int = 20) -> list[Decision]: ...

    async def find_injectable(
        self, repo: str, file: str | Path | None = None
    ) -> InjectableDecisions: ...

    async def all_decisions(self) -> list[Decision]: ...

    async def latest_decision_ts(self) -> datetime | None: ...

    async def validation_stats(self, *, repo: str | None = None, threshold: float) -> dict: ...

    async def all_projects(self) -> list[str]: ...

    async def save_adr(self, adr: ADR) -> int: ...

    async def get_adrs(self, project: str, limit: int = 10) -> list[ADR]: ...


class ActivityRepository(Protocol):
    async def close(self) -> None: ...

    async def upsert_session(self, session: ActivitySession) -> None: ...

    async def upsert_event(self, event: ActivityEvent) -> None: ...

    async def get_cursor(self, *, harness: str, source_id: str) -> SourceCursor | None: ...

    async def replay_spooled_event(
        self, event: ActivityEvent, cursor: SourceCursor, *, byte_offset: int
    ) -> None: ...

    async def record_evidence_link(
        self,
        *,
        target_type: str,
        target_id: str,
        session_id: str,
        turn_id: str | None,
        event_id: str | None,
        relation: str,
    ) -> int: ...

    async def get_evidence_links(self, *, target_type: str, target_id: str) -> list[dict]: ...

    async def list_sessions(
        self,
        *,
        project: str | None = None,
        harness: str | None = None,
        limit: int,
        cursor: str | None = None,
    ) -> tuple[list[ActivitySession], str | None]: ...

    async def ingest_batch(
        self,
        sessions: list[ActivitySession],
        events: list[ActivityEvent],
        cursor: SourceCursor,
        *,
        byte_offset: int,
    ) -> int: ...

    async def search_messages(
        self,
        query: str,
        *,
        project: str | None = None,
        harness: str | None = None,
        limit: int = 10,
    ) -> list[dict]: ...

    async def list_session_events(self, session_id: str) -> list[ActivityEvent]: ...

    async def search_events(
        self, query: str, *, filters: ActivityFilters, limit: int, offset: int
    ) -> list[ActivityEvent]: ...

    async def activity_size_bytes(self) -> ActivitySize: ...

    async def add_commit_link(
        self, *, commit: str, session_id: str, event_id: str | None
    ) -> bool: ...

    async def get_session(self, session_id: str) -> dict | None: ...

    async def session_ids_for_transcript(self, path: str) -> list[str]: ...

    async def list_session_ids(self) -> list[str]: ...

    async def list_tool_events(self, session_id: str) -> list[dict]: ...

    async def find_commit_origins(self, commit: str) -> list[dict]: ...

    async def last_user_prompts(
        self, session_id: str, *, before: Any, limit: int = 3
    ) -> list[str]: ...

    async def recent_sessions(self, project: str, *, limit: int) -> list[RecentSession]: ...


class LessonRepository(Protocol):
    async def init(self) -> None: ...

    async def close(self) -> None: ...

    async def insert(self, lesson: LessonRecord) -> UUID: ...

    async def get(self, lesson_id: UUID) -> LessonRecord | None: ...

    async def get_by_source(self, source: str) -> LessonRecord | None: ...

    async def update(self, lesson: LessonRecord) -> None: ...

    async def search(
        self,
        query: str,
        *,
        kind: str | None = None,
        triggers: list[str] | None = None,
        limit: int = 5,
        abstention: bool = False,
    ) -> list[LessonRecord]: ...

    async def catalog(self) -> list[LessonHandle]: ...


class FailureRepository(Protocol):
    async def init(self) -> None: ...

    async def close(self) -> None: ...

    async def save_failure(self, failure: FailureRecord) -> int: ...

    async def get_recent_failures(
        self, project: str, limit: int = 10
    ) -> list[FailureRecord]: ...

    async def find_failures_by_tag(
        self, tag: str, *, project: str | None = None, limit: int = 10
    ) -> list[FailureRecord]: ...

    async def get_repeated_failures(
        self, project: str, *, min_occurrences: int = 2, limit: int = 10
    ) -> list[tuple[str, int]]: ...


class OutcomeRepository(Protocol):
    async def init(self) -> None: ...

    async def close(self) -> None: ...

    async def save_outcome(self, outcome: OutcomeRecord) -> int: ...

    async def get_outcomes_for_context(
        self, project: str, context: str, limit: int = 10
    ) -> list[OutcomeRecord]: ...

    async def find_outcomes_by_tag(
        self,
        tag: str,
        *,
        project: str | None = None,
        context: str | None = None,
        limit: int = 10,
    ) -> list[OutcomeRecord]: ...
