"""Postgres-backed DecisionRepository (dec-121 step 3, wave 3).

decisions.frontmatter is JSONB (GIN-indexed); find_* use native operators.
ADR insert uses RETURNING id (Postgres has no lastrowid). judged/validation_score
live in frontmatter and round-trip as real JSON values. No SQLite-lock fallback.
"""
from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

import asyncpg

from axon.core.decision import Decision
from axon.identity import require_identity
from axon.provenance import (
    check_existing,
    check_project,
    guard_refusals,
    marked,
    read_partition,
    register_session,
    require_scope,
    stamp,
)
from axon.store.pg_migrations import bring_up_to_date
from axon.store.pool import create_pool
from axon.store.session_store import ADR

if TYPE_CHECKING:
    from axon.store.opening import Store

#: Advisory lock key that serialises new-decision inserts ("axondec1").
_DECISION_ID_LOCK = 0x61786F6E64656331


def _decision(row: asyncpg.Record) -> Decision:
    """The decision of a row; marked `[origin unknown]` when it has no declared origin
    (model_copy: the mark may take the summary past its maximum length)."""
    decision = Decision(**row["frontmatter"])
    if row["origin_agent"]:
        return decision
    return decision.model_copy(update={"summary": marked(decision.summary, row)})


@dataclass(frozen=True)
class InjectableDecisions:
    """Active decisions a brief or edit hook may inject, plus the draft count.

    ``draft_count`` is repo-wide. ``file`` filters only ``active``: a draft is
    counted, never returned, and a path matches a stored ``files`` entry exactly.
    """

    active: list[Decision]
    draft_count: int


async def _next_id(con: asyncpg.Connection) -> str:
    value = await con.fetchval(
        "SELECT COALESCE(MAX(CAST(SUBSTRING(id FROM 5) AS INTEGER)), 0)"
        " FROM decisions WHERE id LIKE 'dec-%'"
    )
    return f"dec-{(value or 0) + 1:03d}"


def _fold_digest(text: str | None) -> str:
    """`axon.store.memory.fold_digest`, imported here (memory imports this module)."""
    from axon.store.memory import fold_digest

    return fold_digest(text)


async def _init_conn(conn: asyncpg.Connection) -> None:
    # Return jsonb as Python dicts (and accept dicts on write).
    await conn.set_type_codec(
        "jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog"
    )


class PostgresDecisionRepository:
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
                    self._pool = await create_pool(
                        self._dsn, init=_init_conn, min_size=1, max_size=5
                    )
        return self._pool

    async def ensure_schema(self) -> None:
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            await bring_up_to_date(con)

    @guard_refusals
    async def save_decision(self, decision: Decision) -> None:
        scope = require_scope()
        require_identity(record=False)
        check_project(scope.partition, decision.repo)
        pool = await self._ensure_pool()
        async with pool.acquire() as con, con.transaction():
            await register_session(con, scope)
            # an update keeps the row's first origin: the origin columns are never SET. The
            # partition is, so a decision id of another partition is refused by the guard
            # of 0013 (`partition_conflict`), and a legacy one too (`legacy_read_only`).
            await con.execute(
                """
                INSERT INTO decisions
                    (id, frontmatter, body, vault_path, created_at,
                    identity_partition, origin_agent, origin_session, origin_commit, source_session,
                    fold_digest)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
                ON CONFLICT (id) DO UPDATE SET
                    identity_partition=excluded.identity_partition,
                    frontmatter=excluded.frontmatter, body=excluded.body,
                    vault_path=excluded.vault_path, created_at=excluded.created_at,
                    fold_digest=excluded.fold_digest
                """,
                decision.id, decision.model_dump(mode="json"), decision.summary,
                None, decision.timestamp, *stamp(scope, commit=decision.git_hash),
                _fold_digest(decision.summary),
            )

    async def find_decisions_by_symbol(self, symbol_id: str) -> list[Decision]:
        partition = read_partition()
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                "SELECT frontmatter, origin_agent FROM decisions"
                " WHERE EXISTS (SELECT 1 FROM jsonb_array_elements_text(frontmatter->'symbols') v"
                "               WHERE v = $1) AND identity_partition = $2"
                " ORDER BY created_at DESC",
                symbol_id, partition,
            )
        return [_decision(r) for r in rows]

    async def find_decision_by_git_hash(
        self, git_hash: str, *, repo: str | None = None
    ) -> Decision | None:
        params: list = [git_hash, read_partition()]
        pool = await self._ensure_pool()
        sql = (
            "SELECT frontmatter, origin_agent FROM decisions WHERE frontmatter->>'git_hash' = $1"
            " AND identity_partition = $2"
        )
        if repo is not None:
            params.append(repo)
            sql += " AND frontmatter->>'repo' = $3"
        sql += " ORDER BY created_at DESC LIMIT 1"
        async with pool.acquire() as con:
            rows = await con.fetch(sql, *params)
        if not rows:
            return None
        return _decision(rows[0])

    async def find_decisions_by_git_hash(self, git_hash: str) -> list[Decision]:
        partition = read_partition()
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                "SELECT frontmatter, origin_agent FROM decisions"
                " WHERE frontmatter->>'git_hash' = $1"
                " AND identity_partition = $2 ORDER BY created_at",
                git_hash, partition,
            )
        return [_decision(r) for r in rows]

    async def find_decisions_by_repo(self, repo: str, limit: int = 20) -> list[Decision]:
        partition = read_partition()
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                "SELECT frontmatter, origin_agent FROM decisions WHERE frontmatter->>'repo' = $1"
                " AND identity_partition = $3 ORDER BY created_at DESC LIMIT $2",
                repo, limit, partition,
            )
        return [_decision(r) for r in rows]

    async def find_injectable(
        self, repo: str, file: str | Path | None = None
    ) -> InjectableDecisions:
        """Active decisions for ``repo``, newest first, and the draft count.

        ``file`` is a repo-relative path. When it is set, a decision is included
        only when one stored ``files`` entry equals ``Path(file).as_posix()``
        exactly (CTX-01, CTX-02). Drafts, superseded and deprecated rows stay
        out of ``active``. The draft count ignores ``file``.
        """
        partition = read_partition()
        pool = await self._ensure_pool()
        file_key = None if file is None else Path(file).as_posix()
        async with pool.acquire() as con:
            if file_key is None:
                rows = await con.fetch(
                    "SELECT frontmatter, origin_agent FROM decisions"
                    " WHERE frontmatter->>'repo' = $1 AND identity_partition = $2"
                    " AND frontmatter->>'status' = 'active'"
                    " ORDER BY created_at DESC, id DESC",
                    repo, partition,
                )
            else:
                rows = await con.fetch(
                    "SELECT frontmatter, origin_agent FROM decisions"
                    " WHERE frontmatter->>'repo' = $1 AND identity_partition = $3"
                    " AND frontmatter->>'status' = 'active'"
                    " AND EXISTS ("
                    "   SELECT 1 FROM jsonb_array_elements_text("
                    "     CASE WHEN jsonb_typeof(frontmatter->'files') = 'array'"
                    "          THEN frontmatter->'files' ELSE '[]'::jsonb END"
                    "   ) AS entry(path) WHERE entry.path = $2"
                    " )"
                    " ORDER BY created_at DESC, id DESC",
                    repo,
                    file_key,
                    partition,
                )
            draft_count = await con.fetchval(
                "SELECT COUNT(*)::int FROM decisions"
                " WHERE frontmatter->>'repo' = $1 AND identity_partition = $2"
                " AND frontmatter->>'status' = 'draft'",
                repo, partition,
            )
        return InjectableDecisions(
            active=[_decision(row) for row in rows],
            draft_count=int(draft_count or 0),
        )

    async def all_decisions(self) -> list[Decision]:
        partition = read_partition()
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                "SELECT frontmatter, origin_agent FROM decisions WHERE identity_partition = $1"
                " ORDER BY created_at",
                partition,
            )
        return [_decision(r) for r in rows]

    async def latest_decision_ts(self) -> datetime | None:
        partition = read_partition()
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            return await con.fetchval(
                "SELECT MAX(created_at) FROM decisions WHERE identity_partition = $1", partition
            )

    async def validation_stats(self, *, repo: str | None = None, threshold: float) -> dict:
        params: list[object] = [threshold, read_partition()]
        pool = await self._ensure_pool()
        where = " WHERE identity_partition = $2"
        if repo is not None:
            params.append(repo)
            where += " AND frontmatter->>'repo' = $3"
        async with pool.acquire() as con:
            row = await con.fetchrow(
                "SELECT"  # noqa: S608
                " COUNT(*) AS n_total,"
                " COUNT(*) FILTER (WHERE frontmatter->>'judged' = 'true') AS n_scored,"
                " COUNT(*) FILTER (WHERE frontmatter->>'judged' = 'true'"
                "   AND (frontmatter->>'validation_score')::float >= $1) AS n_passed"
                f" FROM decisions{where}",
                *params,
            )
        return {"n_total": row["n_total"], "n_scored": row["n_scored"], "n_passed": row["n_passed"]}

    async def all_projects(self) -> list[str]:
        """Distinct projects that have at least one ADR (for `pb adr sync`)."""
        partition = read_partition()
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                "SELECT DISTINCT project FROM adr WHERE identity_partition = $1"
                " ORDER BY project",
                partition,
            )
        return [r["project"] for r in rows]

    async def next_decision_id(self) -> str:
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            return await _next_id(con)

    @guard_refusals
    async def add_decision(self, decision: Decision) -> Decision:
        """Insert a new decision and return it under the id it was stored with.

        Ids are MAX + 1, read before the insert, so two hooks committing at once
        compute the same one, and an upsert would let the second replace the
        first. Writers take a transaction-scoped advisory lock instead; an id
        already taken by then is swapped for the next free one, never overwritten.
        """
        scope = require_scope()
        require_identity(record=False)
        check_project(scope.partition, decision.repo)
        pool = await self._ensure_pool()
        async with pool.acquire() as con, con.transaction():
            await con.execute("SELECT pg_advisory_xact_lock($1)", _DECISION_ID_LOCK)
            await register_session(con, scope)
            if await con.fetchval("SELECT 1 FROM decisions WHERE id = $1", decision.id):
                decision = decision.model_copy(update={"id": await _next_id(con)})
            await con.execute(
                "INSERT INTO decisions"
                " (id, frontmatter, body, vault_path, created_at,"
                " identity_partition, origin_agent, origin_session, origin_commit, source_session,"
                " fold_digest)"
                " VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)",
                decision.id, decision.model_dump(mode="json"), decision.summary,
                None, decision.timestamp, *stamp(scope, commit=decision.git_hash),
                _fold_digest(decision.summary),
            )
        return decision

    @guard_refusals
    async def save_adr_inner(self, adr: ADR) -> int:
        scope = require_scope()
        require_identity(record=False)
        check_project(scope.partition, adr.project)
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            await register_session(con, scope)
            new_id = await con.fetchval(
                "INSERT INTO adr"
                " (project, title, context, decision, rationale, created_at, provenance,"
                " identity_partition, origin_agent, origin_session, origin_commit, source_session)"
                " VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)"
                " ON CONFLICT (project, title, created_at) DO NOTHING"
                " RETURNING id",
                adr.project, adr.title, adr.context, adr.decision, adr.rationale,
                adr.created_at, adr.provenance, *stamp(scope),
            )
            if new_id is None:
                # Row already existed - fetch its id, if it is of this partition.
                found = await con.fetchrow(
                    "SELECT id, identity_partition, origin_agent FROM adr"
                    " WHERE project=$1 AND title=$2 AND created_at=$3",
                    adr.project, adr.title, adr.created_at,
                )
                check_existing(found, scope.partition)
                new_id = found["id"] if found else None
            return new_id

    async def save_adr(self, adr: ADR) -> int:
        # No SQLite-lock fallback on Postgres - a direct insert.
        return await self.save_adr_inner(adr)

    async def get_adrs(self, project: str, limit: int = 10) -> list[ADR]:
        partition = read_partition()
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                "SELECT id, project, title, context, decision, rationale, created_at, provenance,"
                " origin_agent FROM adr WHERE project=$1 AND identity_partition = $3"
                " ORDER BY created_at DESC LIMIT $2",
                project, limit, partition,
            )
        return [
            ADR(
                id=r["id"], project=r["project"], title=marked(r["title"], r), context=r["context"],
                decision=r["decision"], rationale=r["rationale"],
                created_at=r["created_at"], provenance=r["provenance"],
            )
            for r in rows
        ]

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.close()
            self._pool = None
