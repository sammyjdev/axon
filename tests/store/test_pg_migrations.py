"""MS-4 (#30): versioned Postgres migration runner mirroring the SQLite
``_apply_migrations`` contract. Real testcontainers Postgres, importorskip."""
from __future__ import annotations

import asyncio
import hashlib
import shutil
import time
import warnings
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

pytestmark = pytest.mark.pg

pytest.importorskip("testcontainers.postgres")
import asyncpg  # noqa: E402
from testcontainers.postgres import PostgresContainer  # noqa: E402

from axon.store.pg_migrations import (  # noqa: E402
    PG_MIGRATIONS_DIR,
    apply_pg_migrations,
)


@pytest.fixture(scope="module")
def pg_dsn():
    with PostgresContainer(
        "pgvector/pgvector:pg16", username="axon", password="axon", dbname="axon"
    ) as pg:
        yield pg.get_connection_url().replace("postgresql+psycopg2://", "postgresql://")


async def _table_exists(con: asyncpg.Connection, table: str) -> bool:
    return await con.fetchval("SELECT to_regclass($1) IS NOT NULL", f"public.{table}")


async def test_runner_creates_schema_version_and_applies_baseline(pg_dsn) -> None:
    """AC1+AC2: runner makes a schema_version table and applies 0001 baseline."""
    pool = await asyncpg.create_pool(pg_dsn, min_size=1, max_size=2)
    try:
        async with pool.acquire() as con:
            await con.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
            await apply_pg_migrations(con, PG_MIGRATIONS_DIR)

            # schema_version table exists with the documented shape.
            assert await _table_exists(con, "schema_version")
            cols = {
                r["column_name"]: r["data_type"]
                for r in await con.fetch(
                    "SELECT column_name, data_type FROM information_schema.columns"
                    " WHERE table_name='schema_version'"
                )
            }
            assert cols.get("version") == "text"
            assert "applied_at" in cols

            # The four session baseline tables exist after the runner.
            for table in ("session_memory", "session_note", "code_change", "sessions"):
                assert await _table_exists(con, table), table

            # 0001 is recorded as applied.
            applied = {
                r["version"] for r in await con.fetch("SELECT version FROM schema_version")
            }
            assert any(v.startswith("0001") for v in applied)
    finally:
        await pool.close()


async def test_runner_is_idempotent(pg_dsn) -> None:
    """AC3 part 1: running twice is a no-op (no duplicate rows, no errors)."""
    pool = await asyncpg.create_pool(pg_dsn, min_size=1, max_size=2)
    try:
        async with pool.acquire() as con:
            await con.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
            await apply_pg_migrations(con, PG_MIGRATIONS_DIR)
            count1 = await con.fetchval("SELECT count(*) FROM schema_version")
            await apply_pg_migrations(con, PG_MIGRATIONS_DIR)
            count2 = await con.fetchval("SELECT count(*) FROM schema_version")
            assert count1 == count2 and count1 >= 1
    finally:
        await pool.close()


async def test_new_migration_applied_exactly_once(pg_dsn, tmp_path: Path) -> None:
    """AC3 part 2: a NEW 0002 migration applies once on next run, not twice."""
    # Copy the real migrations into a temp dir and add a dummy 0002.
    src_files = sorted(PG_MIGRATIONS_DIR.glob("*.sql"))
    for f in src_files:
        (tmp_path / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "0002_ms4_probe.sql").write_text(
        "CREATE TABLE IF NOT EXISTS ms4_probe (id integer PRIMARY KEY);\n",
        encoding="utf-8",
    )

    pool = await asyncpg.create_pool(pg_dsn, min_size=1, max_size=2)
    try:
        async with pool.acquire() as con:
            await con.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
            # First run: baseline only (real dir), probe absent.
            await apply_pg_migrations(con, PG_MIGRATIONS_DIR)
            assert not await _table_exists(con, "ms4_probe")

            # Run against temp dir: 0001 already applied -> only 0002 runs.
            await apply_pg_migrations(con, tmp_path)
            assert await _table_exists(con, "ms4_probe")
            probe_rows = await con.fetchval(
                "SELECT count(*) FROM schema_version WHERE version=$1", "0002_ms4_probe"
            )
            assert probe_rows == 1

            # Running the temp dir again is a no-op for 0002.
            await apply_pg_migrations(con, tmp_path)
            probe_rows2 = await con.fetchval(
                "SELECT count(*) FROM schema_version WHERE version=$1", "0002_ms4_probe"
            )
            assert probe_rows2 == 1
    finally:
        await pool.close()


async def test_ensure_schema_delegates_to_runner(pg_dsn) -> None:
    """AC2: PostgresSessionRepository.ensure_schema runs the versioned runner."""
    from axon.store.pg_session_repository import PostgresSessionRepository

    pool = await asyncpg.create_pool(pg_dsn, min_size=1, max_size=2)
    try:
        async with pool.acquire() as con:
            await con.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    finally:
        await pool.close()

    repo = PostgresSessionRepository(dsn=pg_dsn)
    try:
        await repo.ensure_schema()
        await repo.ensure_schema()  # idempotent
        async with (await repo._ensure_pool()).acquire() as con:
            assert await _table_exists(con, "schema_version")
            for table in ("session_memory", "session_note", "code_change", "sessions"):
                assert await _table_exists(con, table), table
            # baseline recorded
            applied = {
                r["version"] for r in await con.fetch("SELECT version FROM schema_version")
            }
            assert any(v.startswith("0001") for v in applied)
    finally:
        await repo.close()


# ── 0008: session_memory.session_id (#187) ───────────────────────────────────

M0008 = "0008_session_memory_session_id"
LOCK_KEY = 7101870187


async def _schema_before_0008(con: asyncpg.Connection, tmp_path: Path, rows: int = 0) -> None:
    old = tmp_path / "pre0008"
    old.mkdir(exist_ok=True)
    for path in PG_MIGRATIONS_DIR.glob("*.sql"):
        if path.name < "0008":
            shutil.copy(path, old / path.name)
    await con.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    await apply_pg_migrations(con, old)
    start = datetime(2026, 1, 1, tzinfo=UTC)
    if rows:
        await con.executemany(
            "INSERT INTO session_memory (project, summary, raw_turns, created_at)"
            " VALUES ($1, $2, $3, $4)",
            [
                (f"p{i % 5}", f"summary {i % 235} " * 40, i % 4, start + timedelta(seconds=i))
                for i in range(rows)
            ],
        )


def _through_0008(tmp_path: Path) -> Path:
    """The migrations as 0008 left them; 0009 replaces the natural keys it made."""
    folder = tmp_path / "through0008"
    folder.mkdir(exist_ok=True)
    for path in PG_MIGRATIONS_DIR.glob("*.sql"):
        if path.name < "0009":
            shutil.copy(path, folder / path.name)
    return folder


async def _recorded(con: asyncpg.Connection) -> int:
    return await con.fetchval("SELECT count(*) FROM schema_version WHERE version=$1", M0008)


async def test_0008_adds_session_id_without_touching_rows(pg_dsn, tmp_path: Path) -> None:
    con = await asyncpg.connect(pg_dsn)
    try:
        await _schema_before_0008(con, tmp_path, rows=30)
        checksum = (
            "SELECT md5(string_agg(id || '|' || project || '|' || md5(summary) || '|' ||"
            " raw_turns || '|' || created_at::text, ',' ORDER BY id)) FROM session_memory"
        )
        before = await con.fetchval(checksum)
        versions = await con.fetchval("SELECT count(*) FROM schema_version")

        await apply_pg_migrations(con, _through_0008(tmp_path))
        await apply_pg_migrations(con, _through_0008(tmp_path))

        assert await _recorded(con) == 1
        assert await con.fetchval("SELECT count(*) FROM schema_version") == versions + 1
        assert await con.fetchval(checksum) == before
        assert await con.fetchval(
            "SELECT count(*) FROM session_memory WHERE session_id IS NULL"
            " AND compact_summary IS NULL AND compact_created_at IS NULL"
            " AND digest_summary IS NULL AND digest_raw_turns IS NULL"
            " AND digest_created_at IS NULL"
        ) == 30
        indexes = {
            r["indexname"]: r["indexdef"]
            for r in await con.fetch(
                "SELECT indexname, indexdef FROM pg_indexes WHERE tablename='session_memory'"
            )
        }
        assert "UNIQUE" in indexes["uq_session_memory_session_id"]
        assert "WHERE (session_id IS NOT NULL)" in indexes["uq_session_memory_session_id"]
        assert "UNIQUE" in indexes["uq_session_memory_natural"]
        assert "WHERE (session_id IS NULL)" in indexes["uq_session_memory_natural"]
    finally:
        await con.close()


async def test_concurrent_initializers_apply_0008_once(pg_dsn, tmp_path: Path) -> None:
    holder, one, two = [await asyncpg.connect(pg_dsn) for _ in range(3)]
    try:
        await _schema_before_0008(holder, tmp_path)
        # hold the migration lock so both initializers have seen 0008 as pending
        await holder.execute(f"SELECT pg_advisory_lock({LOCK_KEY})")
        tasks = [asyncio.create_task(apply_pg_migrations(c)) for c in (one, two)]
        await asyncio.sleep(1)
        await holder.execute(f"SELECT pg_advisory_unlock({LOCK_KEY})")

        await asyncio.wait_for(asyncio.gather(*tasks), 30)

        assert await _recorded(holder) == 1
    finally:
        for con in (holder, one, two):
            await con.close()


async def test_blocked_migration_times_out_and_records_nothing(pg_dsn, tmp_path: Path) -> None:
    holder, con = [await asyncpg.connect(pg_dsn) for _ in range(2)]
    try:
        await _schema_before_0008(con, tmp_path)
        reader = holder.transaction()
        await reader.start()
        await holder.execute("LOCK TABLE session_memory IN ACCESS SHARE MODE")

        started = time.monotonic()
        with pytest.raises(asyncpg.exceptions.LockNotAvailableError):
            await asyncio.wait_for(apply_pg_migrations(con), 20)

        assert time.monotonic() - started < 6
        assert await _recorded(con) == 0
        await reader.rollback()
    finally:
        await holder.close()
        await con.close()


async def test_held_advisory_lock_times_out(pg_dsn, tmp_path: Path) -> None:
    holder, con = [await asyncpg.connect(pg_dsn) for _ in range(2)]
    try:
        await _schema_before_0008(con, tmp_path)
        await holder.execute(f"SELECT pg_advisory_lock({LOCK_KEY})")

        started = time.monotonic()
        with pytest.raises(asyncpg.exceptions.LockNotAvailableError):
            await asyncio.wait_for(apply_pg_migrations(con), 20)

        assert time.monotonic() - started < 6
        assert await _recorded(con) == 0

        await holder.execute(f"SELECT pg_advisory_unlock({LOCK_KEY})")
        await apply_pg_migrations(con)
        assert await _recorded(con) == 1
    finally:
        await holder.close()
        await con.close()


async def test_0008_on_1062_rows_is_short(pg_dsn, tmp_path: Path) -> None:
    """The size #187 reports. The warning puts the measured time in the CI log."""
    con = await asyncpg.connect(pg_dsn)
    try:
        await _schema_before_0008(con, tmp_path, rows=1062)

        started = time.monotonic()
        await apply_pg_migrations(con)
        elapsed = time.monotonic() - started

        warnings.warn(f"migration 0008 on 1062 rows took {elapsed * 1000:.0f} ms", stacklevel=1)
        assert await _recorded(con) == 1
        assert elapsed < 5
    finally:
        await con.close()


async def test_0008_rejects_the_old_insert_and_accepts_the_current_one(
    pg_dsn, tmp_path: Path
) -> None:
    """The documented compatibility limit, measured: forward-only for old writers."""
    # the insert of the code before 0008: no predicate on the conflict target
    old_insert = (
        "INSERT INTO session_memory (project, summary, raw_turns, created_at)"
        " VALUES ($1, $2, $3, $4)"
        " ON CONFLICT (project, md5(summary), raw_turns, created_at) DO NOTHING"
        " RETURNING id"
    )
    current_insert = old_insert.replace(" DO NOTHING", " WHERE session_id IS NULL DO NOTHING")
    row = ("p", "summary", 1, datetime(2026, 1, 1, tzinfo=UTC))
    con = await asyncpg.connect(pg_dsn)
    try:
        await _schema_before_0008(con, tmp_path)
        assert await con.fetchval(old_insert, *row) is not None

        await apply_pg_migrations(con, _through_0008(tmp_path))

        with pytest.raises(asyncpg.exceptions.InvalidColumnReferenceError):
            await con.fetchval(old_insert, "p", "another", 1, row[3])
        assert await con.fetchval(current_insert, "p", "another", 1, row[3]) is not None
    finally:
        await con.close()


# ── 0009: digest natural keys, 0010: store_meta and lessons (F1.1a) ───────────

M0009 = "0009_digest_natural_keys"
M0010 = "0010_store_meta_lessons"

# The statements of pg_session_repository.py at add3c9b6.
_OLD_NOTE = (
    "INSERT INTO session_note (project, body, created_at) VALUES ($1, $2, $3)"
    " ON CONFLICT (project, md5(body), created_at) DO NOTHING RETURNING id"
)
_OLD_MEMORY = (
    "INSERT INTO session_memory (project, summary, raw_turns, created_at)"
    " VALUES ($1, $2, $3, $4)"
    " ON CONFLICT (project, md5(summary), raw_turns, created_at)"
    " WHERE session_id IS NULL DO NOTHING RETURNING id"
)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


async def _schema_at_0008(con: asyncpg.Connection, tmp_path: Path) -> None:
    old = tmp_path / "at0008"
    old.mkdir(exist_ok=True)
    for path in PG_MIGRATIONS_DIR.glob("*.sql"):
        if path.name < "0009":
            shutil.copy(path, old / path.name)
    await con.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    await apply_pg_migrations(con, old)


async def _end_state(con: asyncpg.Connection) -> dict[str, list[tuple]]:
    queries = {
        "versions": "SELECT version FROM schema_version ORDER BY version",
        "columns": "SELECT table_name, column_name, data_type, is_nullable"
        " FROM information_schema.columns"
        " WHERE table_name IN ('session_note', 'session_memory') ORDER BY 1, 2",
        "indexes": "SELECT indexname, indexdef FROM pg_indexes"
        " WHERE tablename IN ('session_note', 'session_memory') ORDER BY 1",
    }
    return {name: [tuple(r) for r in await con.fetch(sql)] for name, sql in queries.items()}


async def test_digest_backfill(pg_dsn, tmp_path: Path) -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    bodies = ["a made-up note", "a made-up note ", "ação 漢字\n" * 2000]
    con = await asyncpg.connect(pg_dsn)
    try:
        await _schema_at_0008(con, tmp_path)
        for body in bodies:
            await con.execute(_OLD_NOTE, "p", body, start)
            await con.execute(_OLD_MEMORY, "p", body, 3, start)
        await con.execute(
            "INSERT INTO session_memory (project, summary, raw_turns, created_at, session_id)"
            " VALUES ('p', 'keyed', 1, $1, 'made-up-session')", start
        )
        ids = [r["id"] for r in await con.fetch("SELECT id FROM session_note ORDER BY id")]

        await apply_pg_migrations(con, PG_MIGRATIONS_DIR)
        await apply_pg_migrations(con, PG_MIGRATIONS_DIR)

        notes = await con.fetch(
            "SELECT id, body, body_digest,"
            " encode(sha256(convert_to(body, 'UTF8')), 'hex') AS recomputed"
            " FROM session_note ORDER BY id"
        )
        assert [(r["id"], r["body"]) for r in notes] == list(zip(ids, bodies, strict=True))
        assert all(r["body_digest"] == r["recomputed"] == _sha(r["body"]) for r in notes)
        memories = await con.fetch("SELECT summary, summary_digest FROM session_memory")
        assert len(memories) == 4
        assert all(r["summary_digest"] == _sha(r["summary"]) for r in memories)

        state = await _end_state(con)
        nullable = {(t, c): n for t, c, _, n in state["columns"]}
        assert nullable["session_note", "body_digest"] == "NO"
        assert nullable["session_memory", "summary_digest"] == "NO"
        indexes = dict(state["indexes"])
        assert not any("md5" in definition for definition in indexes.values())
        assert "(project, body_digest, created_at)" in indexes["uq_session_note_digest"]
        memory = indexes["uq_session_memory_digest"]
        assert "(project, summary_digest, raw_turns, created_at)" in memory
        assert "WHERE (session_id IS NULL)" in memory
        assert "WHERE (session_id IS NOT NULL)" in indexes["uq_session_memory_session_id"]
        assert M0009 in {version for (version,) in state["versions"]}

        # code before 0009 cannot write any more: its conflict targets are gone
        with pytest.raises(asyncpg.exceptions.InvalidColumnReferenceError):
            await con.execute(_OLD_NOTE, "p", "another", start)
        with pytest.raises(asyncpg.exceptions.InvalidColumnReferenceError):
            await con.execute(_OLD_MEMORY, "p", "another", 1, start)
    finally:
        await con.close()


async def test_0010_creates_store_meta_and_lessons(pg_dsn) -> None:
    con = await asyncpg.connect(pg_dsn)
    try:
        await con.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        await apply_pg_migrations(con, PG_MIGRATIONS_DIR)

        columns = await con.fetch(
            "SELECT column_name, data_type, is_nullable FROM information_schema.columns"
            " WHERE table_name = 'store_meta' ORDER BY ordinal_position"
        )
        assert [tuple(r) for r in columns] == [("key", "text", "NO"), ("value", "text", "NO")]
        assert await con.fetchval(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint"
            " WHERE conrelid = 'store_meta'::regclass AND contype = 'p'"
        ) == "PRIMARY KEY (key)"
        assert await con.fetchval("SELECT count(*) FROM store_meta") == 0
        assert await con.fetchval("SELECT count(*) FROM lessons") == 0
        assert await con.fetchval(
            "SELECT count(*) FROM schema_version WHERE version = $1", M0010
        ) == 1
    finally:
        await con.close()


async def test_0009_downgrade_and_reupgrade(pg_dsn, tmp_path: Path, monkeypatch) -> None:
    from tests.consolidation._helpers import migrations_through
    from tests.test_docs_storage import downgrade_sql

    monkeypatch.setenv("AXON_PG_URL", pg_dsn)
    start = datetime(2026, 1, 1, tzinfo=UTC)
    # The way back of 0009 runs on a database at 0012 at most: after 0013, the way back
    # of 0013 comes first (docs/storage.md, "Code downgrade after 0013").
    at_0012 = migrations_through(tmp_path / "at-0012", "0012")
    con = await asyncpg.connect(pg_dsn)
    try:
        await con.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        await apply_pg_migrations(con, at_0012)
        await con.execute(
            "INSERT INTO session_note (project, body, body_digest, created_at)"
            " VALUES ('p', 'before', $1, $2)", _sha("before"), start,
        )
        recorded = await _end_state(con)
        versions = {version for (version,) in recorded["versions"]}
        assert {M0009, M0010} <= versions
        with pytest.raises(asyncpg.exceptions.InvalidColumnReferenceError):
            await con.execute(_OLD_NOTE, "p", "refused", start)

        async with con.transaction():
            await con.execute(downgrade_sql())

        left = {r["version"] for r in await con.fetch("SELECT version FROM schema_version")}
        assert left == versions - {M0009}
        assert M0010 in left
        note = await con.fetchval(_OLD_NOTE, "p", "written by the old code", start)
        memory = await con.fetchval(_OLD_MEMORY, "p", "an old summary", 2, start)
        assert note is not None and memory is not None
        # the old key dedupes again
        assert await con.fetchval(_OLD_NOTE, "p", "written by the old code", start) is None

        await apply_pg_migrations(con, at_0012)

        assert await _end_state(con) == recorded
        for table, text, digest in (
            ("session_note", "body", "body_digest"),
            ("session_memory", "summary", "summary_digest"),
        ):
            rows = await con.fetch(f"SELECT {text} AS t, {digest} AS d FROM {table}")  # noqa: S608
            assert rows and all(r["d"] == _sha(r["t"]) for r in rows)
        assert await con.fetchval(
            "SELECT count(*) FROM (SELECT 1 FROM session_note"
            " GROUP BY project, body_digest, created_at HAVING count(*) > 1) d"
        ) == 0
        assert await con.fetchval(
            "SELECT count(*) FROM (SELECT 1 FROM session_memory WHERE session_id IS NULL"
            " GROUP BY project, summary_digest, raw_turns, created_at HAVING count(*) > 1) d"
        ) == 0
    finally:
        await con.close()
