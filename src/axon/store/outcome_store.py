"""Postgres-backed OutcomeStore (dec-121 Phase 3 — retires data/outcomes.db).

Records expansion outcomes for context-aware recall. Same method surface as the
former aiosqlite store; only the backend changed. Like FailureStore it opens a
fresh connection per call because the expansion service drives it through
independent ``asyncio.run`` calls (an asyncpg pool is loop-bound).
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


class OutcomeRecord(BaseModel):
    project: str
    context: str
    summary: str
    outcome: str
    tags: list[str]
    id: int = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class OutcomeStore:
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
    async def save_outcome(self, outcome: OutcomeRecord) -> int:
        scope = require_scope()
        require_identity(record=False)
        check_project(scope.partition, outcome.project)
        con = await self._connect()
        try:
            async with con.transaction():
                await register_session(con, scope)
                return await con.fetchval(
                    "INSERT INTO outcome_record"
                    " (project, context, summary, outcome, tags_json, created_at,"
                    " identity_partition, origin_agent, origin_session, origin_commit,"
                    " source_session)"
                    " VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11) RETURNING id",
                    outcome.project, outcome.context, outcome.summary, outcome.outcome,
                    json.dumps(outcome.tags), outcome.created_at, *stamp(scope),
                )
        finally:
            await con.close()

    async def get_outcomes_for_context(
        self, project: str, context: str, limit: int = 10
    ) -> list[OutcomeRecord]:
        rows = await self._fetch(
            "SELECT * FROM outcome_record WHERE project = $1 AND context = $2"
            " AND identity_partition = $4"
            " ORDER BY created_at DESC LIMIT $3",
            project, context, limit, read_partition(),
        )
        return [self._row_to_outcome(row) for row in rows]

    async def find_outcomes_by_tag(
        self, tag: str, *, project: str | None = None,
        context: str | None = None, limit: int = 10,
    ) -> list[OutcomeRecord]:
        conditions: list[str] = ["identity_partition = $1"]
        params: list[object] = [read_partition()]
        if project is not None:
            params.append(project)
            conditions.append(f"project = ${len(params)}")
        if context is not None:
            params.append(context)
            conditions.append(f"context = ${len(params)}")
        params.append(self._tag_pattern(tag))
        conditions.append(f"tags_json LIKE ${len(params)}")
        params.append(limit)
        where_clause = " AND ".join(conditions)
        rows = await self._fetch(
            f"SELECT * FROM outcome_record WHERE {where_clause}"  # noqa: S608
            f" ORDER BY created_at DESC LIMIT ${len(params)}",
            *params,
        )
        return [self._row_to_outcome(row) for row in rows]

    async def _fetch(self, query: str, *params: object) -> list[asyncpg.Record]:
        con = await self._connect()
        try:
            return await con.fetch(query, *params)
        finally:
            await con.close()

    def _row_to_outcome(self, row: asyncpg.Record) -> OutcomeRecord:
        return OutcomeRecord(
            id=row["id"],
            project=row["project"],
            context=row["context"],
            # a row read with `SELECT *` has its origin: none, and the item is marked
            summary=marked(row["summary"], row),
            outcome=row["outcome"],
            tags=json.loads(row["tags_json"]),
            created_at=row["created_at"],
        )

    def _tag_pattern(self, tag: str) -> str:
        return f'%"{tag}"%'

    async def close(self) -> None:
        """No-op: connections are opened and closed per call."""
