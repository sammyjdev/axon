"""Postgres-backed SessionRepository (dec-121 step 3, wave 4). Plain columns;
a session memory with a session id is upserted on it (#187); other memory and
note inserts use ON CONFLICT natural-key dedup on a stored sha256 digest of the text
(not bare RETURNING id, F1.1a);
code_change/session use ON CONFLICT PK upsert; no SQLite-lock fallback."""
from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import asyncpg

from axon.identity import require_identity
from axon.provenance import (
    ORIGIN_UNKNOWN,
    check_existing,
    check_project,
    guard_refusals,
    read_partition,
    register_session,
    require_scope,
    stamp,
)
from axon.store._session_columns import (
    SESSION_MEMORY_SELECT,
    row_to_code_change,
    row_to_session_memory,
    row_to_session_note,
)
from axon.store.pg_migrations import bring_up_to_date
from axon.store.pool import create_pool
from axon.store.session_store import CodeChange, SessionMemory, SessionNote

if TYPE_CHECKING:
    from axon.store.opening import Store


def text_digest(text: str) -> str:
    """The content key of a note or a memory: the same on every backend, in Python."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


_MEMORY_SELECT = f"SELECT {', '.join(SESSION_MEMORY_SELECT)} FROM session_memory"  # noqa: S608

# A keyed row keeps one snapshot per kind, each the greatest by its own data, so
# the stored row does not depend on the order the snapshots arrive in. Parameters:
# $1 project, $2 summary, $3 raw_turns, $4 created_at, $5 session_id, $6 the digest
# of the summary, $7-$11 the partition and the origin (axon.provenance.stamp). A row of
# another project is never updated: the statement then returns no id. The partition is
# SET from the incoming row, so a row of another partition is a partition change that
# the guard of 0013 refuses (`partition_conflict`). The origin columns are never SET: a
# row keeps its first origin.
_UPSERT_COMPACT = """
INSERT INTO session_memory
    (project, summary, raw_turns, created_at, session_id, summary_digest,
     compact_summary, compact_created_at,
         identity_partition, origin_agent, origin_session, origin_commit, source_session)
VALUES ($1, $2, $3, $4, $5, $6, $2, $4, $7, $8, $9, $10, $11)
ON CONFLICT (session_id) WHERE session_id IS NOT NULL DO UPDATE SET
    identity_partition = EXCLUDED.identity_partition,
    compact_summary = CASE
        WHEN session_memory.compact_created_at IS NULL
          OR (EXCLUDED.compact_created_at, octet_length(EXCLUDED.compact_summary),
              EXCLUDED.compact_summary COLLATE "C")
             > (session_memory.compact_created_at,
                octet_length(session_memory.compact_summary),
                session_memory.compact_summary COLLATE "C")
        THEN EXCLUDED.compact_summary ELSE session_memory.compact_summary END,
    compact_created_at = CASE
        WHEN session_memory.compact_created_at IS NULL
          OR (EXCLUDED.compact_created_at, octet_length(EXCLUDED.compact_summary),
              EXCLUDED.compact_summary COLLATE "C")
             > (session_memory.compact_created_at,
                octet_length(session_memory.compact_summary),
                session_memory.compact_summary COLLATE "C")
        THEN EXCLUDED.compact_created_at ELSE session_memory.compact_created_at END
WHERE session_memory.project = EXCLUDED.project
RETURNING id
"""

_NEWER_DIGEST = """
        session_memory.digest_created_at IS NULL
          OR (EXCLUDED.digest_created_at, octet_length(EXCLUDED.digest_summary),
              EXCLUDED.digest_summary COLLATE "C", EXCLUDED.digest_raw_turns)
             > (session_memory.digest_created_at,
                octet_length(session_memory.digest_summary),
                session_memory.digest_summary COLLATE "C",
                session_memory.digest_raw_turns)"""

_UPSERT_DIGEST = f"""
INSERT INTO session_memory
    (project, summary, raw_turns, created_at, session_id, summary_digest,
     digest_summary, digest_raw_turns, digest_created_at,
         identity_partition, origin_agent, origin_session, origin_commit, source_session)
VALUES ($1, $2, $3, $4, $5, $6, $2, $3, $4, $7, $8, $9, $10, $11)
ON CONFLICT (session_id) WHERE session_id IS NOT NULL DO UPDATE SET
    identity_partition = EXCLUDED.identity_partition,
    digest_summary = CASE WHEN {_NEWER_DIGEST}
        THEN EXCLUDED.digest_summary ELSE session_memory.digest_summary END,
    digest_raw_turns = CASE WHEN {_NEWER_DIGEST}
        THEN EXCLUDED.digest_raw_turns ELSE session_memory.digest_raw_turns END,
    digest_created_at = CASE WHEN {_NEWER_DIGEST}
        THEN EXCLUDED.digest_created_at ELSE session_memory.digest_created_at END
WHERE session_memory.project = EXCLUDED.project
RETURNING id
"""  # noqa: S608 - only the constant condition above is interpolated

# The visible snapshot, read from the two kept ones alone: the digest when there
# is no compact summary, or when it is both later and at least as large.
_DIGEST_SHOWN = """(compact_created_at IS NULL OR (
        digest_created_at IS NOT NULL
        AND digest_created_at > compact_created_at
        AND octet_length(digest_summary) >= octet_length(compact_summary)))"""

_SHOW_PICK = f"""
UPDATE session_memory SET
    summary = CASE WHEN {_DIGEST_SHOWN} THEN digest_summary ELSE compact_summary END,
    raw_turns = CASE WHEN {_DIGEST_SHOWN} THEN digest_raw_turns ELSE 0 END,
    created_at = CASE WHEN {_DIGEST_SHOWN} THEN digest_created_at ELSE compact_created_at END
WHERE session_id = $1 AND project = $2
RETURNING summary
"""  # noqa: S608 - only the constant condition above is interpolated


class PostgresSessionRepository:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._pool: asyncpg.Pool | None = None
        self._pool_lock = asyncio.Lock()
        self._open_first: Callable[[], Awaitable[None]] | None = None

    def bind_store(self, store: Store) -> None:
        """Let the store that owns this open the database before the first connection."""
        self._open_first = store.ready

    async def _ensure_pool(self) -> asyncpg.Pool:
        if self._pool is None:
            async with self._pool_lock:
                if self._pool is None:
                    if self._open_first is not None:
                        await self._open_first()
                    self._pool = await create_pool(self._dsn, min_size=1, max_size=5)
        return self._pool

    async def ensure_schema(self) -> None:
        # Delegate to the versioned Postgres migration runner (MS-4 / #30). The
        # session baseline DDL is migration 0001; applying it is idempotent so
        # repeated calls and pre-existing tables are safe.
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            await bring_up_to_date(con)

    @guard_refusals
    async def save_session_memory(self, mem: SessionMemory) -> int:
        scope = require_scope()
        require_identity(record=False)
        check_project(scope.partition, mem.project)
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            await register_session(con, scope)
            if mem.session_id is not None:
                return await self._upsert_session_memory(con, mem)
            new_id = await con.fetchval(
                "INSERT INTO session_memory"
                " (project, summary, raw_turns, created_at, summary_digest,"
                " identity_partition, origin_agent, origin_session, origin_commit, source_session)"
                " VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)"
                " ON CONFLICT (project, summary_digest, raw_turns, created_at)"
                " WHERE session_id IS NULL DO NOTHING"
                " RETURNING id",
                mem.project, mem.summary, mem.raw_turns, mem.created_at,
                text_digest(mem.summary), *stamp(scope),
            )
            if new_id is None:
                found = await con.fetchrow(
                    "SELECT id, identity_partition, origin_agent FROM session_memory"
                    " WHERE project=$1 AND summary_digest=$2 AND raw_turns=$3"
                    " AND created_at=$4 AND session_id IS NULL",
                    mem.project, text_digest(mem.summary), mem.raw_turns, mem.created_at,
                )
                check_existing(found, scope.partition)
                new_id = found["id"] if found else None
            return new_id

    async def _upsert_session_memory(
        self, con: asyncpg.Connection, mem: SessionMemory
    ) -> int:
        """One row per session id; a compact summary is a snapshot with no turns."""
        scope = require_scope()
        require_identity(record=False)
        check_project(scope.partition, mem.project)
        statement = _UPSERT_COMPACT if mem.raw_turns == 0 else _UPSERT_DIGEST
        async with con.transaction():
            await register_session(con, scope)
            row_id = await con.fetchval(
                statement,
                mem.project, mem.summary, mem.raw_turns, mem.created_at, mem.session_id,
                text_digest(mem.summary), *stamp(scope, source_session=mem.session_id),
            )
            if row_id is not None:
                shown = await con.fetchval(_SHOW_PICK, mem.session_id, mem.project)
                await con.execute(
                    "UPDATE session_memory SET summary_digest = $2 WHERE id = $1",
                    row_id, text_digest(shown),
                )
                return row_id
            # the session id belongs to another project's row, which stays as it is
            found = await con.fetchrow(
                "SELECT id, identity_partition, origin_agent FROM session_memory"
                " WHERE session_id=$1", mem.session_id
            )
            check_existing(found, scope.partition)
            return found["id"] if found else None

    async def get_session_memories(self, project: str, limit: int = 3) -> list[SessionMemory]:
        partition = read_partition()
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                f"{_MEMORY_SELECT} WHERE project=$1 AND identity_partition = $3"
                " ORDER BY created_at DESC, id DESC LIMIT $2",
                project, limit, partition,
            )
        return [row_to_session_memory(r) for r in rows]

    async def duplicate_session_memories(self) -> list[tuple[str, int, list[int]]]:
        """(project, kept id, extra ids) per group of rows with no session id that
        share project, raw_turns and the exact summary text. Reads only: such a
        row says nothing reliable about which session wrote it (#187)."""
        partition = read_partition()
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                "SELECT project, array_agg(id ORDER BY created_at DESC, id DESC) AS ids"
                " FROM session_memory WHERE session_id IS NULL AND identity_partition = $1"
                " GROUP BY project, raw_turns, summary HAVING count(*) > 1"
                " ORDER BY project, min(id)",
                partition,
            )
        return [(r["project"], r["ids"][0], list(r["ids"][1:])) for r in rows]

    @guard_refusals
    async def save_note(self, note: SessionNote) -> int:
        scope = require_scope()
        require_identity(record=False)
        check_project(scope.partition, note.project)
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            await register_session(con, scope)
            new_id = await con.fetchval(
                "INSERT INTO session_note (project, body, created_at, body_digest,"
                " identity_partition, origin_agent, origin_session, origin_commit, source_session)"
                " VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)"
                " ON CONFLICT (project, body_digest, created_at) DO NOTHING"
                " RETURNING id",
                note.project, note.body, note.created_at, text_digest(note.body),
                *stamp(scope),
            )
            if new_id is None:
                found = await con.fetchrow(
                    "SELECT id, identity_partition, origin_agent FROM session_note"
                    " WHERE project=$1 AND body_digest=$2 AND created_at=$3",
                    note.project, text_digest(note.body), note.created_at,
                )
                check_existing(found, scope.partition)
                new_id = found["id"] if found else None
            return new_id

    async def get_notes(self, project: str, limit: int = 10) -> list[SessionNote]:
        partition = read_partition()
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                "SELECT id, project, body, created_at, origin_agent FROM session_note"
                " WHERE project=$1 AND identity_partition = $3"
                " ORDER BY created_at DESC LIMIT $2",
                project, limit, partition,
            )
        return [row_to_session_note(r) for r in rows]

    @guard_refusals
    async def save_code_change_inner(self, change: CodeChange) -> None:
        scope = require_scope()
        require_identity(record=False)
        pool = await self._ensure_pool()
        async with pool.acquire() as con, con.transaction():
            await register_session(con, scope)
            await con.execute(
                "INSERT INTO code_change"
                " (commit_hash, file_path, diff_summary, why, changed_at,"
                " identity_partition, origin_agent, origin_session, origin_commit, source_session)"
                " VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)"
                " ON CONFLICT (commit_hash, file_path) DO UPDATE SET"
                " identity_partition=excluded.identity_partition,"
                " diff_summary=excluded.diff_summary, why=excluded.why,"
                " changed_at=excluded.changed_at",
                change.commit_hash, change.file_path, change.diff_summary, change.why,
                change.changed_at, *stamp(scope, commit=change.commit_hash),
            )

    async def save_code_change(self, change: CodeChange) -> None:
        await self.save_code_change_inner(change)

    async def get_recent_changes(self, file_path: str, limit: int = 5) -> list[CodeChange]:
        partition = read_partition()
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                "SELECT commit_hash, file_path, diff_summary, why, changed_at, origin_agent"
                " FROM code_change"
                " WHERE file_path=$1 AND identity_partition = $3"
                " ORDER BY changed_at DESC LIMIT $2",
                file_path, limit, partition,
            )
        return [row_to_code_change(r) for r in rows]

    @guard_refusals
    async def save_session(
        self, session_id: str, agent: str, repo: str, *, context_payload: str = ""
    ) -> None:
        scope = require_scope()
        require_identity(record=False)
        check_project(scope.partition, repo)
        pool = await self._ensure_pool()
        async with pool.acquire() as con, con.transaction():
            await register_session(con, scope)
            await con.execute(
                "INSERT INTO sessions"
                " (id, agent, repo, started_at, ended_at, context_payload,"
                " identity_partition, origin_agent, origin_session, origin_commit, source_session)"
                " VALUES ($1, $2, $3, $4, NULL, $5, $6, $7, $8, $9, $10)"
                " ON CONFLICT (id) DO UPDATE SET identity_partition=excluded.identity_partition,"
                " agent=excluded.agent, repo=excluded.repo,"
                " context_payload=excluded.context_payload",
                session_id, agent, repo, datetime.now(UTC),
                json.dumps({"recall": context_payload}), *stamp(scope),
            )

    @guard_refusals
    async def end_session(self, session_id: str) -> str | None:
        scope = require_scope()
        require_identity(record=False)
        pool = await self._ensure_pool()
        async with pool.acquire() as con, con.transaction():
            # a session of another partition, or a legacy one, stays as it is
            found = await con.fetchrow(
                "SELECT identity_partition, origin_agent FROM sessions WHERE id=$1 FOR UPDATE",
                session_id,
            )
            check_existing(found, scope.partition)
            return await con.fetchval(
                "WITH upd AS ("
                " UPDATE sessions SET ended_at=$1 WHERE id=$2 AND ended_at IS NULL"
                " RETURNING repo)"
                " SELECT repo FROM upd"
                " UNION ALL"
                " SELECT repo FROM sessions WHERE id=$2 AND NOT EXISTS (SELECT 1 FROM upd)"
                " LIMIT 1",
                datetime.now(UTC), session_id,
            )

    async def all_memories(self) -> list[SessionMemory]:
        partition = read_partition()
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                f"{_MEMORY_SELECT} WHERE identity_partition = $1 ORDER BY created_at, id",
                partition,
            )
        return [row_to_session_memory(r) for r in rows]

    async def all_notes(self) -> list[SessionNote]:
        partition = read_partition()
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                "SELECT id, project, body, created_at, origin_agent FROM session_note"
                " WHERE identity_partition = $1 ORDER BY created_at",
                partition,
            )
        return [row_to_session_note(r) for r in rows]

    async def all_code_changes(self) -> list[CodeChange]:
        partition = read_partition()
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                "SELECT commit_hash, file_path, diff_summary, why, changed_at, origin_agent"
                " FROM code_change WHERE identity_partition = $1 ORDER BY changed_at",
                partition,
            )
        return [row_to_code_change(r) for r in rows]

    async def all_sessions(self) -> list[dict]:
        partition = read_partition()
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                "SELECT id, agent, repo, started_at, ended_at, context_payload, origin_agent"
                " FROM sessions WHERE identity_partition = $1 ORDER BY started_at",
                partition,
            )
        # a session with no declared origin carries the mark in its own key
        return [
            {
                **{k: v for k, v in r.items() if k != "origin_agent"},
                **({} if r["origin_agent"] else {"origin": ORIGIN_UNKNOWN}),
            }
            for r in rows
        ]

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.close()
            self._pool = None
