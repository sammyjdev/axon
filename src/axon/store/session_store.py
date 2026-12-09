import asyncio
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, Field, field_validator

from axon.core.decision import Decision
from axon.identity import IdentityMissingError, require_identity
from axon.store.pending import DrainResult, _pending_paths
from axon.store.session_id import normalize_session_id

if TYPE_CHECKING:
    from axon.store.opening import Store

    # pg_decision_repository imports ADR from this module.
    from axon.store.pg_decision_repository import InjectableDecisions


class ADR(BaseModel):
    project: str
    title: str
    context: str
    decision: str
    rationale: str
    # Default is "llm-inferred" (fail-closed) to prevent laundering machine text as human.
    provenance: Literal["human", "llm-inferred"] = "llm-inferred"
    id: int = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


# Rendered by every ADR consumer when provenance != "human". Deliberately worded as
# "not confirmed" rather than "written by an LLM": rows that predate the provenance
# column were backfilled to llm-inferred, and some of those were genuinely human
# authored. This sentence is true of every row it appears on.
ADR_INFERRED_NOTICE = (
    "**Origem:** não confirmado como autoria humana - tratado como inferido por LLM (dec-110)."
)


class SessionMemory(BaseModel):
    project: str
    summary: str
    raw_turns: int
    id: int = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    # the harness session: with one, the repository keeps a single row for it
    session_id: str | None = None

    @field_validator("session_id", mode="before")
    @classmethod
    def _normalized_session_id(cls, value: object) -> str | None:
        return normalize_session_id(value)


class SessionNote(BaseModel):
    project: str
    body: str
    id: int = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class CodeChange(BaseModel):
    commit_hash: str
    file_path: str
    diff_summary: str
    why: str = ""
    changed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class SessionStore:
    def __init__(self, db_path: str | Path = "./data/axon.db") -> None:
        # db_path is retained for call-site compatibility; the relational
        # backend is Postgres-only (dec-121 Phase 3) and ignores it.
        self._path = str(db_path)
        self._repo_init_lock = asyncio.Lock()
        self._decision_repo = None
        self._session_repo = None
        self.bound_store: Store | None = None

    def bind_store(self, store: "Store") -> None:
        """Serve from the repositories of a store that `open_store` made."""
        self.bound_store = store

    async def init(self) -> None:
        """No-op: the Postgres repositories ensure their own schema lazily on
        first access (see _decisions/_sessions)."""

    # ── ADR ──────────────────────────────────────────────────────────────────

    async def _save_adr_inner(self, adr: ADR) -> int:
        return await (await self._decisions()).save_adr_inner(adr)

    async def save_adr(self, adr: ADR) -> int:
        return await self._save_adr_inner(adr)

    async def get_adrs(self, project: str, limit: int = 10) -> list[ADR]:
        repo = await self._decisions()
        return await repo.get_adrs(project, limit)

    # ── Session Memory ────────────────────────────────────────────────────────

    async def save_session_memory(self, mem: SessionMemory) -> int:
        repo = await self._sessions()
        return await repo.save_session_memory(mem)

    async def get_session_memories(self, project: str, limit: int = 3) -> list[SessionMemory]:
        repo = await self._sessions()
        return await repo.get_session_memories(project, limit)

    async def duplicate_session_memories(self) -> list[tuple[str, int, list[int]]]:
        repo = await self._sessions()
        return await repo.duplicate_session_memories()

    # ── Session Note ──────────────────────────────────────────────────────────

    async def save_note(self, note: SessionNote) -> int:
        repo = await self._sessions()
        return await repo.save_note(note)

    async def get_notes(self, project: str, limit: int = 10) -> list[SessionNote]:
        repo = await self._sessions()
        return await repo.get_notes(project, limit)

    # ── Code Change ───────────────────────────────────────────────────────────

    async def _save_code_change_inner(self, change: CodeChange) -> None:
        """Thin delegator kept for monkeypatch-based tests."""
        return await (await self._sessions()).save_code_change_inner(change)

    async def save_code_change(self, change: CodeChange) -> None:
        # Thin delegation: transient PG errors propagate to the caller (e.g. the
        # commit hook), which owns retry/logging. They are not swallowed here.
        repo = await self._sessions()
        await repo.save_code_change(change)

    async def get_recent_changes(self, file_path: str, limit: int = 5) -> list[CodeChange]:
        repo = await self._sessions()
        return await repo.get_recent_changes(file_path, limit)

    # ── Decisions ─────────────────────────────────────────────────────────────

    async def _decisions(self):
        if self._decision_repo is None and self.bound_store is not None:
            self._decision_repo = self.bound_store.decisions
        if self._decision_repo is None:
            async with self._repo_init_lock:
                if self._decision_repo is None:
                    from axon.config.runtime import load_runtime_config
                    from axon.store.pg_decision_repository import PostgresDecisionRepository

                    repo = PostgresDecisionRepository(load_runtime_config().pg_url)
                    await repo.ensure_schema()
                    self._decision_repo = repo
        return self._decision_repo

    async def _sessions(self):
        if self._session_repo is None and self.bound_store is not None:
            self._session_repo = self.bound_store.session_rows
        if self._session_repo is None:
            async with self._repo_init_lock:
                if self._session_repo is None:
                    from axon.config.runtime import load_runtime_config
                    from axon.store.pg_session_repository import PostgresSessionRepository

                    repo = PostgresSessionRepository(load_runtime_config().pg_url)
                    await repo.ensure_schema()
                    self._session_repo = repo
        return self._session_repo

    async def save_decision(self, decision: Decision) -> None:
        repo = await self._decisions()
        return await repo.save_decision(decision)

    async def add_decision(self, decision: Decision) -> Decision:
        """Insert a new decision; returns it under the id it was stored with."""
        repo = await self._decisions()
        return await repo.add_decision(decision)

    async def find_decisions_by_symbol(self, symbol_id: str) -> list[Decision]:
        repo = await self._decisions()
        return await repo.find_decisions_by_symbol(symbol_id)

    async def find_decision_by_git_hash(
        self, git_hash: str, *, repo: str | None = None
    ) -> Decision | None:
        decision_repo = await self._decisions()
        return await decision_repo.find_decision_by_git_hash(git_hash, repo=repo)

    async def find_decisions_by_git_hash(self, git_hash: str) -> list[Decision]:
        decision_repo = await self._decisions()
        return await decision_repo.find_decisions_by_git_hash(git_hash)

    async def find_decisions_by_repo(self, repo: str, limit: int = 20) -> list[Decision]:
        decision_repo = await self._decisions()
        return await decision_repo.find_decisions_by_repo(repo, limit)

    async def find_injectable(
        self, repo: str, file: str | Path | None = None
    ) -> "InjectableDecisions":
        """Active decisions for ``repo``, plus the repo-wide draft count.

        ``file`` selects decisions whose stored path matches exactly. The
        decision repository owns the query; this is the store facade the brief
        calls.
        """
        decision_repo = await self._decisions()
        return await decision_repo.find_injectable(repo, file)

    async def all_decisions(self) -> list[Decision]:
        decision_repo = await self._decisions()
        return await decision_repo.all_decisions()

    async def latest_decision_ts(self) -> datetime | None:
        decision_repo = await self._decisions()
        return await decision_repo.latest_decision_ts()

    async def validation_stats(self, *, repo: str | None = None, threshold: float) -> dict:
        decision_repo = await self._decisions()
        return await decision_repo.validation_stats(repo=repo, threshold=threshold)

    async def all_projects(self) -> list[str]:
        decision_repo = await self._decisions()
        return await decision_repo.all_projects()

    async def save_session(
        self, session_id: str, agent: str, repo: str, *, context_payload: str = ""
    ) -> None:
        sess = await self._sessions()
        return await sess.save_session(session_id, agent, repo, context_payload=context_payload)

    async def end_session(self, session_id: str) -> str | None:
        """Mark a session ended; return its repo, or None if the id is unknown."""
        sess = await self._sessions()
        return await sess.end_session(session_id)

    async def next_decision_id(self) -> str:
        """Return the next sequential decision id (dec-NNN, zero-padded)."""
        repo = await self._decisions()
        return await repo.next_decision_id()

    async def close(self) -> None:
        if self._decision_repo is not None and hasattr(self._decision_repo, "close"):
            await self._decision_repo.close()
        if self._session_repo is not None and hasattr(self._session_repo, "close"):
            await self._session_repo.close()
        if self.bound_store is not None:
            self._decision_repo = self._session_repo = None
            await self.bound_store.close()

    async def drain_pending(self) -> DrainResult:
        """Drain ``.axon/pending/`` into the DB (dec-112).

        Each payload is dispatched to its kind-specific writer. Retryable
        DB errors leave the file in place; malformed files are quarantined.
        A payload is stored with the partition and the origin it was spooled
        under; one without them, or of another partition, is quarantined
        (`origin_missing`, `partition_mismatch`) and nothing of it is stored.
        Returns the structured drain result.
        """
        from axon import provenance
        from axon.store.pending import drain_pending as _drain

        # before any file is read, so a refusal moves and quarantines nothing
        provenance.require_scope()
        require_identity()
        paths = _pending_paths()

        async def sink(payload: dict) -> None:
            scope = provenance.scope_from_payload(payload)
            with provenance.replaying(scope):
                await _store(payload)

        async def _store(payload: dict) -> None:
            kind = payload.get("kind")
            if kind == "code_change":
                await (await self._sessions()).save_code_change_inner(
                    CodeChange(
                        commit_hash=payload["commit_hash"],
                        file_path=payload["file_path"],
                        diff_summary=payload["diff_summary"],
                        why=payload.get("why", ""),
                        changed_at=datetime.fromisoformat(payload["changed_at"]),
                    )
                )
            elif kind == "adr":
                await (await self._decisions()).save_adr_inner(
                    ADR(
                        project=payload["project"],
                        title=payload["title"],
                        context=payload["context"],
                        decision=payload["decision"],
                        rationale=payload["rationale"],
                        created_at=datetime.fromisoformat(payload["created_at"]),
                    )
                )
            elif kind == "session_memory":
                await (await self._sessions()).save_session_memory(
                    SessionMemory(
                        project=payload["project"],
                        summary=payload["summary"],
                        raw_turns=payload["raw_turns"],
                        created_at=datetime.fromisoformat(payload["created_at"]),
                        # the model normalizes it: a malformed key drains unkeyed
                        session_id=payload.get("session_id"),
                    )
                )
            else:
                raise ValueError(f"unknown payload kind: {kind!r}")

        def is_retryable(exc: Exception) -> bool:
            # a declaration lost mid-drain leaves the payload where it is
            if isinstance(exc, OSError | IdentityMissingError):
                return True
            try:
                import asyncpg

                if isinstance(
                    exc,
                    (
                        asyncpg.PostgresConnectionError,
                        asyncpg.CannotConnectNowError,
                        asyncpg.TooManyConnectionsError,
                        # a bounded migration wait (55P03): try again later
                        asyncpg.exceptions.LockNotAvailableError,
                    ),
                ):
                    return True
            except ImportError:
                pass
            return False

        return await _drain(paths, sink=sink, is_retryable=is_retryable)
