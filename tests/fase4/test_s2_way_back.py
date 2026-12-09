"""S2 (Fase 4, crit 6 and 7): the ways back of 0014 and 0013 as `axon db way-back`.
The database parts run in CI, on a database of their own with the three roles."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest

from axon.store import wayback
from tests.fase4._roles import invoke

DOC = Path(__file__).resolve().parents[2] / "docs" / "storage.md"


def _section(text: str, heading: str, level: str = "## ") -> str:
    rest = text.split(f"{heading}\n", 1)[1]
    return re.split(rf"^{level}", rest, maxsplit=1, flags=re.M)[0]


def _sql(sub: str) -> list[str]:
    section = _section(DOC.read_text(encoding="utf-8"), "## Code downgrade after 0013")
    return re.findall(r"```sql\n(.*?)```", _section(section, sub, "### "), flags=re.S)


def _body(name: str) -> str:
    """The shipped block without its two header lines."""
    return "".join(
        line for line in wayback.block(name).splitlines(keepends=True)
        if not line.startswith("-- "))


def test_the_shipped_blocks_are_the_documented_ones():
    assert _body("0013_read_only") == _sql("### Read-only way back (the default)")[0]
    assert _body("0013_full") == _sql("### Full way back")[1]
    assert "DROP FUNCTION IF EXISTS provenance.adopt_legacy" in wayback.block("0014")


@pytest.mark.parametrize(("dsn", "name"), [
    ("postgresql:///axon?host=/var/run/postgresql&user=axon_app", "axon"),
    ("postgresql://u:p@127.0.0.1:5432/axon_rehearsal", "axon_rehearsal"),
    ("postgresql:///?host=/run&dbname=axon_restore_test", "axon_restore_test"),
    ("postgresql://127.0.0.1", None),
])
def test_the_database_of_a_dsn(dsn, name):
    assert wayback.dsn_database(dsn) == name


@pytest.mark.parametrize("args", [
    ["0014"], ["0013", "--read-only"], ["0013", "--full"]])
def test_another_database_exits_3_before_connecting(monkeypatch, args):
    import asyncpg

    def no_connect(*a, **k):
        raise AssertionError("connected")

    monkeypatch.setattr(asyncpg, "connect", no_connect)
    result = invoke(["db", "way-back", *args, "--database", "axon"],
                    {"AXON_PG_URL": "postgresql://u:p@127.0.0.1:1/other"})
    assert result.exit_code == 3, result.output
    assert "database_mismatch" in result.output


def test_0013_takes_exactly_one_form():
    env = {"AXON_PG_URL": "postgresql://u:p@127.0.0.1:1/axon"}
    assert invoke(["db", "way-back", "0013", "--database", "axon"], env).exit_code == 1
    assert invoke(["db", "way-back", "0013", "--read-only", "--full", "--database", "axon"],
                  env).exit_code == 1
    assert invoke(["db", "way-back", "0014", "--full", "--database", "axon"], env).exit_code == 1


# --- Postgres ---------------------------------------------------------------------------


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


@pytest.mark.pg
def test_way_back_0014_keeps_every_item_and_can_be_applied_again(migrated):
    db = migrated
    assert asyncio.run(_app(db.app)) is None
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


@pytest.mark.pg
def test_way_back_0013_with_0014_applied_exits_5(migrated):
    db = migrated
    before = asyncio.run(_tables(db.admin))
    for form in ("--read-only", "--full"):
        result = _way_back(db, "0013", form)
        assert result.exit_code == 5, result.output
        assert "way_back_order" in result.output
    assert asyncio.run(_tables(db.admin)) == before


@pytest.mark.pg
def test_full_refuses_a_partitioned_row_and_read_only_then_runs(migrated):
    db = migrated
    assert asyncio.run(_app(db.app)) is None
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


@pytest.mark.pg
def test_full_without_a_partitioned_row_drops_the_guard(migrated):
    db = migrated
    assert _way_back(db, "0014").exit_code == 0
    result = _way_back(db, "0013", "--full")
    assert result.exit_code == 0, result.output
    after = asyncio.run(_tables(db.admin))
    assert after["guards"] == 0 and after["applied"] == 0
    assert invoke(["db", "migrate"], db.env()).exit_code == 0
    again = asyncio.run(_tables(db.admin))
    assert again["guards"] > 0 and again["function"] is not None


# --- the rehearsal script (it runs for real in the vps-kit job, crit 28) ----------------

SCRIPT = Path(__file__).resolve().parents[2] / "deploy" / "vps" / "rehearse-migration.sh"


@pytest.mark.skipif(__import__("os").geteuid() == 0, reason="checks the non-root refusal")
def test_the_rehearsal_refuses_without_root():
    import subprocess

    done = subprocess.run(["bash", str(SCRIPT), "--lock", "/nonexistent"],  # noqa: S603, S607
                          capture_output=True, text=True, check=False)
    assert done.returncode == 2
    assert "run as root" in done.stderr


def test_the_rehearsal_has_ten_steps_and_only_its_database():
    text = SCRIPT.read_text(encoding="utf-8")
    steps = sorted({int(n) for n in re.findall(r"(?:expect_exit|pass|fail) (\d+)\b", text)})
    assert steps == list(range(1, 11))
    assert 'if [ "$DB" != axon_rehearsal ]' in text
    assert "REHEARSAL PASS 10/10" in text
    assert "dropdb" in text and "runuser -u postgres" in text
    assert "PGPASSWORD" not in text and "password=" not in text
