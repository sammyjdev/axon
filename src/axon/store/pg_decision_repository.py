"""Postgres-backed DecisionRepository (dec-121 step 3, wave 3).

decisions.frontmatter is JSONB (GIN-indexed); find_* use native operators.
ADR insert uses RETURNING id (Postgres has no lastrowid). judged/validation_score
live in frontmatter and round-trip as real JSON values. No SQLite-lock fallback.
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import asyncpg

from axon.core.decision import Decision
from axon.identity import require_identity
from axon.store.session_store import ADR

#: Advisory lock key that serialises new-decision inserts ("axondec1").
_DECISION_ID_LOCK = 0x61786F6E64656331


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

    async def _ensure_pool(self) -> asyncpg.Pool:
        if self._pool is None:
            async with self._pool_lock:
                if self._pool is None:
                    self._pool = await asyncpg.create_pool(
                        self._dsn, init=_init_conn, min_size=1, max_size=5
                    )
        return self._pool

    async def ensure_schema(self) -> None:
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            await con.execute(
                """
                CREATE TABLE IF NOT EXISTS decisions (
                    id          text PRIMARY KEY,
                    frontmatter jsonb NOT NULL,
                    body        text,
                    vault_path  text,
                    created_at  timestamptz NOT NULL
                )
                """
            )
            await con.execute(
                "CREATE INDEX IF NOT EXISTS ix_decisions_fm ON decisions USING gin (frontmatter)"
            )
            await con.execute(
                """
                CREATE TABLE IF NOT EXISTS adr (
                    id         bigserial PRIMARY KEY,
                    project    text NOT NULL,
                    title      text NOT NULL,
                    context    text NOT NULL,
                    decision   text NOT NULL,
                    rationale  text NOT NULL,
                    created_at timestamptz NOT NULL
                )
                """
            )
            await con.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_adr_project_title_created"
                " ON adr (project, title, created_at)"
            )
            # A column declared inline in CREATE TABLE IF NOT EXISTS never reaches an
            # EXISTING table, so the retrofit has to be its own statement - same reason the
            # unique index below is separate. Do not "tidy" this into the CREATE body.
            # Existing rows backfill to 'llm-inferred': provenance was never recorded, so it
            # cannot be recovered, and over-labelling a human ADR is far cheaper than passing
            # a poisoned inferred one off as authored.
            await con.execute(
                "ALTER TABLE adr ADD COLUMN IF NOT EXISTS"
                " provenance text NOT NULL DEFAULT 'llm-inferred'"
            )

    async def save_decision(self, decision: Decision) -> None:
        require_identity(record=False)
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            await con.execute(
                """
                INSERT INTO decisions (id, frontmatter, body, vault_path, created_at)
                VALUES ($1, $2, $3, $4, $5)
                ON CONFLICT (id) DO UPDATE SET
                    frontmatter=excluded.frontmatter, body=excluded.body,
                    vault_path=excluded.vault_path, created_at=excluded.created_at
                """,
                decision.id, decision.model_dump(mode="json"), decision.summary,
                None, decision.timestamp,
            )

    async def find_decisions_by_symbol(self, symbol_id: str) -> list[Decision]:
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                "SELECT frontmatter FROM decisions"
                " WHERE EXISTS (SELECT 1 FROM jsonb_array_elements_text(frontmatter->'symbols') v"
                "               WHERE v = $1)"
                " ORDER BY created_at DESC",
                symbol_id,
            )
        return [Decision(**r["frontmatter"]) for r in rows]

    async def find_decision_by_git_hash(
        self, git_hash: str, *, repo: str | None = None
    ) -> Decision | None:
        pool = await self._ensure_pool()
        sql = "SELECT frontmatter FROM decisions WHERE frontmatter->>'git_hash' = $1"
        params: list = [git_hash]
        if repo is not None:
            params.append(repo)
            sql += " AND frontmatter->>'repo' = $2"
        sql += " ORDER BY created_at DESC LIMIT 1"
        async with pool.acquire() as con:
            rows = await con.fetch(sql, *params)
        if not rows:
            return None
        return Decision(**rows[0]["frontmatter"])

    async def find_decisions_by_git_hash(self, git_hash: str) -> list[Decision]:
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                "SELECT frontmatter FROM decisions WHERE frontmatter->>'git_hash' = $1"
                " ORDER BY created_at",
                git_hash,
            )
        return [Decision(**r["frontmatter"]) for r in rows]

    async def find_decisions_by_repo(self, repo: str, limit: int = 20) -> list[Decision]:
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                "SELECT frontmatter FROM decisions WHERE frontmatter->>'repo' = $1"
                " ORDER BY created_at DESC LIMIT $2",
                repo, limit,
            )
        return [Decision(**r["frontmatter"]) for r in rows]

    async def find_injectable(
        self, repo: str, file: str | Path | None = None
    ) -> InjectableDecisions:
        """Active decisions for ``repo``, newest first, and the draft count.

        ``file`` is a repo-relative path. When it is set, a decision is included
        only when one stored ``files`` entry equals ``Path(file).as_posix()``
        exactly (CTX-01, CTX-02). Drafts, superseded and deprecated rows stay
        out of ``active``. The draft count ignores ``file``.
        """
        pool = await self._ensure_pool()
        file_key = None if file is None else Path(file).as_posix()
        async with pool.acquire() as con:
            if file_key is None:
                rows = await con.fetch(
                    "SELECT frontmatter FROM decisions"
                    " WHERE frontmatter->>'repo' = $1"
                    " AND frontmatter->>'status' = 'active'"
                    " ORDER BY created_at DESC, id DESC",
                    repo,
                )
            else:
                rows = await con.fetch(
                    "SELECT frontmatter FROM decisions"
                    " WHERE frontmatter->>'repo' = $1"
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
                )
            draft_count = await con.fetchval(
                "SELECT COUNT(*)::int FROM decisions"
                " WHERE frontmatter->>'repo' = $1"
                " AND frontmatter->>'status' = 'draft'",
                repo,
            )
        return InjectableDecisions(
            active=[Decision(**row["frontmatter"]) for row in rows],
            draft_count=int(draft_count or 0),
        )

    async def all_decisions(self) -> list[Decision]:
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch("SELECT frontmatter FROM decisions ORDER BY created_at")
        return [Decision(**r["frontmatter"]) for r in rows]

    async def latest_decision_ts(self) -> datetime | None:
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            return await con.fetchval("SELECT MAX(created_at) FROM decisions")

    async def validation_stats(self, *, repo: str | None = None, threshold: float) -> dict:
        pool = await self._ensure_pool()
        where = ""
        params: list[object] = [threshold]
        if repo is not None:
            params.append(repo)
            where = " WHERE frontmatter->>'repo' = $2"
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
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch("SELECT DISTINCT project FROM adr ORDER BY project")
        return [r["project"] for r in rows]

    async def next_decision_id(self) -> str:
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            return await _next_id(con)

    async def add_decision(self, decision: Decision) -> Decision:
        """Insert a new decision and return it under the id it was stored with.

        Ids are MAX + 1, read before the insert, so two hooks committing at once
        compute the same one, and an upsert would let the second replace the
        first. Writers take a transaction-scoped advisory lock instead; an id
        already taken by then is swapped for the next free one, never overwritten.
        """
        require_identity(record=False)
        pool = await self._ensure_pool()
        async with pool.acquire() as con, con.transaction():
            await con.execute("SELECT pg_advisory_xact_lock($1)", _DECISION_ID_LOCK)
            if await con.fetchval("SELECT 1 FROM decisions WHERE id = $1", decision.id):
                decision = decision.model_copy(update={"id": await _next_id(con)})
            await con.execute(
                "INSERT INTO decisions (id, frontmatter, body, vault_path, created_at)"
                " VALUES ($1, $2, $3, $4, $5)",
                decision.id, decision.model_dump(mode="json"), decision.summary,
                None, decision.timestamp,
            )
        return decision

    async def save_adr_inner(self, adr: ADR) -> int:
        require_identity(record=False)
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            new_id = await con.fetchval(
                "INSERT INTO adr"
                " (project, title, context, decision, rationale, created_at, provenance)"
                " VALUES ($1, $2, $3, $4, $5, $6, $7)"
                " ON CONFLICT (project, title, created_at) DO NOTHING"
                " RETURNING id",
                adr.project, adr.title, adr.context, adr.decision, adr.rationale,
                adr.created_at, adr.provenance,
            )
            if new_id is None:
                # Row already existed - fetch its id.
                new_id = await con.fetchval(
                    "SELECT id FROM adr WHERE project=$1 AND title=$2 AND created_at=$3",
                    adr.project, adr.title, adr.created_at,
                )
            return new_id

    async def save_adr(self, adr: ADR) -> int:
        # No SQLite-lock fallback on Postgres - a direct insert.
        return await self.save_adr_inner(adr)

    async def get_adrs(self, project: str, limit: int = 10) -> list[ADR]:
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                "SELECT id, project, title, context, decision, rationale, created_at, provenance"
                " FROM adr WHERE project=$1 ORDER BY created_at DESC LIMIT $2",
                project, limit,
            )
        return [
            ADR(
                id=r["id"], project=r["project"], title=r["title"], context=r["context"],
                decision=r["decision"], rationale=r["rationale"],
                created_at=r["created_at"], provenance=r["provenance"],
            )
            for r in rows
        ]

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.close()
            self._pool = None
