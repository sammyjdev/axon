"""0013 only adds: rows and columns of a database at 0012 stay what they were
(Fase 3, S1 crit 1, 2). Postgres only; runs in CI."""

from __future__ import annotations

import asyncio
import hashlib
import shutil
from pathlib import Path

import pytest

pytestmark = pytest.mark.pg

pytest.importorskip("testcontainers.postgres")
import asyncpg  # noqa: E402

from axon.store.pg_migrations import PG_MIGRATIONS_DIR, apply_pg_migrations  # noqa: E402
from tests._store_helpers import fresh_database  # noqa: E402

ITEM_TABLES = (
    "decisions", "adr", "sessions", "session_memory", "session_note", "code_change",
    "failure_record", "outcome_record", "activity_sessions", "activity_events",
    "activity_evidence_links", "lessons",
)
NEW_COLUMNS = (
    "identity_partition", "origin_agent", "origin_session", "origin_commit", "source_session",
)
_ROWS = 3


def _value(column: str, udt: str, i: int) -> str:
    """A made-up literal of the column's type, distinct per row."""
    if udt in ("int2", "int4", "int8", "numeric"):
        return str(i)
    if udt == "timestamptz":
        return f"timestamptz '2026-01-0{i}T00:00:00Z'"
    if udt == "jsonb":
        return "'{\"repo\": \"made-up\", \"status\": \"accepted\"}'::jsonb"
    if udt == "_text":
        return "ARRAY['made-up']"
    if udt == "uuid":
        return f"'00000000-0000-0000-0000-00000000000{i}'::uuid"
    if udt == "bool":
        return "false"
    return f"'{column}-{i}'"


async def _columns(con: asyncpg.Connection, table: str) -> list[dict]:
    return [
        dict(r) for r in await con.fetch(
            "SELECT column_name, data_type, udt_name, column_default, is_nullable,"
            " ordinal_position FROM information_schema.columns"
            " WHERE table_schema = 'public' AND table_name = $1 ORDER BY ordinal_position",
            table,
        )
    ]


async def _seed(con: asyncpg.Connection) -> None:
    for table in ITEM_TABLES:
        required = [
            c for c in await _columns(con, table)
            if c["is_nullable"] == "NO" and c["column_default"] is None
        ]
        names = ", ".join(c["column_name"] for c in required)
        for i in range(1, _ROWS + 1):
            values = ", ".join(_value(c["column_name"], c["udt_name"], i) for c in required)
            await con.execute(f"INSERT INTO public.{table} ({names}) VALUES ({values})")  # noqa: S608


async def _primary_key(con: asyncpg.Connection, table: str) -> list[str]:
    return [
        r["attname"] for r in await con.fetch(
            "SELECT a.attname FROM pg_index i"
            " JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)"
            " WHERE i.indrelid = $1::regclass AND i.indisprimary ORDER BY a.attnum",
            f"public.{table}",
        )
    ]


async def _dump(con: asyncpg.Connection, table: str, columns: list[str]) -> tuple[int, str]:
    """(row count, sha256 of every row of `columns`, ordered by the primary key)."""
    order = ", ".join(await _primary_key(con, table))
    cols = ", ".join(columns)
    rows = await con.fetch(f"SELECT {cols} FROM public.{table} ORDER BY {order}")  # noqa: S608
    digest = hashlib.sha256(repr([tuple(r) for r in rows]).encode()).hexdigest()
    return len(rows), digest


async def _state(con: asyncpg.Connection, columns: dict[str, list[str]]) -> dict:
    return {table: await _dump(con, table, columns[table]) for table in ITEM_TABLES}


def _at_0012(tmp_path: Path) -> Path:
    older = tmp_path / "migrations-0012"
    older.mkdir()
    for path in sorted(PG_MIGRATIONS_DIR.glob("*.sql")):
        if path.name < "0013":
            shutil.copy(path, older / path.name)
    assert sorted(p.stem for p in older.glob("*.sql"))[-1] == "0012_consolidation"
    return older


def _at_0013(tmp_path: Path) -> Path:
    """The files up to 0013: what 0013 adds, without the later migrations (axon-gravacao-lenta,
    Settled mid-build Q1)."""
    upto = tmp_path / "migrations-0013"
    upto.mkdir()
    for path in sorted(PG_MIGRATIONS_DIR.glob("*.sql")):
        if path.name < "0014":
            shutil.copy(path, upto / path.name)
    return upto


def test_0013_keeps_every_row_and_column(tmp_path):
    older = _at_0012(tmp_path)
    upto_0013 = _at_0013(tmp_path)

    async def run(dsn: str) -> None:
        con = await asyncpg.connect(dsn)
        try:
            await apply_pg_migrations(con, older)
            await _seed(con)
            before_cols = {t: await _columns(con, t) for t in ITEM_TABLES}
            names = {t: [c["column_name"] for c in before_cols[t]] for t in ITEM_TABLES}
            before = await _state(con, names)
            assert all(count == _ROWS for count, _ in before.values()), before

            await apply_pg_migrations(con, upto_0013)
            await apply_pg_migrations(con, upto_0013)  # a second open applies nothing

            versions = [
                r["version"] for r in await con.fetch(
                    "SELECT version FROM schema_version WHERE version LIKE '0013%'")
            ]
            assert versions == ["0013_partition_provenance"]
            # crit 1: the same rows, byte for byte, in the columns they had
            assert await _state(con, names) == before

            for table in ITEM_TABLES:
                after = await _columns(con, table)
                kept = [c for c in after if c["column_name"] in names[table]]
                # crit 2: no existing column changed type, default or nullability
                assert kept == before_cols[table], table
                added = {
                    c["column_name"]: c for c in after if c["column_name"] not in names[table]
                }
                assert set(added) == set(NEW_COLUMNS), table
                for column in added.values():
                    assert column["data_type"] == "text"
                    assert column["is_nullable"] == "YES"
                    assert column["column_default"] is None
                nulls = await con.fetchval(
                    f"SELECT count(*) FROM public.{table} WHERE identity_partition IS NULL"  # noqa: S608
                    " AND origin_agent IS NULL AND origin_session IS NULL"
                    " AND origin_commit IS NULL AND source_session IS NULL")
                assert nulls == _ROWS, table
                fk = await con.fetchval(
                    "SELECT pg_get_constraintdef(oid) FROM pg_constraint"
                    " WHERE conrelid = $1::regclass AND conname = $2",
                    f"public.{table}", f"{table}_origin_session_fkey")
                assert fk == (
                    "FOREIGN KEY (origin_session) REFERENCES provenance.process_session(id)"
                )

            act = await con.fetchrow(
                "SELECT data_type, is_nullable FROM information_schema.columns"
                " WHERE table_schema = 'consolidation' AND table_name = 'act'"
                " AND column_name = 'identity_partition'")
            assert dict(act) == {"data_type": "text", "is_nullable": "YES"}
            for table in ("process_session", "adoption"):
                assert await con.fetchval(
                    "SELECT to_regclass($1) IS NOT NULL", f"provenance.{table}")
        finally:
            await con.close()

    with fresh_database() as dsn:
        asyncio.run(run(dsn))


def test_the_provenance_tables_are_append_only():
    async def run(dsn: str) -> None:
        con = await asyncpg.connect(dsn)
        try:
            await apply_pg_migrations(con)
            await con.execute(
                "INSERT INTO provenance.process_session"
                " (id, origin_agent, identity_partition, process_kind, started_at)"
                " VALUES ('s', 'test-agent', 'personal', 'cli', now())")
            for sql in (
                "UPDATE provenance.process_session SET origin_agent = 'other'",
                "DELETE FROM provenance.process_session",
                "TRUNCATE provenance.process_session CASCADE",
            ):
                with pytest.raises(asyncpg.InsufficientPrivilegeError):
                    await con.execute(sql)
            with pytest.raises(asyncpg.CheckViolationError):
                await con.execute(
                    "INSERT INTO provenance.process_session"
                    " (id, origin_agent, identity_partition, process_kind, started_at)"
                    " VALUES ('t', 'test-agent', 'Client', 'cli', now())")
            assert await con.fetchval("SELECT count(*) FROM provenance.process_session") == 1
        finally:
            await con.close()

    with fresh_database() as dsn:
        asyncio.run(run(dsn))
