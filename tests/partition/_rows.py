"""Made-up rows written by SQL to the item tables, for the tests of the database guard."""

from __future__ import annotations

import hashlib
from typing import Any

import asyncpg

ITEM_TABLES = (
    "decisions", "adr", "sessions", "session_memory", "session_note", "code_change",
    "failure_record", "outcome_record", "activity_sessions", "activity_events",
    "activity_evidence_links", "lessons",
)
ORIGIN_COLUMNS = ("origin_agent", "origin_session", "origin_commit", "source_session")
STAMP_COLUMNS = ("identity_partition", *ORIGIN_COLUMNS)


def literal(column: str, udt: str, i: int) -> str:
    """A made-up literal of the column's type, distinct per `i`."""
    if udt in ("int2", "int4", "int8", "numeric"):
        return str(i)
    if udt == "timestamptz":
        return f"(timestamptz '2026-01-01T00:00:00Z' + interval '{i} minutes')"
    if udt == "jsonb":
        return "'{\"repo\": \"made-up\", \"status\": \"accepted\"}'::jsonb"
    if udt == "_text":
        return "ARRAY['made-up']"
    if udt == "uuid":
        return f"'00000000-0000-0000-0000-{i:012d}'::uuid"
    if udt == "bool":
        return "false"
    return f"'{column}-{i}'"


async def required(con: asyncpg.Connection, table: str, schema: str = "public") -> list[dict]:
    """The columns a row must name: NOT NULL with no default, other than the stamp."""
    rows = await con.fetch(
        "SELECT column_name, udt_name FROM information_schema.columns"
        " WHERE table_schema = $1 AND table_name = $2 AND is_nullable = 'NO'"
        " AND column_default IS NULL ORDER BY ordinal_position",
        schema, table,
    )
    return [dict(r) for r in rows if r["column_name"] not in STAMP_COLUMNS]


async def session(con: asyncpg.Connection, sid: str, partition: str = "personal") -> str:
    """A process session of `partition`, registered once."""
    await con.execute(
        "INSERT INTO provenance.process_session"
        " (id, origin_agent, identity_partition, process_kind, started_at)"
        " VALUES ($1, 'test-agent', $2, 'test', now()) ON CONFLICT (id) DO NOTHING",
        sid, partition,
    )
    return sid


def stamp(partition: Any = "personal", *, agent: Any = "test-agent",
          sid: Any = "guard-personal", commit: Any = None, source: Any = None) -> dict:
    return {
        "identity_partition": partition, "origin_agent": agent, "origin_session": sid,
        "origin_commit": commit, "source_session": source,
    }


async def insert(
    con: asyncpg.Connection, table: str, i: int, stamped: dict | None, *,
    schema: str = "public",
) -> str:
    """INSERT one made-up row `i`, with the columns of `stamped` (None: none of them)."""
    columns = await required(con, table, schema)
    names = [c["column_name"] for c in columns]
    values = [literal(c["column_name"], c["udt_name"], i) for c in columns]
    args = list((stamped or {}).values())
    names += list(stamped or {})
    values += [f"${n}" for n in range(1, len(args) + 1)]
    return await con.execute(
        f"INSERT INTO {schema}.{table} ({', '.join(names)})"  # noqa: S608
        f" VALUES ({', '.join(values)})",
        *args,
    )


async def insert_legacy(con: asyncpg.Connection, table: str, i: int) -> None:
    """A row as written before 0013: none of the five columns. The guard is off for it
    alone, then on again, ENABLE ALWAYS."""
    await con.execute(f"ALTER TABLE public.{table} DISABLE TRIGGER provenance_guard")
    try:
        await insert(con, table, i, None)
    finally:
        await con.execute(f"ALTER TABLE public.{table} ENABLE ALWAYS TRIGGER provenance_guard")


async def primary_key(con: asyncpg.Connection, table: str, schema: str = "public") -> list[str]:
    return [
        r["attname"] for r in await con.fetch(
            "SELECT a.attname FROM pg_index i"
            " JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)"
            " WHERE i.indrelid = $1::regclass AND i.indisprimary ORDER BY a.attnum",
            f"{schema}.{table}",
        )
    ]


async def dump(con: asyncpg.Connection, table: str, schema: str = "public") -> tuple[int, str]:
    """(row count, sha256 of every row ordered by the primary key)."""
    order = ", ".join(await primary_key(con, table, schema))
    rows = await con.fetch(f"SELECT * FROM {schema}.{table} ORDER BY {order}")  # noqa: S608
    return len(rows), hashlib.sha256(repr([tuple(r) for r in rows]).encode()).hexdigest()
