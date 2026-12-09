"""Postgres-backed ActivityRepository: the sessions and events agents leave behind."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

import asyncpg

from axon.activity.models import (
    ActivityEvent,
    ActivityFilters,
    ActivitySession,
    RecentSession,
    SourceCursor,
)
from axon.identity import require_identity
from axon.provenance import (
    ORIGIN_UNKNOWN,
    check_existing,
    check_project,
    guard_refusals,
    marked,
    read_partition,
    register_session,
    require_scope,
    stamp,
)
from axon.store.pg_migrations import PG_MIGRATIONS_DIR, bring_up_to_date
from axon.store.pool import create_pool
from axon.store.protocols import ActivitySize

if TYPE_CHECKING:
    from axon.store.opening import Store


async def _init_conn(conn: asyncpg.Connection) -> None:
    await conn.set_type_codec(
        "jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog"
    )


_RELATIONS = ("context-delivered", "record-supported", "produced")

_EVENT_INSERT = """
    INSERT INTO activity_events (
        event_id, schema_version, harness, source_id, session_id,
        turn_id, call_id, parent_session_id, occurred_at, ingested_at,
        kind, content, outcome, coverage, redactions,
            identity_partition, origin_agent, origin_session, origin_commit, source_session
    ) VALUES (
        $1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15,
        $16, $17, $18, $19, $20
    )
"""


def _event_row(event: ActivityEvent, stamped: tuple) -> tuple:
    return (
        event.event_id, event.schema_version, event.harness, event.source_id,
        event.session_id, event.turn_id, event.call_id, event.parent_session_id,
        event.occurred_at, event.ingested_at, event.kind, event.content, event.outcome,
        event.coverage, event.redactions, *stamped,
    )


async def _check_events(
    con: asyncpg.Connection, harness: str, source_ids: list[str], partition: str
) -> None:
    """An event insert that stored nothing on its key `(harness, source_id)` because the
    event there is of another partition, or a legacy one, is refused; nothing merges."""
    found = await con.fetchrow(
        "SELECT identity_partition, origin_agent FROM activity_events"
        " WHERE harness = $1 AND source_id = ANY($2::text[])"
        " AND (origin_agent IS NULL OR identity_partition IS DISTINCT FROM $3) LIMIT 1",
        harness, source_ids, partition,
    )
    check_existing(found, partition)


def _origin(row: asyncpg.Record) -> dict:
    """`{"origin": "[origin unknown]"}` for a row with no declared origin, else {}."""
    return {} if row["origin_agent"] else {"origin": ORIGIN_UNKNOWN}


def _item(row: asyncpg.Record) -> dict:
    """A row as a read delivers it: without `origin_agent`, marked when that is empty."""
    return {**{k: v for k, v in row.items() if k != "origin_agent"}, **_origin(row)}


class PostgresActivityRepository:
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
            await bring_up_to_date(con, PG_MIGRATIONS_DIR)

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.close()
            self._pool = None

    @guard_refusals
    async def upsert_session(self, session: ActivitySession) -> None:
        scope = require_scope()
        require_identity(record=False)
        check_project(scope.partition, session.project)
        pool = await self._ensure_pool()
        async with pool.acquire() as con, con.transaction():
            await register_session(con, scope)
            await con.execute(
                """
                INSERT INTO activity_sessions (
                    session_id, harness, source_id, project, workspace,
                    parent_session_id, status, coverage,
                    identity_partition, origin_agent, origin_session, origin_commit, source_session
                ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13)
                ON CONFLICT (harness, source_id) DO UPDATE SET
                    identity_partition=EXCLUDED.identity_partition,
                    status=EXCLUDED.status,
                    coverage=EXCLUDED.coverage,
                    updated_at=now()
                """,
                session.session_id,
                session.harness,
                session.source_id,
                session.project,
                session.workspace,
                session.parent_session_id,
                session.status,
                session.coverage,
                *stamp(scope, source_session=session.session_id),
            )

    @guard_refusals
    async def upsert_event(self, event: ActivityEvent) -> None:
        scope = require_scope()
        require_identity(record=False)
        pool = await self._ensure_pool()
        async with pool.acquire() as con, con.transaction():
            await register_session(con, scope)
            await con.execute(
                _EVENT_INSERT + " ON CONFLICT (harness, source_id) DO NOTHING",
                *_event_row(event, stamp(scope, source_session=event.session_id)),
            )
            await _check_events(con, event.harness, [event.source_id], scope.partition)

    async def get_cursor(self, *, harness: str, source_id: str) -> SourceCursor | None:
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            row = await con.fetchrow(
                "SELECT harness, source_id, fingerprint FROM activity_cursors "
                "WHERE harness=$1 AND source_id=$2",
                harness,
                source_id,
            )
        if row is None:
            return None
        return SourceCursor(
            session_id="",  # Not stored in activity_cursors
            harness=row["harness"], # type: ignore
            source_id=row["source_id"],
            fingerprint=row["fingerprint"],
        )

    @guard_refusals
    async def replay_spooled_event(
        self, event: ActivityEvent, cursor: SourceCursor, *, byte_offset: int
    ) -> None:
        scope = require_scope()
        require_identity(record=False)
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            async with con.transaction():
                await register_session(con, scope)
                await con.execute(
                    _EVENT_INSERT + " ON CONFLICT (harness, source_id) DO NOTHING",
                    *_event_row(event, stamp(scope, source_session=event.session_id)),
                )
                await _check_events(con, event.harness, [event.source_id], scope.partition)
                await con.execute(
                    """
                    INSERT INTO activity_cursors (harness, source_id, fingerprint, byte_offset)
                    VALUES ($1, $2, $3, $4)
                    ON CONFLICT (harness, source_id) DO UPDATE SET
                        fingerprint=EXCLUDED.fingerprint,
                        byte_offset=EXCLUDED.byte_offset,
                        updated_at=now()
                    """,
                    cursor.harness,
                    cursor.source_id,
                    cursor.fingerprint,
                    byte_offset,
                )

    @guard_refusals
    async def record_evidence_link(
        self,
        *,
        target_type: str,
        target_id: str,
        session_id: str,
        turn_id: str | None,
        event_id: str | None,
        relation: str,
    ) -> int:
        scope = require_scope()
        require_identity(record=False)
        if relation not in _RELATIONS:
            raise ValueError(f"relation MUST be one of {_RELATIONS}, got: {relation}")

        pool = await self._ensure_pool()
        async with pool.acquire() as con, con.transaction():
            await register_session(con, scope)
            row = await con.fetchrow(
                """
                INSERT INTO activity_evidence_links (
                    target_type, target_id, session_id, turn_id, event_id, relation,
                    created_at,
                    identity_partition, origin_agent, origin_session, origin_commit, source_session
                ) VALUES ($1, $2, $3, $4, $5, $6, now(), $7, $8, $9, $10, $11)
                RETURNING id
                """,
                target_type,
                target_id,
                session_id,
                turn_id,
                event_id,
                relation,
                *stamp(scope, source_session=session_id),
            )
            return row["id"]

    async def get_evidence_links(self, *, target_type: str, target_id: str) -> list[dict]:
        partition = read_partition()
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                """
                SELECT
                    id, target_type, target_id, session_id,
                    turn_id, event_id, relation, created_at, origin_agent
                FROM activity_evidence_links
                WHERE target_type = $1 AND target_id = $2 AND identity_partition = $3
                ORDER BY created_at ASC
                """,
                target_type,
                target_id,
                partition,
            )
            return [_item(row) for row in rows]

    async def list_sessions(
        self,
        *,
        project: str | None = None,
        harness: str | None = None,
        limit: int,
        cursor: str | None = None
    ) -> tuple[list[ActivitySession], str | None]:
        pool = await self._ensure_pool()
        
        offset = int(cursor) if cursor else 0
        where_clauses = ["identity_partition = $1"]
        args: list[object] = [read_partition()]
        idx = 2

        if project:
            where_clauses.append(f"project = ${idx}")
            args.append(project)
            idx += 1
            
        if harness:
            where_clauses.append(f"harness = ${idx}")
            args.append(harness)
            idx += 1
            
        where_sql = " AND ".join(where_clauses) if where_clauses else "1=1"
        
        args.append(limit + 1)
        limit_idx = idx
        args.append(offset)
        offset_idx = idx + 1
        
        sql = f"""
            SELECT *
            FROM activity_sessions
            WHERE {where_sql}
            ORDER BY updated_at DESC, session_id ASC
            LIMIT ${limit_idx} OFFSET ${offset_idx}
        """  # noqa: S608
        
        async with pool.acquire() as con:
            rows = await con.fetch(sql, *args)
            
        sessions = [ActivitySession(**dict(row), **_origin(row)) for row in rows]
        
        next_cursor = None
        if len(sessions) > limit:
            sessions = sessions[:limit]
            next_cursor = str(offset + limit)
            
        return sessions, next_cursor

    @guard_refusals
    async def ingest_batch(
        self,
        sessions: list[ActivitySession],
        events: list[ActivityEvent],
        cursor: SourceCursor,
        *,
        byte_offset: int,
    ) -> int:
        """Store one source's new sessions and events and advance its cursor,
        all or nothing, without a spool file per event. Returns how many events
        were new."""
        scope = require_scope()
        require_identity(record=False)
        check_project(scope.partition, *(s.project for s in sessions))
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            async with con.transaction():
                await register_session(con, scope)
                await con.executemany(
                    """
                    INSERT INTO activity_sessions (
                        session_id, harness, source_id, project, workspace,
                        parent_session_id, status, coverage,
    identity_partition, origin_agent, origin_session, origin_commit, source_session
                    ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13)
                    ON CONFLICT (session_id) DO UPDATE SET
                        identity_partition=EXCLUDED.identity_partition,
                        coverage=EXCLUDED.coverage,
                        updated_at=now()
                    """,
                    [
                        (
                            s.session_id, s.harness, s.source_id, s.project,
                            s.workspace, s.parent_session_id, s.status, s.coverage,
                            *stamp(scope, source_session=s.session_id),
                        )
                        for s in sessions
                    ],
                )
                source_ids = list({e.source_id for e in events})
                existing = await con.fetchval(
                    "SELECT count(*) FROM activity_events "
                    "WHERE harness=$1 AND source_id = ANY($2::text[])",
                    cursor.harness,
                    source_ids,
                )
                await con.executemany(
                    _EVENT_INSERT + " ON CONFLICT DO NOTHING",
                    [_event_row(e, stamp(scope, source_session=e.session_id)) for e in events],
                )
                for harness in {e.harness for e in events}:
                    await _check_events(
                        con, harness, [e.source_id for e in events if e.harness == harness],
                        scope.partition,
                    )
                await con.execute(
                    """
                    INSERT INTO activity_cursors (harness, source_id, fingerprint, byte_offset)
                    VALUES ($1, $2, $3, $4)
                    ON CONFLICT (harness, source_id) DO UPDATE SET
                        fingerprint=EXCLUDED.fingerprint,
                        byte_offset=EXCLUDED.byte_offset,
                        updated_at=now()
                    """,
                    cursor.harness,
                    cursor.source_id,
                    cursor.fingerprint,
                    byte_offset,
                )
        return len(source_ids) - existing

    async def search_messages(
        self,
        query: str,
        *,
        project: str | None = None,
        harness: str | None = None,
        limit: int = 10,
    ) -> list[dict]:
        """Messages a person or an agent wrote whose text contains `query`,
        newest first. Harness-injected text (skill bodies, reminders) is left
        out: it repeats across every session and would bury the real hits."""
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                """
                SELECT e.session_id, e.occurred_at, e.harness, s.project, e.origin_agent,
                       e.content->>'role' AS role, e.content->>'text' AS text
                FROM activity_events e
                LEFT JOIN activity_sessions s ON s.session_id = e.session_id
                WHERE e.kind = 'message'
                  AND coalesce(e.content->>'injected', 'false') <> 'true'
                  AND e.content->>'text' ILIKE '%' || $1 || '%'
                  AND ($2::text IS NULL OR s.project = $2)
                  AND ($3::text IS NULL OR e.harness = $3)
                  AND e.identity_partition = $5
                ORDER BY e.occurred_at DESC
                LIMIT $4
                """,
                query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_"),
                project,
                harness,
                limit,
                read_partition(),
            )
        return [_item(r) for r in rows]

    async def list_session_events(self, session_id: str) -> list[ActivityEvent]:
        """Every event of a session, oldest first."""
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                "SELECT * FROM activity_events WHERE session_id=$1 AND identity_partition=$2 "
                "ORDER BY occurred_at",
                session_id,
                read_partition(),
            )
        return [ActivityEvent(**dict(row), **_origin(row)) for row in rows]

    async def search_events(
        self, query: str, *, filters: ActivityFilters, limit: int, offset: int
    ) -> list[ActivityEvent]:
        """Events whose content holds `query`, newest first."""
        where_clauses = ["e.content::text ILIKE $1", "e.identity_partition = $2"]
        args: list[object] = [f"%{query}%", read_partition()]
        idx = 3

        if filters.project:
            where_clauses.append(f"s.project = ${idx}")
            args.append(filters.project)
            idx += 1

        if filters.harness:
            where_clauses.append(f"e.harness = ${idx}")
            args.append(filters.harness)
            idx += 1

        if filters.date_from:
            where_clauses.append(f"e.occurred_at >= ${idx}")
            args.append(filters.date_from)
            idx += 1

        if filters.date_to:
            where_clauses.append(f"e.occurred_at <= ${idx}")
            args.append(filters.date_to)
            idx += 1

        if filters.outcome:
            where_clauses.append(f"e.outcome = ${idx}")
            args.append(filters.outcome)
            idx += 1

        where_sql = " AND ".join(where_clauses)

        args.append(limit)
        limit_idx = idx
        args.append(offset)
        offset_idx = idx + 1

        sql = f"""
            SELECT e.*
            FROM activity_events e
            LEFT JOIN activity_sessions s ON e.session_id = s.session_id
            WHERE {where_sql}
            ORDER BY e.occurred_at DESC, e.event_id ASC
            LIMIT ${limit_idx} OFFSET ${offset_idx}
        """  # noqa: S608

        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(sql, *args)
        return [ActivityEvent(**dict(row), **_origin(row)) for row in rows]

    async def activity_size_bytes(self) -> ActivitySize:
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            # Only the rows of this process's partition count: the table size would
            # disclose how much another partition holds.
            size = await con.fetchval(
                "SELECT COALESCE(sum(pg_column_size(e.*)), 0) FROM activity_events e "
                "WHERE identity_partition = $1",
                read_partition(),
            )
        return ActivitySize(int(size), "pg_column_size")

    @guard_refusals
    async def add_commit_link(
        self, *, commit: str, session_id: str, event_id: str | None
    ) -> bool:
        """Link a commit to the session that produced it; False when already linked."""
        scope = require_scope()
        require_identity(record=False)
        pool = await self._ensure_pool()
        async with pool.acquire() as con, con.transaction():
            await register_session(con, scope)
            row = await con.fetchrow(
                """
                INSERT INTO activity_evidence_links (
                    target_type, target_id, session_id, event_id, relation, created_at,
                    identity_partition, origin_agent, origin_session, origin_commit, source_session
                )
                SELECT 'commit', $1, $2, $3, 'produced', now(), $4, $5, $6, $7, $8
                WHERE NOT EXISTS (
                    SELECT 1 FROM activity_evidence_links
                    WHERE target_type = 'commit' AND session_id = $2 AND relation = 'produced'
                      AND (target_id LIKE $1 || '%' OR $1 LIKE target_id || '%')
                )
                RETURNING id
                """,
                commit,
                session_id,
                event_id,
                *stamp(scope, source_session=session_id, commit=commit),
            )
        return row is not None

    async def get_session(self, session_id: str) -> dict | None:
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            row = await con.fetchrow(
                "SELECT * FROM activity_sessions WHERE session_id = $1 AND identity_partition = $2",
                session_id,
                read_partition(),
            )
        return _item(row) if row else None

    async def session_ids_for_transcript(self, path: str) -> list[str]:
        """Sessions imported from the transcript at `path`; their source_id is '<path>::<id>'."""
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                "SELECT session_id FROM activity_sessions "
                "WHERE source_id = $1 || '::' || session_id AND identity_partition = $2 "
                "ORDER BY created_at",
                path,
                read_partition(),
            )
        return [r["session_id"] for r in rows]

    async def list_session_ids(self) -> list[str]:
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                "SELECT session_id FROM activity_sessions WHERE identity_partition = $1 "
                "ORDER BY created_at",
                read_partition(),
            )
        return [r["session_id"] for r in rows]

    async def list_tool_events(self, session_id: str) -> list[dict]:
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                """
                SELECT event_id, call_id, kind, content, occurred_at, origin_agent
                FROM activity_events
                WHERE session_id = $1 AND kind IN ('tool_call', 'tool_result')
                  AND identity_partition = $2
                ORDER BY occurred_at, event_id
                """,
                session_id,
                read_partition(),
            )
        return [_item(r) for r in rows]

    async def find_commit_origins(self, commit: str) -> list[dict]:
        """Sessions that produced `commit` (full or short hash), with the link's event time."""
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                """
                SELECT s.session_id, s.harness, s.project, s.workspace, s.origin_agent,
                       l.event_id, COALESCE(e.occurred_at, s.created_at) AS occurred_at
                FROM activity_evidence_links l
                JOIN activity_sessions s ON s.session_id = l.session_id
                LEFT JOIN activity_events e ON e.event_id = l.event_id
                WHERE l.target_type = 'commit' AND l.relation = 'produced'
                  AND (l.target_id = $1
                       OR ($1 LIKE l.target_id || '%' AND length(l.target_id) >= 7))
                  AND l.identity_partition = $2 AND s.identity_partition = $2
                ORDER BY occurred_at
                """,
                commit,
                read_partition(),
            )
        return [_item(r) for r in rows]

    async def last_user_prompts(
        self, session_id: str, *, before, limit: int = 3
    ) -> list[str]:
        """Last prompts the person typed (not harness-injected) up to `before`, oldest first."""
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            rows = await con.fetch(
                """
                SELECT COALESCE(content->>'text', content->'content'->0->>'text') AS text,
                       origin_agent
                FROM activity_events
                WHERE session_id = $1 AND kind = 'message' AND occurred_at <= $2
                  AND content->>'role' = 'user'
                  AND COALESCE(content->>'injected', 'false') <> 'true'
                  AND COALESCE(content->>'text', content->'content'->0->>'text', '') <> ''
                  AND identity_partition = $4
                ORDER BY occurred_at DESC, event_id DESC
                LIMIT $3
                """,
                session_id,
                before,
                limit,
                read_partition(),
            )
        return [marked(r["text"], r) for r in reversed(rows)]

    async def recent_sessions(self, project: str, *, limit: int) -> list[RecentSession]:
        """The last `limit` main sessions of `project`, newest activity first.

        Subagent sessions (parent set) and sessions with no events are left out: they are
        not something a person resumes.
        """
        pool = await self._ensure_pool()
        async with pool.acquire() as con:
            try:
                rows = await con.fetch(
                    """
                    SELECT s.session_id, s.harness, s.workspace, l.last_at, s.origin_agent
                    FROM activity_sessions s
                    JOIN LATERAL (
                        SELECT max(occurred_at) AS last_at FROM activity_events e
                        -- usage snapshots carry the import time, not the session's
                        WHERE e.session_id = s.session_id AND e.kind <> 'usage'
                          AND e.identity_partition = $3
                    ) l ON l.last_at IS NOT NULL
                    WHERE s.project = $1 AND s.parent_session_id IS NULL
                      AND s.identity_partition = $3
                    ORDER BY l.last_at DESC, s.session_id
                    LIMIT $2
                    """,
                    project,
                    limit,
                    read_partition(),
                )
            except asyncpg.UndefinedTableError:
                return []  # migration 0006 not applied here yet: nothing is recorded
        return [
            RecentSession(
                session_id=r["session_id"], harness=r["harness"],
                workspace=r["workspace"], last_at=r["last_at"], origin=_origin(r).get("origin"),
            )
            for r in rows
        ]
