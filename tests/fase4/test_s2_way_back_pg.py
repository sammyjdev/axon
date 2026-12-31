"""S2 (Fase 4, crit 6 and 7) on Postgres: `axon db way-back` on a database of its own with
the three roles. Runs in CI."""

from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.pg

from tests.fase4._roles import invoke  # noqa: E402


def _pg():
    pytest.importorskip("testcontainers.postgres")


@pytest.fixture
def migrated():
    _pg()
    from tests.fase4._roles import roles_database

    with roles_database() as db:
        assert invoke(["db", "migrate"], db.env()).exit_code == 0
        yield db


async def _tables(dsn: str) -> dict:
    import asyncpg

    from tests.partition import _rows as R

    con = await asyncpg.connect(dsn)
    try:
        out = {t: await R.dump(con, t) for t in R.ITEM_TABLES}
        out["versions"] = sorted(
            r["version"] for r in await con.fetch("SELECT version FROM schema_version"))
        out["function"] = await con.fetchval("SELECT to_regprocedure($1)", wayback_fn())
        out["guards"] = await con.fetchval(
            "SELECT count(*) FROM pg_trigger WHERE tgname = 'provenance_guard'")
        out["applied"] = await con.fetchval("SELECT count(*) FROM provenance.applied")
        return out
    finally:
        await con.close()


def wayback_fn() -> str:
    return "provenance.adopt_legacy(text, text, boolean, uuid, text, text)"


async def _app(dsn: str, sql: str | None = None) -> str | None:
    """As the app role: a stamped decision, or `sql`; the SQLSTATE of a refusal."""
    import asyncpg

    from tests.partition import _rows as R

    con = await asyncpg.connect(dsn)
    try:
        if sql is None:
            sid = await R.session(con, "app-wayback")
            n = await con.fetchval("SELECT count(*) FROM decisions")
            await R.insert(con, "decisions", 100 + n, R.stamp(sid=sid))
        else:
            await con.execute(sql)
    except asyncpg.PostgresError as exc:
        return exc.sqlstate
    finally:
        await con.close()
    return None


def _way_back(db, *args: str):
    return invoke(["db", "way-back", *args, "--database", db.name], db.env())


def _back_from_0015(db) -> None:
    """0015 goes back before 0014 (axon-gravacao-lenta, crit 18)."""
    result = _way_back(db, "0015")
    assert result.exit_code == 0, result.output


def test_way_back_0014_keeps_every_item_and_can_be_applied_again(migrated):
    db = migrated
    assert asyncio.run(_app(db.app)) is None
    _back_from_0015(db)
    before = asyncio.run(_tables(db.admin))
    assert before["function"] is not None and "0014_adopt_definer" in before["versions"]

    result = _way_back(db, "0014")
    assert result.exit_code == 0, result.output
    after = asyncio.run(_tables(db.admin))
    assert after["function"] is None
    assert after["versions"] == [v for v in before["versions"] if v != "0014_adopt_definer"]
    for table in ("decisions", "adr", "lessons", "sessions"):
        assert after[table] == before[table], table
    assert after["guards"] == before["guards"]

    assert invoke(["db", "migrate"], db.env()).exit_code == 0
    assert asyncio.run(_tables(db.admin))["function"] is not None


def test_way_back_0013_with_0014_applied_exits_5(migrated):
    db = migrated
    before = asyncio.run(_tables(db.admin))
    for form in ("--read-only", "--full"):
        result = _way_back(db, "0013", form)
        assert result.exit_code == 5, result.output
        assert "way_back_order" in result.output
    assert asyncio.run(_tables(db.admin)) == before


def test_full_refuses_a_partitioned_row_and_read_only_then_runs(migrated):
    db = migrated
    assert asyncio.run(_app(db.app)) is None
    _back_from_0015(db)
    assert _way_back(db, "0014").exit_code == 0
    before = asyncio.run(_tables(db.admin))

    full = _way_back(db, "0013", "--full")
    assert full.exit_code == 4
    assert "full_way_back_refused decisions 1" in full.output
    assert asyncio.run(_tables(db.admin)) == before

    ro = _way_back(db, "0013", "--read-only")
    assert ro.exit_code == 0, ro.output
    after = asyncio.run(_tables(db.admin))
    assert after["applied"] == 0 and "0013_partition_provenance" not in after["versions"]
    assert after["decisions"] == before["decisions"] and after["guards"] == before["guards"]
    # the older binary's INSERT has no partition: refused
    refused = asyncio.run(_app(
        db.app, "INSERT INTO decisions (id, frontmatter, created_at)"
                " VALUES ('dec-old', '{}'::jsonb, now())"))
    assert refused == "42501"


def test_full_without_a_partitioned_row_drops_the_guard(migrated):
    db = migrated
    _back_from_0015(db)
    assert _way_back(db, "0014").exit_code == 0
    result = _way_back(db, "0013", "--full")
    assert result.exit_code == 0, result.output
    after = asyncio.run(_tables(db.admin))
    assert after["guards"] == 0 and after["applied"] == 0
    assert invoke(["db", "migrate"], db.env()).exit_code == 0
    again = asyncio.run(_tables(db.admin))
    assert again["guards"] > 0 and again["function"] is not None
