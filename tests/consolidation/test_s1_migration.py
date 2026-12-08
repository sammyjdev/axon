"""S1: migration 0012 makes the separate area, protects the origin and has a way back."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

pytestmark = pytest.mark.pg

pytest.importorskip("testcontainers.postgres")
import asyncpg  # noqa: E402

from axon.consolidation.db import consolidation_transaction  # noqa: E402
from axon.store.errors import StoreSchemaTooNew  # noqa: E402
from axon.store.pg_migrations import apply_pg_migrations, refuse_newer_schema  # noqa: E402
from tests._store_helpers import fresh_database, stamp_row  # noqa: E402
from tests.consolidation import _helpers as h  # noqa: E402

GUARDS = {"consolidation_guard_row", "consolidation_guard_truncate"}


@pytest.fixture
def dsn():
    with fresh_database() as url:
        yield url


async def _at_0011(dsn: str, tmp_path: Path, rows: int = 12) -> asyncpg.Connection:
    con = await asyncpg.connect(dsn)
    await apply_pg_migrations(con, h.migrations_through(tmp_path / "to0011", "0011"))
    for n in range(1, rows + 1):
        await h.insert_decision(con, n)
    return con


async def _with_acts(con: asyncpg.Connection) -> None:
    """One act with its source, event, merged item and watermark, written as 0012 allows."""
    stamp = await stamp_row(con, "consolidation.act")
    act = await con.fetchval(
        "INSERT INTO consolidation.act (partition, decider, group_key, source_set_hash, watermark"
        + (", identity_partition) VALUES ('demo-a', 'test', 'k', 'h', 'w', $1)" if stamp
           else ") VALUES ('demo-a', 'test', 'k', 'h', 'w')")
        + " RETURNING id", *stamp.values())
    await con.execute(
        "INSERT INTO consolidation.act_source (act_id, source_id, fingerprint, repo, status, ts)"
        " VALUES ($1, 'dec-001', 'f', 'demo-a', 'active', now())", act)
    await con.execute(
        "INSERT INTO consolidation.act_event (act_id, kind, actor) VALUES ($1, 'applied', 't')", act)
    await con.execute(
        "INSERT INTO consolidation.merged_item (act_id, partition, representative_id)"
        " VALUES ($1, 'demo-a', 'dec-001')", act)
    await con.execute(
        "INSERT INTO consolidation.partition_watermark (partition, watermark) VALUES ('demo-a', 'w')")


async def test_t01_ac1_0012_applies_once_and_keeps_decisions(dsn, tmp_path: Path) -> None:
    """T-01 AC1: WHEN the store opens a database at 0011 THEN 0012 is applied once and recorded, and the dump sha256 of decisions is unchanged."""
    con = await _at_0011(dsn, tmp_path)
    try:
        before = await h.dump_hash(con)
        await apply_pg_migrations(con)
        await apply_pg_migrations(con)
        assert await con.fetchval(
            "SELECT count(*) FROM schema_version WHERE version = '0012_consolidation'") == 1
        assert await h.dump_hash(con) == before
        assert await h.row_counts(con) == dict.fromkeys(h.TABLES, 0)
        assert await h.guard_triggers(con) >= GUARDS
    finally:
        await con.close()


async def test_t02_ac2_consolidation_transaction_cannot_write_decisions(dsn, tmp_path) -> None:
    """T-02 AC2: IF a consolidation transaction writes public.decisions THEN 42501 and the dump is unchanged; outside one the UPDATE is accepted."""
    con = await _at_0011(dsn, tmp_path)
    try:
        # at 0012: from 0013 on, rows written before it are legacy rows that no UPDATE
        # changes (tests/partition), and this is the guard of 0012 alone
        await apply_pg_migrations(con, h.migrations_through(tmp_path / "at-0012", "0012"))
        before = await h.dump_hash(con)
        writes = (
            "UPDATE public.decisions SET body = 'x'",
            "DELETE FROM public.decisions",
            "INSERT INTO public.decisions (id, frontmatter, body, vault_path, created_at)"
            " VALUES ('dec-999999', '{}'::jsonb, 'x', NULL, now())",
            "TRUNCATE public.decisions",
        )
        for sql in writes:
            with pytest.raises(asyncpg.InsufficientPrivilegeError) as caught:
                async with consolidation_transaction(con):
                    await con.execute(sql)
            assert caught.value.sqlstate == "42501", sql
        assert await h.dump_hash(con) == before
        # the same UPDATE outside a consolidation transaction is accepted
        tx = con.transaction()
        await tx.start()
        assert await con.execute("UPDATE public.decisions SET body = 'x'") == "UPDATE 12"
        await tx.rollback()
        # and a later plain transaction on the same connection is not guarded any more
        async with con.transaction():
            await h.insert_decision(con, 500)
        assert await con.fetchval("SELECT count(*) FROM public.decisions") == 13
    finally:
        await con.close()


async def test_t03_ac3_consolidation_tables_are_append_only(dsn, tmp_path) -> None:
    """T-03 AC3: IF any session runs UPDATE, DELETE or TRUNCATE on a consolidation table THEN 42501."""
    con = await _at_0011(dsn, tmp_path)
    try:
        await apply_pg_migrations(con)
        await _with_acts(con)
        tables = {r["tablename"] for r in await con.fetch(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'consolidation'")}
        assert tables == set(h.TABLES)
        for table in sorted(tables):
            col = await con.fetchval(
                "SELECT column_name FROM information_schema.columns WHERE table_schema ="
                " 'consolidation' AND table_name = $1 AND ordinal_position = 1", table)
            for sql in (f"UPDATE consolidation.{table} SET {col} = {col}",
                        f"DELETE FROM consolidation.{table}",
                        f"TRUNCATE consolidation.{table} CASCADE"):
                with pytest.raises(asyncpg.InsufficientPrivilegeError) as caught:
                    await con.execute(sql)
                assert caught.value.sqlstate == "42501", sql
        assert await h.row_counts(con) == dict.fromkeys(h.TABLES, 1)
    finally:
        await con.close()


async def test_t04_ac4_way_back_lets_older_code_open_and_keeps_rows(dsn, tmp_path) -> None:
    """T-04 AC4: WHEN the way back of docs/storage.md runs on a database with acts THEN 0011 code opens it, the guards are gone, and no row changes."""
    con = await _at_0011(dsn, tmp_path)
    try:
        # the way back of 0012 runs on a database at 0012; after 0013 its own comes first
        await apply_pg_migrations(con, h.migrations_through(tmp_path / "at-0012", "0012"))
        await _with_acts(con)
        old_code = h.migrations_through(tmp_path / "old", "0011")
        with pytest.raises(StoreSchemaTooNew):
            await refuse_newer_schema(con, old_code)
        dump, counts = await h.dump_hash(con), await h.row_counts(con)
        async with con.transaction():
            await con.execute(h.way_back_sql())
        await refuse_newer_schema(con, old_code)
        assert not (await h.guard_triggers(con)) & GUARDS
        assert await h.dump_hash(con) == dump
        assert await h.row_counts(con) == counts
    finally:
        await con.close()


async def test_t05_ac5_0012_applies_again_after_the_way_back(dsn, tmp_path) -> None:
    """T-05 AC5: WHEN 0012 is applied again after the way back THEN it succeeds, keeps every row and makes the guards again."""
    con = await _at_0011(dsn, tmp_path)
    try:
        await apply_pg_migrations(con)
        await _with_acts(con)
        counts = await h.row_counts(con)
        async with con.transaction():
            await con.execute(h.way_back_sql())
        await apply_pg_migrations(con)
        assert await h.row_counts(con) == counts
        assert await h.guard_triggers(con) >= GUARDS
        assert await con.fetchval(
            "SELECT count(*) FROM schema_version WHERE version = '0012_consolidation'") == 1
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            async with consolidation_transaction(con):
                await con.execute("DELETE FROM public.decisions")
    finally:
        await con.close()


async def test_t02_ac2_two_connections_only_the_consolidating_one_is_refused(dsn, tmp_path):
    """T-02 AC2: the guard is per transaction: another session writing at the same time is accepted."""
    con = await _at_0011(dsn, tmp_path)
    other = await asyncpg.connect(dsn)
    try:
        await apply_pg_migrations(con)
        async with consolidation_transaction(con):
            await asyncio.wait_for(h.insert_decision(other, 700), 10)
        assert await other.fetchval("SELECT count(*) FROM public.decisions") == 13
    finally:
        await other.close()
        await con.close()


async def test_t14_ac14_fingerprint_does_not_depend_on_datestyle_or_timezone(dsn, tmp_path) -> None:
    """T-14 AC14: the fingerprint of an unchanged row is the same under any DateStyle and TimeZone, so apply never sees a false `stale` (review F2)."""
    con = await _at_0011(dsn, tmp_path)
    try:
        await apply_pg_migrations(con)
        sql = ("SELECT array_agg(consolidation.fingerprint(frontmatter, body, vault_path,"
               " created_at) ORDER BY id) FROM public.decisions")
        await con.execute("SET datestyle = 'ISO, MDY'; SET timezone = 'UTC'")
        base = await con.fetchval(sql)
        for style, zone in (("SQL, DMY", "UTC"), ("German", "America/Sao_Paulo"),
                            ("Postgres, MDY", "Asia/Tokyo")):
            await con.execute(f"SET datestyle = '{style}'; SET timezone = '{zone}'")
            assert await con.fetchval(sql) == base, (style, zone)
    finally:
        await con.close()
