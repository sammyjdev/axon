"""S1 (Fase 4, crit 1-5): the service has no owner power; only the migrate role migrates
and adopts. Postgres only; runs in CI, on a database of its own with three new roles."""

from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.pg

pytest.importorskip("testcontainers.postgres")
import asyncpg  # noqa: E402

from tests._store_helpers import fetch, value  # noqa: E402
from tests.fase4._roles import invoke, roles_database  # noqa: E402
from tests.partition import _rows as R  # noqa: E402


@pytest.fixture
def db():
    with roles_database() as made:
        yield made


@pytest.fixture
def migrated(db):
    result = invoke(["db", "migrate"], db.env())
    assert result.exit_code == 0, result.output
    return db


def test_migrate_sets_the_owner_role_and_applies_every_file(migrated):
    db = migrated
    from axon.store.pg_migrations import PG_MIGRATIONS_DIR

    shipped = sorted(p.stem for p in PG_MIGRATIONS_DIR.glob("*.sql"))
    assert "0014_adopt_definer" in shipped
    rows = asyncio.run(fetch(db.admin, "SELECT version FROM schema_version ORDER BY 1"))
    assert [r["version"] for r in rows] == shipped

    owners = asyncio.run(fetch(db.admin, """
        SELECT 'rel ' || n.nspname || '.' || c.relname AS what, r.rolname AS owner
          FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
          JOIN pg_roles r ON r.oid = c.relowner
         WHERE n.nspname IN ('public', 'consolidation', 'provenance')
        UNION ALL
        SELECT 'fn ' || n.nspname || '.' || p.proname, r.rolname
          FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
          JOIN pg_roles r ON r.oid = p.proowner
         WHERE n.nspname IN ('public', 'consolidation', 'provenance')
        UNION ALL
        SELECT 'schema ' || n.nspname, r.rolname
          FROM pg_namespace n JOIN pg_roles r ON r.oid = n.nspowner
         WHERE n.nspname IN ('consolidation', 'provenance')
    """))
    assert len(owners) > 30
    assert {r["owner"] for r in owners} == {db.owner_role}, [
        r for r in owners if r["owner"] != db.owner_role]
    triggers = asyncio.run(value(
        db.admin, "SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal"))
    assert triggers > 0  # a trigger belongs to its table, owned above

    status = invoke(["db", "status"], db.env())
    assert status.exit_code == 0, status.output
    assert f"applied {len(shipped)}, pending 0" in status.output

    again = invoke(["db", "migrate"], db.env())
    assert again.exit_code == 0 and "migrated: 0 applied" in again.output
    assert invoke(["db", "status"], db.env()).exit_code == 0


def test_status_names_a_missing_grant_and_exits_3(migrated):
    db = migrated
    asyncio.run(_exec(db.admin, f"REVOKE DELETE ON public.decisions FROM {db.app_role}"))
    status = invoke(["db", "status"], db.env())
    assert status.exit_code == 3
    assert "missing DELETE on public.decisions" in status.output
    assert invoke(["db", "migrate"], db.env()).exit_code == 0
    assert invoke(["db", "status"], db.env()).exit_code == 0


def test_status_of_an_empty_database_lists_every_file_pending(db):
    status = invoke(["db", "status"], db.env())
    assert status.exit_code == 3
    from axon.store.pg_migrations import PG_MIGRATIONS_DIR

    n = len(list(PG_MIGRATIONS_DIR.glob("*.sql")))
    assert f"applied 0, pending {n}" in status.output


def test_without_the_owner_role_it_runs_as_the_login_role(db):
    env = {"AXON_PG_URL": db.admin, "AXON_OWNER_ROLE": "", "AXON_APP_ROLE": ""}
    assert invoke(["db", "migrate"], env).exit_code == 0
    owner = asyncio.run(value(
        db.admin, "SELECT r.rolname FROM pg_class c JOIN pg_roles r ON r.oid = c.relowner"
        " WHERE c.oid = 'public.decisions'::regclass"))
    assert owner == asyncio.run(value(db.admin, "SELECT current_user"))


def test_a_role_name_that_is_not_plain_is_refused(db):
    result = invoke(["db", "migrate"], db.env(AXON_APP_ROLE='x"; DROP TABLE y; --'))
    assert result.exit_code == 1
    assert "not a plain role name" in result.output
    assert asyncio.run(value(db.admin, "SELECT to_regclass('schema_version')")) is None


async def _exec(dsn: str, sql: str, *args) -> None:
    con = await asyncpg.connect(dsn)
    try:
        await con.execute(sql, *args)
    finally:
        await con.close()


async def _control(con: asyncpg.Connection) -> None:
    """The positive control: the app role inserts and reads one item of its partition."""
    sid = await R.session(con, "app-control")
    await R.insert(con, "decisions", 1, R.stamp(sid=sid))
    assert await con.fetchval(
        "SELECT count(*) FROM decisions WHERE identity_partition = 'personal'") == 1


REFUSED = {
    "update_partition": "UPDATE decisions SET identity_partition = 'client'",
    "update_origin": "UPDATE decisions SET origin_agent = 'someone-else'",
    "disable_trigger": "ALTER TABLE decisions DISABLE TRIGGER ALL",
    "replication_role": "SET session_replication_role = replica",
    "truncate": "TRUNCATE decisions",
    "insert_adoption": (
        "INSERT INTO provenance.adoption"
        " (adoption_id, identity_partition, scope, counts, os_user, terminal)"
        " VALUES ('x', 'personal', 'unscoped', '{}', 'u', 't')"),
    "drop_guard": "DROP FUNCTION provenance.guard_item() CASCADE",
    "create_table": "CREATE TABLE public.x (i int)",
    "set_role_owner": "SET ROLE {owner}",
}


@pytest.mark.parametrize("name", sorted(REFUSED))
def test_the_app_role_is_refused(migrated, name):
    db = migrated

    async def run() -> tuple[str | None, list]:
        con = await asyncpg.connect(db.app)
        try:
            await _control(con)
            try:
                await con.execute(REFUSED[name].replace("{owner}", db.owner_role))
            except asyncpg.PostgresError as exc:
                return exc.sqlstate, []
            return None, []
        finally:
            await con.close()

    before = asyncio.run(_state(db.admin))
    code, _ = asyncio.run(run())
    assert code == "42501", name
    after = asyncio.run(_state(db.admin))
    # the control row is the only change
    assert after["decisions"][0] == before["decisions"][0] + 1
    assert {k: v for k, v in after.items() if k not in ("decisions", "process_session")} == {
        k: v for k, v in before.items() if k not in ("decisions", "process_session")}
    assert after["guard"] == 1 and after["x"] is None


async def _state(dsn: str) -> dict:
    con = await asyncpg.connect(dsn)
    try:
        return {
            "decisions": await R.dump(con, "decisions"),
            "process_session": await R.dump(con, "process_session", "provenance"),
            "adoption": await R.dump(con, "adoption", "provenance"),
            "guard": await con.fetchval(
                "SELECT count(*) FROM pg_trigger WHERE tgname = 'provenance_guard'"
                " AND tgrelid = 'public.decisions'::regclass AND tgenabled = 'A'"),
            "x": await con.fetchval("SELECT to_regclass('public.x')"),
        }
    finally:
        await con.close()


async def _legacy_rows(dsn: str, project: str, n: int) -> None:
    """Rows as written before 0013, by the container's superuser with the guard off."""
    con = await asyncpg.connect(dsn)
    try:
        await con.execute("ALTER TABLE public.decisions DISABLE TRIGGER provenance_guard")
        try:
            for i in range(n):
                await con.execute(
                    "INSERT INTO decisions (id, frontmatter, body, created_at)"
                    " VALUES ($1, jsonb_build_object('repo', $2::text), 'legacy', now())",
                    f"dec-9{i:02d}", project)
        finally:
            await con.execute(
                "ALTER TABLE public.decisions ENABLE ALWAYS TRIGGER provenance_guard")
    finally:
        await con.close()


def test_adoption_goes_through_the_definer_function(migrated, monkeypatch):
    db = migrated
    asyncio.run(_legacy_rows(db.admin, "pessoal", 3))

    async def app_call() -> str | None:
        con = await asyncpg.connect(db.app)
        try:
            await con.fetchval(
                "SELECT provenance.adopt_legacy('personal', 'pessoal', false,"
                " gen_random_uuid(), 'u', 't')")
        except asyncpg.PostgresError as exc:
            return exc.sqlstate
        finally:
            await con.close()
        return None

    assert asyncio.run(app_call()) == "42501"
    assert asyncio.run(value(db.admin, "SELECT count(*) FROM provenance.adoption")) == 0

    from axon.store import adoption

    monkeypatch.setattr(adoption, "is_terminal", lambda: True)
    used = []
    real = adoption._adopt_by_function

    async def spy(*args, **kwargs):
        used.append(True)
        return await real(*args, **kwargs)

    monkeypatch.setattr(adoption, "_adopt_by_function", spy)
    from tests._store_helpers import fresh_database

    with fresh_database() as lessons:
        _adopt_through_the_cli(db, used, lessons)


def _adopt_through_the_cli(db, used: list, lessons: str) -> None:
    """adopt-legacy as the migrate role, the legacy lessons in a database of their own
    (the Fase 3 route of a store with no `lessons_location`)."""
    env = db.env(AXON_MIGRATE_ON_OPEN="0", AXON_LESSONS_PG_URL=lessons)
    result = invoke(["partition", "adopt-legacy", "--partition", "personal",
                     "--project", "pessoal"], env, input="personal\n")
    assert result.exit_code == 0, result.output
    assert used == [True]
    assert "store: adopted 3 row(s) into personal" in result.output
    rows = asyncio.run(fetch(
        db.admin, "SELECT identity_partition, scope, counts::text AS counts, os_user"
        " FROM provenance.adoption"))
    assert len(rows) == 1 and rows[0]["identity_partition"] == "personal"
    assert rows[0]["scope"] == "project:pessoal"
    assert asyncio.run(value(
        db.admin, "SELECT count(*) FROM decisions WHERE identity_partition = 'personal'"
        " AND origin_agent IS NULL")) == 3

    again = invoke(["partition", "adopt-legacy", "--partition", "personal",
                    "--project", "pessoal"], env, input="personal\n")
    assert again.exit_code == 0 and "0 rows changed" in again.output


def test_the_function_runs_as_its_owner_with_a_fixed_search_path(migrated):
    rows = asyncio.run(fetch(migrated.admin, """
        SELECT p.prosecdef, p.proconfig, r.rolname,
               has_function_privilege('public', p.oid, 'EXECUTE') AS public_exec
          FROM pg_proc p JOIN pg_roles r ON r.oid = p.proowner
         WHERE p.oid = 'provenance.adopt_legacy(text, text, boolean, uuid, text, text)'
               ::regprocedure"""))
    [row] = rows
    assert row["prosecdef"] is True
    assert row["proconfig"] == ["search_path=pg_catalog, provenance, public"]
    assert row["rolname"] == migrated.owner_role
    assert row["public_exec"] is False


def test_with_migrate_on_open_0_a_pending_store_is_refused_and_untouched(db, monkeypatch):
    monkeypatch.setenv("AXON_PG_URL", db.admin)
    monkeypatch.setenv("AXON_MIGRATE_ON_OPEN", "0")
    from axon.store import StoreSchemaBehind, open_store

    async def open_it() -> None:
        async with open_store("default") as store:
            await store.decisions.ensure_schema()

    with pytest.raises(StoreSchemaBehind) as refused:
        asyncio.run(open_it())
    assert "schema_behind" in str(refused.value)
    assert asyncio.run(value(db.admin, "SELECT to_regclass('schema_version')")) is None

    result = invoke(["status"], {"AXON_PG_URL": db.admin, "AXON_MIGRATE_ON_OPEN": "0"})
    assert result.exit_code == 2
    assert "schema_behind" in result.output
    assert asyncio.run(value(
        db.admin, "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")) == 0


def test_with_migrate_on_open_0_an_up_to_date_store_opens(migrated, monkeypatch):
    monkeypatch.setenv("AXON_PG_URL", migrated.app)
    monkeypatch.setenv("AXON_MIGRATE_ON_OPEN", "0")
    from axon.store import open_store

    async def read() -> list:
        async with open_store("default") as store:
            return await store.decisions.find_decisions_by_repo("nothing", limit=5)

    assert asyncio.run(read()) == []
