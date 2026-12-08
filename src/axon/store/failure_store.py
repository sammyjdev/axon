"""Postgres-backed FailureStore (dec-121 Phase 3 — retires data/failures.db).

Records operation failures for the expansion subsystem's diagnostics. Same
method surface as the former aiosqlite store; only the backend changed.

Uses a fresh connection per call (no persistent pool): the expansion service
drives these stores through independent ``asyncio.run`` calls, and an asyncpg
pool is bound to the loop that created it, so a pool could not be reused across
those calls. The store is low-traffic, so per-call connect is the simple fit.
"""
from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import asyncpg
from pydantic import BaseModel, Field

from axon.identity import require_identity
from axon.provenance import (
    check_project,
    guard_refusals,
    marked,
    read_partition,
    register_session,
    require_scope,
    stamp,
)
from axon.store.pg_migrations import migrate_database

if TYPE_CHECKING:
    from axon.store.opening import Store


class FailureRecord(BaseModel):
    project: str
    operation: str
    error_message: str
    probable_cause: str
    tags: list[str]
    id: int = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class FailureStore:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._open_first: Callable[[], Awaitable[None]] | None = None

    def bind_store(self, store: Store) -> None:
        """Let the store that owns this open the database before the first connection."""
        self._open_first = store.ready

    async def init(self) -> None:
        if self._open_first is not None:
            await self._open_first()
        else:
            await migrate_database(self._dsn)

    async def _connect(self) -> asyncpg.Connection:
        if self._open_first is not None:
            await self._open_first()
        return await asyncpg.connect(self._dsn)

    @guard_refusals
    async def save_failure(self, failure: FailureRecord) -> int:
        scope = require_scope()
        require_identity(record=False)
        check_project(scope.partition, failure.project)
        con = await self._connect()
        try:
            async with con.transaction():
                await register_session(con, scope)
                return await con.fetchval(
                    "INSERT INTO failure_record"
                    " (project, operation, error_message, probable_cause, tags_json, created_at,"
                    " identity_partition, origin_agent, origin_session, origin_commit,"
                    " source_session)"
                    " VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11) RETURNING id",
                    failure.project, failure.operation, failure.error_message,
                    failure.probable_cause, json.dumps(failure.tags), failure.created_at,
                    *stamp(scope),
                )
        finally:
            await con.close()

    async def get_recent_failures(self, project: str, limit: int = 10) -> list[FailureRecord]:
        rows = await self._fetch(
            "SELECT * FROM failure_record WHERE project = $1 AND identity_partition = $3"
            " ORDER BY created_at DESC LIMIT $2",
            project, limit, read_partition(),
        )
        return [self._row_to_failure(row) for row in rows]

    async def find_failures_by_tag(
        self, tag: str, *, project: str | None = None, limit: int = 10
    ) -> list[FailureRecord]:
        if project is None:
            rows = await self._fetch(
                "SELECT * FROM failure_record WHERE tags_json LIKE $1"
                " AND identity_partition = $3"
                " ORDER BY created_at DESC LIMIT $2",
                self._tag_pattern(tag), limit, read_partition(),
            )
        else:
            rows = await self._fetch(
                "SELECT * FROM failure_record WHERE project = $1 AND tags_json LIKE $2"
                " AND identity_partition = $4"
                " ORDER BY created_at DESC LIMIT $3",
                project, self._tag_pattern(tag), limit, read_partition(),
            )
        return [self._row_to_failure(row) for row in rows]

    async def get_repeated_failures(
        self, project: str, *, min_occurrences: int = 2, limit: int = 10
    ) -> list[tuple[str, int]]:
        rows = await self._fetch(
            "SELECT probable_cause, COUNT(*) AS occurrences,"
            # a cause any of whose rows has no declared origin is delivered marked
            " bool_and(origin_agent IS NOT NULL) AS origin_agent"
            " FROM failure_record WHERE project = $1 AND identity_partition = $4"
            " GROUP BY probable_cause"
            " HAVING COUNT(*) >= $2"
            " ORDER BY occurrences DESC, probable_cause ASC LIMIT $3",
            project, min_occurrences, limit, read_partition(),
        )
        return [
            (marked(str(row["probable_cause"]), row), int(row["occurrences"])) for row in rows
        ]

    async def _fetch(self, query: str, *params: object) -> list[asyncpg.Record]:
        con = await self._connect()
        try:
            return await con.fetch(query, *params)
        finally:
            await con.close()

    def _row_to_failure(self, row: asyncpg.Record) -> FailureRecord:
        return FailureRecord(
            id=row["id"],
            project=row["project"],
            operation=row["operation"],
            # a row read with `SELECT *` has its origin: none, and the item is marked
            error_message=marked(row["error_message"], row),
            probable_cause=row["probable_cause"],
            tags=json.loads(row["tags_json"]),
            created_at=row["created_at"],
        )

    def _tag_pattern(self, tag: str) -> str:
        return f'%"{tag}"%'

    async def close(self) -> None:
        """No-op: connections are opened and closed per call."""
