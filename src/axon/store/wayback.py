"""`axon db way-back`: the documented ways back of 0015, 0014 and 0013 as commands (Fase 4,
S2; 0015: axon-gravacao-lenta).

Each runs one block in one transaction, as `AXON_OWNER_ROLE` when it is set (the owner
holds the function, the triggers and the bookkeeping rows). Exit codes:

- 3: `--database` is not the database of the DSN (checked before any connection);
- 4: `--full` found a partitioned row (`full_way_back_refused <table> <n>`), nothing changed;
- 5: `0014` while `0015` is applied, or `0013` while `0014` or `0015` is (`way_back_order`),
  nothing changed.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import asyncpg

from axon.store import pg_migrations

WAYBACK_DIR = Path(__file__).parent / "migrations" / "wayback"

ITEM_TABLES = (
    "decisions", "adr", "sessions", "session_memory", "session_note", "code_change",
    "failure_record", "outcome_record", "activity_sessions", "activity_events",
    "activity_evidence_links", "lessons",
)


#: The schema_version row of each way back that takes no form.
_VERSIONS = {"0015": "0015_fold_digest", "0014": "0014_adopt_definer"}


class WayBackRefused(Exception):
    def __init__(self, exit_code: int, line: str) -> None:
        super().__init__(line)
        self.exit_code = exit_code
        self.line = line


def dsn_database(dsn: str) -> str | None:
    """The database a libpq URL names: `?dbname=` first, then the path."""
    parts = urlsplit(dsn)
    query = parse_qs(parts.query)
    if query.get("dbname"):
        return query["dbname"][-1]
    name = parts.path.lstrip("/")
    return name or None


def check_database(dsn: str, database: str) -> None:
    """Exit 3 before any connection when `database` is not the DSN's."""
    if dsn_database(dsn) != database:
        raise WayBackRefused(3, f"database_mismatch {database}")


def block(name: str) -> str:
    return (WAYBACK_DIR / f"{name}.sql").read_text(encoding="utf-8")


async def _set_owner(con: asyncpg.Connection, owner_role: str | None) -> None:
    if owner_role is not None:
        await con.execute(f'SET ROLE "{owner_role}"')


async def partitioned_rows(con: asyncpg.Connection) -> list[tuple[str, int]]:
    """(table, n) for each item table that holds a row with a partition."""
    found = []
    for table in ITEM_TABLES:
        if await con.fetchval("SELECT to_regclass($1)", f"public.{table}") is None:
            continue
        n = await con.fetchval(
            f"SELECT count(*) FROM public.{table}"  # noqa: S608 - a name of ITEM_TABLES
            " WHERE identity_partition IS NOT NULL")
        if n:
            found.append((table, n))
    return found


async def _applied(con: asyncpg.Connection, version: str) -> bool:
    if await con.fetchval("SELECT to_regclass('public.schema_version')") is None:
        return False
    return bool(await con.fetchval(
        "SELECT 1 FROM public.schema_version WHERE version = $1", version))


async def way_back(
    dsn: str, version: str, *, database: str, mode: str | None, owner_role: str | None
) -> str:
    """Run the way back of `version` ('0015', '0014', or '0013' with mode
    'read-only'/'full').
    Returns the line to print; raises WayBackRefused with its exit code."""
    check_database(dsn, database)
    if version in ("0015", "0014") and mode is None:
        name = version
    elif version == "0013" and mode in ("read-only", "full"):
        name = "0013_read_only" if mode == "read-only" else "0013_full"
    else:
        raise WayBackRefused(1, "way_back_unknown")
    con = await pg_migrations.owner_connect(dsn)
    try:
        if version in ("0014", "0013") and await _applied(con, "0015_fold_digest"):
            raise WayBackRefused(5, "way_back_order: run axon db way-back 0015 first")
        if version == "0013" and await _applied(con, "0014_adopt_definer"):
            raise WayBackRefused(5, "way_back_order: run axon db way-back 0014 first")
        if version in ("0015", "0014") and not await _applied(con, _VERSIONS[version]):
            return f"way-back {version}: not applied, nothing to do"
        await _set_owner(con, owner_role)
        try:
            async with con.transaction():
                if mode == "full":
                    found = await partitioned_rows(con)
                    if found:
                        table, n = found[0]
                        raise WayBackRefused(4, f"full_way_back_refused {table} {n}")
                await con.execute(block(name))
        finally:
            if owner_role is not None:
                await con.execute("RESET ROLE")
    finally:
        await con.close()
    return f"way-back {version}{' --' + mode if mode else ''}: done"
