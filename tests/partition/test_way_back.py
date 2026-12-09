"""The two way-back forms of `docs/storage.md`, "Code downgrade after 0013", on the store
and on the `legacy` lessons database (Fase 3, S2 crit 17; settled mid-build: the row of
`provenance.applied`). Postgres only; runs in CI, never on a real database."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

pytestmark = pytest.mark.pg

pytest.importorskip("testcontainers.postgres")
import asyncpg  # noqa: E402

from axon.store.lessons import LessonStore  # noqa: E402
from axon.store.pg_migrations import (  # noqa: E402
    PG_MIGRATIONS_DIR,
    apply_pg_migrations,
    refuse_newer_schema,
)
from tests._store_helpers import fresh_database  # noqa: E402
from tests.partition import _rows as R  # noqa: E402

DOC = Path(__file__).resolve().parents[2] / "docs" / "storage.md"
HEADING = "## Code downgrade after 0013"
VERSION = "0013_partition_provenance"


def _section(text: str, heading: str, level: str = "## ") -> str:
    assert text.count(f"{heading}\n") == 1, heading
    rest = text.split(f"{heading}\n", 1)[1]
    return re.split(rf"^{level}", rest, maxsplit=1, flags=re.M)[0]


def _blocks(sub: str) -> list[str]:
    section = _section(DOC.read_text(encoding="utf-8"), HEADING)
    part = _section(section, sub, "### ")
    return re.findall(r"```sql\n(.*?)```", part, flags=re.S)


def read_only_sql() -> str:
    [block] = _blocks("### Read-only way back (the default)")
    return block


def full_sql() -> tuple[str, str]:
    check, full = _blocks("### Full way back")
    return check, full


def test_the_doc_says_what_both_forms_open():
    section = " ".join(_section(DOC.read_text(encoding="utf-8"), HEADING).split())
    for words in (
        "open reads across partitions to the older binary",
        "After Fase 4, both are G-ops",
        "Stop every writer first",
        "Make a backup",
        "a release forward, not a way back",
    ):
        assert words in section, words
    assert "DROP COLUMN" not in section and "DROP SCHEMA" not in section
    assert read_only_sql().count("DELETE FROM") == 2


def _through_0013() -> Path:
    """The migration files up to 0013 (Fase 4, Q-M1): with 0014 applied, its own way back
    comes first (`axon db way-back 0014`)."""
    import tempfile

    folder = Path(tempfile.mkdtemp(prefix="axon-0013-"))
    for path in PG_MIGRATIONS_DIR.glob("*.sql"):
        if path.name < "0014":
            shutil.copy(path, folder / path.name)
    return folder


def _older_code(tmp_path: Path) -> Path:
    """The migration files of f65a928: everything before 0013."""
    older = tmp_path / "f65a928"
    older.mkdir(exist_ok=True)
    for path in PG_MIGRATIONS_DIR.glob("*.sql"):
        if path.name < "0013":
            shutil.copy(path, older / path.name)
    return older


@pytest.fixture
def store_dsn():
    with fresh_database() as url:
        yield url


@pytest.fixture
def other_dsn():
    with fresh_database() as url:
        yield url


async def _setup(store_dsn: str, lessons_dsn: str, *, partitioned: bool):
    """(store, lessons) connections, the lessons one None when it is the store: every
    item table with a legacy row, and with a partitioned one when `partitioned`."""
    store = await asyncpg.connect(store_dsn)
    await apply_pg_migrations(store, _through_0013())  # Q-M1: a database at 0013
    await LessonStore(lessons_dsn).init()
    lessons = None if lessons_dsn == store_dsn else await asyncpg.connect(lessons_dsn)
    await R.session(store, "guard-personal")
    for table in R.ITEM_TABLES:
        await R.insert_legacy(store, table, 1)
        if partitioned:
            await R.insert(store, table, 2, R.stamp())
    if lessons is not None:
        await R.session(lessons, "guard-personal")
        await R.insert_legacy(lessons, "lessons", 1)
        if partitioned:
            await R.insert(lessons, "lessons", 2, R.stamp())
    return store, lessons


def _targets(store, lessons) -> list[tuple[asyncpg.Connection, str]]:
    found = [(store, t) for t in R.ITEM_TABLES]
    if lessons is not None:
        found.append((lessons, "lessons"))
    return found


async def _dumps(targets) -> list:
    return [await R.dump(con, table) for con, table in targets]


async def _refused(con: asyncpg.Connection, sql: str) -> None:
    with pytest.raises(asyncpg.InsufficientPrivilegeError) as raised:
        await con.execute(sql)
    assert raised.value.sqlstate == "42501", sql


@pytest.mark.parametrize("route", ["separate", "same"])
async def test_the_read_only_way_back_reads_and_changes_nothing(
    store_dsn, other_dsn, tmp_path, route
):
    lessons_dsn = other_dsn if route == "separate" else store_dsn
    store, lessons = await _setup(store_dsn, lessons_dsn, partitioned=True)
    try:
        targets = _targets(store, lessons)
        before = await _dumps(targets)

        await store.execute(read_only_sql())
        if lessons is not None:
            await lessons.execute(read_only_sql())

        await refuse_newer_schema(store, _older_code(tmp_path))  # the older binary opens
        for n, (con, table) in enumerate(targets):
            column = (await R.required(con, table))[0]
            change = R.literal(column["column_name"], column["udt_name"], 50 + n)
            # its INSERT, in its own shape
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await R.insert(con, table, 40 + n, None)
            # its UPDATE and DELETE of a partitioned row
            await _refused(con, f"UPDATE public.{table} SET {column['column_name']} = {change}"  # noqa: S608
                                " WHERE identity_partition IS NOT NULL")
            await _refused(con, f"DELETE FROM public.{table} WHERE identity_partition IS NOT NULL")  # noqa: S608
            # and of a legacy one
            await _refused(con, f"DELETE FROM public.{table} WHERE identity_partition IS NULL")  # noqa: S608
        assert await _dumps(targets) == before

        # a later open of this code applies 0013 again, and writes are back
        await apply_pg_migrations(store)
        await LessonStore(lessons_dsn).init()
        assert await store.fetchval(
            "SELECT count(*) FROM schema_version WHERE version = $1", VERSION) == 1
        for con, table in targets:
            assert await con.fetchval(
                "SELECT count(*) FROM provenance.applied WHERE version = $1", VERSION) == 1
            assert await con.execute(
                f"DELETE FROM public.{table} WHERE identity_partition IS NOT NULL"  # noqa: S608
            ) == "DELETE 1"
    finally:
        await store.close()
        if lessons is not None:
            await lessons.close()


async def _guards(con: asyncpg.Connection) -> set[str]:
    rows = await con.fetch(
        "SELECT c.relname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid"
        " WHERE t.tgname = 'provenance_guard'")
    return {r["relname"] for r in rows}


@pytest.mark.parametrize("where", ["store", "lessons"])
async def test_the_full_way_back_refuses_with_a_partitioned_row(store_dsn, other_dsn, where):
    store, lessons = await _setup(store_dsn, other_dsn, partitioned=False)
    try:
        holder = store if where == "store" else lessons
        await R.insert(holder, "lessons", 3, R.stamp())
        targets = _targets(store, lessons)
        before = await _dumps(targets)
        guards = (await _guards(store), await _guards(lessons))
        check, full = full_sql()

        for sql in (check, full):
            with pytest.raises(asyncpg.exceptions.RaiseError, match="full way back refused"):
                await holder.execute(sql)

        assert await _dumps(targets) == before
        assert (await _guards(store), await _guards(lessons)) == guards
        assert await holder.fetchval(
            "SELECT count(*) FROM provenance.applied WHERE version = $1", VERSION) == 1
    finally:
        await store.close()
        await lessons.close()


async def test_the_full_way_back_without_partitioned_rows(store_dsn, other_dsn, tmp_path):
    store, lessons = await _setup(store_dsn, other_dsn, partitioned=False)
    try:
        check, full = full_sql()
        for con in (store, lessons):
            await con.execute(check)
        before = await _dumps(_targets(store, lessons))
        for con in (lessons, store):
            await con.execute(full)

        assert await _dumps(_targets(store, lessons)) == before
        assert await _guards(store) == set()
        assert await _guards(lessons) == set()
        await refuse_newer_schema(store, _older_code(tmp_path))
        # the older binary writes in its own shape: NULL in the five columns
        for n, (con, table) in enumerate(_targets(store, lessons)):
            assert await R.insert(con, table, 60 + n, None) == "INSERT 0 1"
        assert await store.fetchval(
            "SELECT count(*) FROM decisions WHERE identity_partition IS NULL") == 2

        # a later open applies 0013 again, and the guard is back
        await apply_pg_migrations(store)
        await LessonStore(other_dsn).init()
        assert await _guards(store) == {*R.ITEM_TABLES, "act"}
        assert await _guards(lessons) == {"lessons"}
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await R.insert(store, "decisions", 90, None)
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await R.insert(lessons, "lessons", 90, None)
    finally:
        await store.close()
        await lessons.close()
