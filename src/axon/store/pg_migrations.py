"""Versioned Postgres migration runner (MS-4 / #30).

Mirrors the SQLite ``SessionStore._apply_migrations`` contract for asyncpg:

- a ``schema_version(version text PRIMARY KEY, applied_at timestamptz)`` table tracks
  which migrations have run,
- ``*.sql`` files in the migrations directory are applied in filename order,
- each file's stem is recorded so re-running is a no-op (idempotent),
- a new versioned file is applied exactly once on the next run.

The session baseline DDL lives in ``migrations/pg/0001_session_baseline.sql``. Every
table AXON has comes from a file there (F1.1a); no repository creates one in code.
"""
from __future__ import annotations

import os
import re
from datetime import UTC, datetime
from pathlib import Path

import asyncpg

from axon.store.errors import StoreSchemaBehind, StoreSchemaTooNew

# pg-specific migrations live in their own subdir so they never collide with the
# SQLite migrations one directory up.
PG_MIGRATIONS_DIR = Path(__file__).parent / "migrations" / "pg"

#: The permissions of the app role, applied by `axon db migrate` (Fase 4, crit 3).
GRANTS_SQL = Path(__file__).parent / "migrations" / "grants.sql"

#: `0`: this process opens the store without DDL and refuses a pending migration
#: (`schema_behind`); only `axon db migrate` applies one (Fase 4, crit 2).
MIGRATE_ON_OPEN_ENV = "AXON_MIGRATE_ON_OPEN"
#: The role `axon db migrate` sets before the first file: the owner of every object.
OWNER_ROLE_ENV = "AXON_OWNER_ROLE"
#: The role of the service, which `axon db migrate` grants DML to and nothing more.
APP_ROLE_ENV = "AXON_APP_ROLE"

_ROLE_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")

# Serializes concurrent initializers (#187).
_MIGRATION_LOCK_KEY = 7101870187
# Bounds each lock wait, the advisory one included, so it must come first in the
# transaction. A longer wait raises LockNotAvailableError and records nothing.
_SET_LOCK_TIMEOUT = "SET LOCAL lock_timeout = '5s'"


async def apply_pg_migrations(
    con: asyncpg.Connection, migrations_dir: Path = PG_MIGRATIONS_DIR
) -> None:
    """Apply pending Postgres SQL migrations in filename order.

    Tracks applied versions in ``schema_version`` (version = file stem). Already
    applied versions are skipped, so calling this repeatedly is safe. Each
    migration runs inside a transaction together with its bookkeeping insert so a
    failure leaves no half-applied version recorded. One process at a time applies
    a file, and no lock is waited on for more than 5 seconds.
    """
    async with con.transaction():
        await con.execute(_SET_LOCK_TIMEOUT)
        await con.execute(
            "CREATE TABLE IF NOT EXISTS schema_version ("
            " version text PRIMARY KEY, applied_at timestamptz NOT NULL)"
        )
    rows = await con.fetch("SELECT version FROM schema_version")
    applied = {r["version"] for r in rows}

    for path in sorted(migrations_dir.glob("*.sql")):
        if path.stem in applied:
            continue
        sql = path.read_text(encoding="utf-8")
        async with con.transaction():
            await con.execute(_SET_LOCK_TIMEOUT)
            await con.execute("SELECT pg_advisory_xact_lock($1)", _MIGRATION_LOCK_KEY)
            # another process may have applied it while this one waited
            if await con.fetchval("SELECT 1 FROM schema_version WHERE version = $1", path.stem):
                continue
            await con.execute(sql)
            await con.execute(
                "INSERT INTO schema_version (version, applied_at) VALUES ($1, $2)",
                path.stem,
                datetime.now(UTC),
            )


def _number(version: str) -> str:
    return version.split("_", 1)[0]


async def refuse_newer_schema(
    con: asyncpg.Connection, migrations_dir: Path = PG_MIGRATIONS_DIR
) -> None:
    """Raise StoreSchemaTooNew when the database has a version this code does not ship
    and which is newer than everything it does."""
    if await con.fetchval("SELECT to_regclass('schema_version')") is None:
        return
    shipped = max(_number(path.stem) for path in migrations_dir.glob("*.sql"))
    recorded = [
        _number(row["version"]) for row in await con.fetch("SELECT version FROM schema_version")
    ]
    newest = max((v for v in recorded if v.isdigit()), key=int, default=shipped)
    if int(newest) > int(shipped):
        raise StoreSchemaTooNew(newest, shipped)


def migrate_on_open() -> bool:
    """False when `AXON_MIGRATE_ON_OPEN=0`: then no open applies a migration."""
    return os.environ.get(MIGRATE_ON_OPEN_ENV, "").strip() != "0"


async def applied_versions(con: asyncpg.Connection) -> set[str]:
    if await con.fetchval("SELECT to_regclass('schema_version')") is None:
        return set()
    return {r["version"] for r in await con.fetch("SELECT version FROM schema_version")}


async def pending_versions(
    con: asyncpg.Connection, migrations_dir: Path = PG_MIGRATIONS_DIR
) -> list[str]:
    """The shipped migrations this database has not applied, in order. Reads only."""
    applied = await applied_versions(con)
    return [p.stem for p in sorted(migrations_dir.glob("*.sql")) if p.stem not in applied]


async def refuse_behind(con: asyncpg.Connection, migrations_dir: Path = PG_MIGRATIONS_DIR) -> None:
    """StoreSchemaBehind when a shipped migration is not applied."""
    pending = await pending_versions(con, migrations_dir)
    if pending:
        raise StoreSchemaBehind(pending)


async def bring_up_to_date(
    con: asyncpg.Connection, migrations_dir: Path = PG_MIGRATIONS_DIR
) -> None:
    """What an open does: apply what is pending or, with `AXON_MIGRATE_ON_OPEN=0`, refuse
    a pending migration and write nothing."""
    if migrate_on_open():
        await apply_pg_migrations(con, migrations_dir)
    else:
        await refuse_behind(con, migrations_dir)


async def act_as_owner(con: asyncpg.Connection) -> bool:
    """`SET ROLE` to `AXON_OWNER_ROLE` when this login is a member of it and no superuser:
    the migrate role holds the owner `WITH INHERIT FALSE`, so it reads and adopts only as
    the owner. The app role is no member and stays itself (door 2)."""
    owner = role_name(os.environ.get(OWNER_ROLE_ENV), OWNER_ROLE_ENV)
    if owner is None:
        return False
    if await con.fetchval("SELECT to_regrole($1)", owner) is None:
        return False
    if await con.fetchval(
        "SELECT NOT r.rolsuper AND pg_has_role(session_user, $1, 'MEMBER')"
        " FROM pg_roles r WHERE r.rolname = session_user", owner):
        await con.execute(f'SET ROLE "{owner}"')
        return True
    return False


async def owner_connect(dsn: str) -> asyncpg.Connection:
    """A connection to `dsn` acting as the owner role where `act_as_owner` allows it."""
    con = await asyncpg.connect(dsn)
    try:
        await act_as_owner(con)
    except BaseException:
        await con.close()
        raise
    return con


async def open_database(dsn: str, *, migrate: bool) -> str | None:
    """Refuse a newer schema, apply what is pending, and return the lessons route.
    With `AXON_MIGRATE_ON_OPEN=0` a pending migration is refused, not applied."""
    con = await owner_connect(dsn)
    try:
        await refuse_newer_schema(con)
        if migrate:
            await bring_up_to_date(con)
        if await con.fetchval("SELECT to_regclass('store_meta')") is None:
            return None
        return await con.fetchval("SELECT value FROM store_meta WHERE key = 'lessons_location'")
    finally:
        await con.close()


async def migrate_database(dsn: str) -> None:
    """Apply what is pending over a connection of its own (refused with
    `AXON_MIGRATE_ON_OPEN=0`)."""
    con = await asyncpg.connect(dsn)
    try:
        await bring_up_to_date(con)
    finally:
        await con.close()


def role_name(value: str | None, env: str) -> str | None:
    """A role name from `env`, checked: it is put into SQL as an identifier."""
    if value is None or not value.strip():
        return None
    if not _ROLE_NAME.fullmatch(value):
        raise ValueError(f"{env} is not a plain role name")
    return value


def grants_sql(app_role: str, login_role: str) -> str:
    """`grants.sql` for these two roles (names checked by `role_name`)."""
    for name in (app_role, login_role):
        if not _ROLE_NAME.fullmatch(name):
            raise ValueError("not a plain role name")
    text = GRANTS_SQL.read_text(encoding="utf-8")
    return text.replace("__APP_ROLE__", app_role).replace("__LOGIN_ROLE__", login_role)


async def migrate_as_owner(
    con: asyncpg.Connection,
    *,
    owner_role: str | None,
    app_role: str | None,
    migrations_dir: Path = PG_MIGRATIONS_DIR,
) -> list[str]:
    """`axon db migrate` (Fase 4, crit 1 and 3): `SET ROLE` to the owner role, when one is
    given, before the first file; apply what is pending; then, with an app role, apply
    `grants.sql`. Returns the versions applied."""
    await refuse_newer_schema(con, migrations_dir)
    before = await pending_versions(con, migrations_dir)
    login = await con.fetchval("SELECT session_user")
    if owner_role is not None:
        await con.execute(f'SET ROLE "{owner_role}"')
    try:
        await apply_pg_migrations(con, migrations_dir)
        if app_role is not None:
            async with con.transaction():
                await con.execute(grants_sql(app_role, login))
    finally:
        if owner_role is not None:
            await con.execute("RESET ROLE")
    return before


#: Per object: the privileges the app role must hold (crit 3). Read by `axon db status`.
APP_TABLE_PRIVILEGES = ("SELECT", "INSERT", "UPDATE", "DELETE")
#: Never granted to the app role.
APP_FORBIDDEN = ("TRUNCATE", "REFERENCES", "TRIGGER")
ADOPT_FUNCTION = (
    "provenance.adopt_legacy(text, text, boolean, uuid, text, text)"
)


async def missing_grants(con: asyncpg.Connection, app_role: str) -> list[str]:
    """Each permission of crit 3 the app role lacks, and each one it must not have,
    as one line. Empty when the role is as `grants.sql` leaves it."""
    if not await con.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", app_role):
        return [f"role {app_role} does not exist"]
    out: list[str] = []
    tables = await con.fetch(
        "SELECT schemaname || '.' || tablename AS t FROM pg_tables"
        " WHERE schemaname IN ('public', 'consolidation', 'provenance') ORDER BY 1"
    )
    special = {
        "public.schema_version": ("SELECT",),
        "provenance.adoption": ("SELECT",),
        "provenance.applied": ("SELECT",),
        "provenance.process_session": ("INSERT", "SELECT"),
    }
    for row in tables:
        table = row["t"]
        if table.startswith("provenance.") and table not in special:
            continue
        want = special.get(table, APP_TABLE_PRIVILEGES)
        for privilege in want:
            if not await con.fetchval(
                "SELECT has_table_privilege($1, $2, $3)", app_role, table, privilege
            ):
                out.append(f"missing {privilege} on {table}")
        for privilege in (*APP_FORBIDDEN, *(p for p in APP_TABLE_PRIVILEGES if p not in want)):
            if await con.fetchval(
                "SELECT has_table_privilege($1, $2, $3)", app_role, table, privilege
            ):
                out.append(f"excess {privilege} on {table}")
    for schema in ("public", "consolidation", "provenance"):
        if await con.fetchval("SELECT to_regnamespace($1)", schema) is None:
            continue
        if not await con.fetchval("SELECT has_schema_privilege($1, $2, 'USAGE')", app_role, schema):
            out.append(f"missing USAGE on schema {schema}")
        if await con.fetchval("SELECT has_schema_privilege($1, $2, 'CREATE')", app_role, schema):
            out.append(f"excess CREATE on schema {schema}")
    sequences = await con.fetch(
        "SELECT schemaname || '.' || sequencename AS s FROM pg_sequences"
        " WHERE schemaname IN ('public', 'consolidation', 'provenance') ORDER BY 1"
    )
    for row in sequences:
        for privilege in ("USAGE", "SELECT"):
            if not await con.fetchval(
                "SELECT has_sequence_privilege($1, $2, $3)", app_role, row["s"], privilege
            ):
                out.append(f"missing {privilege} on sequence {row['s']}")
    if await con.fetchval("SELECT to_regprocedure($1)", ADOPT_FUNCTION) is not None:
        if await con.fetchval(
            "SELECT has_function_privilege($1, $2, 'EXECUTE')", app_role, ADOPT_FUNCTION
        ):
            out.append(f"excess EXECUTE on {ADOPT_FUNCTION}")
    if await con.fetchval(
        "SELECT count(*) FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member"
        " WHERE r.rolname = $1", app_role
    ):
        out.append(f"excess membership of {app_role}")
    return out


async def ping(dsn: str) -> None:
    con = await asyncpg.connect(dsn)
    try:
        await con.fetchval("SELECT 1")
    finally:
        await con.close()
