"""The database refuses what the code forgot (Fase 3, S2 crit 12-16, 18). Postgres only,
as the CI role `axon`, a superuser: the guard holds for it too."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.pg

pytest.importorskip("testcontainers.postgres")
import asyncpg  # noqa: E402

from axon.store.lessons import LessonStore  # noqa: E402
from axon.store.pg_migrations import apply_pg_migrations  # noqa: E402
from tests._store_helpers import fresh_database  # noqa: E402
from tests.partition import _rows as R  # noqa: E402

_BAD_PARTITIONS = [None, "", "Client", "cliente"]
#: (database, table): the 12 item tables of the store, and `lessons` of the legacy route.
_TARGETS = [("store", t) for t in R.ITEM_TABLES] + [("legacy", "lessons")]
_IDS = [f"{db}-{t}" for db, t in _TARGETS]


@pytest.fixture
def store_dsn():
    with fresh_database() as url:
        yield url


@pytest.fixture
def legacy_dsn():
    with fresh_database() as url:
        yield url


async def _open(db: str, store_dsn: str, legacy_dsn: str) -> asyncpg.Connection:
    if db == "store":
        con = await asyncpg.connect(store_dsn)
        await apply_pg_migrations(con)
        return con
    await LessonStore(legacy_dsn).init()
    return await asyncpg.connect(legacy_dsn)


async def _refused(con: asyncpg.Connection, sql_or_coro, *args) -> asyncpg.PostgresError:
    with pytest.raises(asyncpg.InsufficientPrivilegeError) as raised:
        if isinstance(sql_or_coro, str):
            await con.execute(sql_or_coro, *args)
        else:
            await sql_or_coro
    assert raised.value.sqlstate == "42501"
    return raised.value


# -- crit 12, 13, 16: an INSERT without a partition or an origin ------------------------


@pytest.mark.parametrize(("db", "table"), _TARGETS, ids=_IDS)
async def test_an_insert_without_a_known_partition_is_refused(store_dsn, legacy_dsn, db, table):
    con = await _open(db, store_dsn, legacy_dsn)
    try:
        sid = await R.session(con, "guard-personal")
        before = await R.dump(con, table)
        for n, partition in enumerate(_BAD_PARTITIONS, start=1):
            error = await _refused(con, R.insert(con, table, n, R.stamp(partition, sid=sid)))
            assert error.hint == "partition_missing"
        # crit 16: replica mode does not switch the guard off
        await con.execute("SET session_replication_role = replica")
        await _refused(con, R.insert(con, table, 9, R.stamp(None, sid=sid)))
        await con.execute("RESET session_replication_role")
        assert await R.dump(con, table) == before
        # the control: the same row with a partition is stored
        assert await R.insert(con, table, 10, R.stamp("client", sid=sid)) == "INSERT 0 1"
    finally:
        await con.close()


@pytest.mark.parametrize(("db", "table"), _TARGETS, ids=_IDS)
async def test_an_insert_without_a_declared_origin_is_refused(store_dsn, legacy_dsn, db, table):
    con = await _open(db, store_dsn, legacy_dsn)
    try:
        sid = await R.session(con, "guard-personal")
        before = await R.dump(con, table)
        for n, agent in enumerate([None, ""], start=1):
            error = await _refused(con, R.insert(con, table, n, R.stamp(agent=agent, sid=sid)))
            assert error.hint == "origin_missing"
        error = await _refused(con, R.insert(con, table, 3, R.stamp(sid=None)))
        assert error.hint == "origin_missing"
        with pytest.raises(asyncpg.ForeignKeyViolationError):
            await R.insert(con, table, 4, R.stamp(sid="not-a-process-session"))
        assert await R.dump(con, table) == before
    finally:
        await con.close()


@pytest.mark.parametrize("partition", _BAD_PARTITIONS)
async def test_an_act_without_a_known_partition_is_refused(store_dsn, partition):
    con = await asyncpg.connect(store_dsn)
    try:
        await apply_pg_migrations(con)
        await _refused(con, R.insert(con, "act", 1, {"identity_partition": partition},
                                     schema="consolidation"))
        await con.execute("SET session_replication_role = replica")
        await _refused(con, R.insert(con, "act", 2, {"identity_partition": partition},
                                     schema="consolidation"))
        await con.execute("RESET session_replication_role")
        assert await con.fetchval("SELECT count(*) FROM consolidation.act") == 0
        assert await R.insert(
            con, "act", 3, {"identity_partition": "employer"}, schema="consolidation"
        ) == "INSERT 0 1"
    finally:
        await con.close()


# -- crit 14: a row keeps its partition and its first origin ----------------------------


@pytest.mark.parametrize(("db", "table"), _TARGETS, ids=_IDS)
async def test_the_partition_and_the_origin_of_a_row_never_change(
    store_dsn, legacy_dsn, db, table
):
    con = await _open(db, store_dsn, legacy_dsn)
    try:
        sid = await R.session(con, "guard-personal")
        other = await R.session(con, "guard-other")
        await R.insert(con, table, 1, R.stamp(sid=sid, commit="c1", source="s1"))
        before = await R.dump(con, table)
        changes = {
            "identity_partition": ("'employer'", "partition_conflict"),
            "origin_agent": ("'another-agent'", "origin_changed"),
            "origin_session": (f"'{other}'", "origin_changed"),
            "origin_commit": ("'c2'", "origin_changed"),
            "source_session": ("NULL", "origin_changed"),
        }
        for column, (value, code) in changes.items():
            error = await _refused(con, f"UPDATE public.{table} SET {column} = {value}")  # noqa: S608
            assert error.hint == code, column
        assert await R.dump(con, table) == before
        # an UPDATE of the other columns, and a DELETE, of a row with an origin pass
        await con.execute(f"DELETE FROM public.{table}")  # noqa: S608
    finally:
        await con.close()


async def test_an_upsert_onto_another_partition_is_refused(store_dsn):
    con = await asyncpg.connect(store_dsn)
    try:
        await apply_pg_migrations(con)
        sid = await R.session(con, "guard-personal")
        upsert = (
            "INSERT INTO decisions (id, frontmatter, body, created_at, identity_partition,"
            " origin_agent, origin_session) VALUES ('dec-001', '{}'::jsonb, $1, now(), $2,"
            " 'test-agent', $3) ON CONFLICT (id) DO UPDATE SET"
            " identity_partition = EXCLUDED.identity_partition, body = EXCLUDED.body"
        )
        await con.execute(upsert, "first", "personal", sid)
        before = await R.dump(con, "decisions")

        error = await _refused(con, upsert, "second", "employer", sid)

        assert error.hint == "partition_conflict"
        assert await R.dump(con, "decisions") == before
        await con.execute(upsert, "second", "personal", sid)  # the same partition updates
        assert await con.fetchval("SELECT body FROM decisions") == "second"
    finally:
        await con.close()


# -- crit 15: a legacy row stays as it is, but for adoption with its audit row ----------


@pytest.mark.parametrize(("db", "table"), _TARGETS, ids=_IDS)
async def test_a_legacy_row_is_read_only(store_dsn, legacy_dsn, db, table):
    con = await _open(db, store_dsn, legacy_dsn)
    try:
        await R.insert_legacy(con, table, 1)
        column = (await R.required(con, table))[0]
        change = R.literal(column["column_name"], column["udt_name"], 7)
        before = await R.dump(con, table)

        for sql in (
            f"UPDATE public.{table} SET {column['column_name']} = {change}",  # noqa: S608
            f"UPDATE public.{table} SET origin_agent = 'test-agent'",  # noqa: S608
            f"UPDATE public.{table} SET identity_partition = 'personal'",  # noqa: S608
            f"DELETE FROM public.{table}",  # noqa: S608
        ):
            error = await _refused(con, sql)
            assert error.hint == "legacy_read_only", sql
        assert await R.dump(con, table) == before
    finally:
        await con.close()


@pytest.mark.parametrize("db", ["store", "legacy"])
async def test_a_legacy_lesson_still_counts_its_deliveries(store_dsn, legacy_dsn, db):
    con = await _open(db, store_dsn, legacy_dsn)
    try:
        await R.insert_legacy(con, "lessons", 1)

        assert await con.execute(
            "UPDATE lessons SET retrieved_count = retrieved_count + 1,"
            " last_retrieved_at = now()"
        ) == "UPDATE 1"
        assert await con.fetchval("SELECT retrieved_count FROM lessons") == 1
        error = await _refused(
            con, "UPDATE lessons SET retrieved_count = 5, mistake = 'another'")
        assert error.hint == "legacy_read_only"
    finally:
        await con.close()


async def _adoption(con: asyncpg.Connection, partition: str) -> None:
    await con.execute(
        "INSERT INTO provenance.adoption"
        " (adoption_id, identity_partition, scope, counts, os_user, terminal)"
        " VALUES ('a-1', $1, 'project:made-up', '{}'::jsonb, 'tester', '/dev/pts/0')",
        partition,
    )


@pytest.mark.parametrize(("db", "table"), _TARGETS, ids=_IDS)
async def test_adoption_needs_its_audit_row_in_the_same_transaction(
    store_dsn, legacy_dsn, db, table
):
    con = await _open(db, store_dsn, legacy_dsn)
    try:
        await R.insert_legacy(con, table, 1)
        before = await R.dump(con, table)
        adopt = f"UPDATE public.{table} SET identity_partition = 'personal'"  # noqa: S608

        # a setting authorizes nothing, and leaves no adoption row
        for setting in ("axon.adopting", "axon.consolidating", "axon.anything"):
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                async with con.transaction():
                    await con.execute(f"SET LOCAL {setting} = 'on'")
                    await con.execute(adopt)
        # an audit row of another partition, or of an earlier transaction, is not enough
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            async with con.transaction():
                await _adoption(con, "employer")
                await con.execute(adopt)
        async with con.transaction():
            await _adoption(con, "personal")
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await con.execute(adopt)
        # NULL to P and another column at once is refused
        column = (await R.required(con, table))[0]
        change = R.literal(column["column_name"], column["udt_name"], 7)
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            async with con.transaction():
                await _adoption(con, "personal")
                await con.execute(
                    f"UPDATE public.{table} SET identity_partition = 'personal',"  # noqa: S608
                    f" {column['column_name']} = {change}")
        assert await R.dump(con, table) == before
        assert await con.fetchval("SELECT count(*) FROM provenance.adoption") == 1

        async with con.transaction():
            await _adoption(con, "personal")
            assert await con.execute(adopt) == "UPDATE 1"

        assert await con.fetchval(
            f"SELECT identity_partition FROM public.{table}") == "personal"  # noqa: S608
        assert await con.fetchval(
            f"SELECT origin_agent FROM public.{table}") is None  # noqa: S608
        # adopted, it stays a legacy row: no way back to NULL, no change
        error = await _refused(con, f"UPDATE public.{table} SET identity_partition = NULL")  # noqa: S608
        assert error.hint == "legacy_read_only"
    finally:
        await con.close()


# -- crit 18: the legacy lessons database has the same guard ----------------------------


async def test_the_two_lesson_routes_have_the_same_guard(store_dsn, legacy_dsn):
    store = await _open("store", store_dsn, legacy_dsn)
    legacy = await _open("legacy", store_dsn, legacy_dsn)
    try:
        sql = (
            "SELECT pg_get_triggerdef(t.oid) AS def, t.tgenabled::text AS enabled"
            " FROM pg_trigger t WHERE t.tgrelid = 'public.lessons'::regclass"
            " AND t.tgname = 'provenance_guard'"
        )
        on_store, on_legacy = await store.fetchrow(sql), await legacy.fetchrow(sql)
        assert on_store is not None and on_legacy is not None
        assert on_store["def"] == on_legacy["def"]
        assert on_store["enabled"] == on_legacy["enabled"] == "A"
        source = "SELECT prosrc FROM pg_proc WHERE oid = 'provenance.guard_item'::regproc"
        assert await store.fetchval(source) == await legacy.fetchval(source)
        columns = (
            "SELECT column_name, data_type, is_nullable FROM information_schema.columns"
            " WHERE table_name = 'lessons' AND column_name = ANY($1::text[])"
            " ORDER BY column_name"
        )
        assert [tuple(r) for r in await store.fetch(columns, list(R.STAMP_COLUMNS))] == [
            tuple(r) for r in await legacy.fetch(columns, list(R.STAMP_COLUMNS))
        ]
        for table in ("process_session", "adoption"):
            assert await legacy.fetchval("SELECT to_regclass($1)", f"provenance.{table}")
    finally:
        await store.close()
        await legacy.close()


async def test_every_guard_trigger_is_enabled_always(store_dsn):
    con = await asyncpg.connect(store_dsn)
    try:
        await apply_pg_migrations(con)
        rows = await con.fetch(
            "SELECT c.relname, t.tgenabled::text AS tgenabled"
            " FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid"
            " WHERE t.tgname = 'provenance_guard'"
        )
        assert {r["relname"]: r["tgenabled"] for r in rows} == {
            **dict.fromkeys(R.ITEM_TABLES, "A"), "act": "A"
        }
    finally:
        await con.close()


def test_the_two_copies_of_the_guard_function_are_the_same():
    from pathlib import Path

    from axon.store.pg_migrations import PG_MIGRATIONS_DIR

    def block(path: Path) -> str:
        text = path.read_text(encoding="utf-8")
        start = text.index("-- [guard function:")
        return text[start:text.index("-- [end guard function]", start)]

    store = PG_MIGRATIONS_DIR / "0013_partition_provenance.sql"
    legacy = PG_MIGRATIONS_DIR.parent / "legacy_lessons_0013.sql"
    assert block(store) == block(legacy)
