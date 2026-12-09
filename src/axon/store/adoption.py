"""`axon partition adopt-legacy`: a person gives the legacy rows of one project, or the
rows with no project, a partition (Fase 3, S4).

A legacy row is one written before migration 0013: no partition and no origin. No read
returns it. Adoption sets its `identity_partition`, and nothing else: the origin stays
NULL, so every read delivers it marked `[origin unknown]`, and the guard keeps it
read-only. In each database, one transaction first inserts the `provenance.adoption`
row, then updates the rows; the guard of 0013 accepts the change from NULL only with
that row in the same transaction. The store goes first, the legacy lessons database
second, with the same `adoption_id`; a run stopped between the two leaves the
remaining lessons unreadable, and a second run with the same scope adopts them.

Fase 4 (crit 5, door 3): WHERE `AXON_OWNER_ROLE` is set, the store's adoption is the call
of `provenance.adopt_legacy`, a SECURITY DEFINER function of the owner role that only the
migrate role may execute; the app role, which cannot write `provenance.adoption`, gets
42501. The function holds the same rules as this module.
"""

from __future__ import annotations

import getpass
import json
import os
import sys
from dataclasses import dataclass

import asyncpg

from axon.identity import require_identity
from axon.store import pg_migrations

#: Per item table, the SQL of the project a row belongs to; None: the table has none,
#: so its rows are adopted only with `--unscoped`.
PROJECT_OF: dict[str, str | None] = {
    "decisions": "frontmatter->>'repo'",
    "adr": "project",
    "sessions": "repo",
    "session_memory": "project",
    "session_note": "project",
    "code_change": None,
    "failure_record": "project",
    "outcome_record": "project",
    "activity_sessions": "project",
    "activity_events": (
        "(SELECT s.project FROM public.activity_sessions s"
        " WHERE s.session_id = activity_events.session_id)"
    ),
    "activity_evidence_links": (
        "(SELECT s.project FROM public.activity_sessions s"
        " WHERE s.session_id = activity_evidence_links.session_id)"
    ),
    "lessons": None,
}


@dataclass(frozen=True)
class AdoptionScope:
    """`--project <name>` (project set) or `--unscoped` (project None)."""

    project: str | None

    @property
    def label(self) -> str:
        return f"project:{self.project}" if self.project is not None else "unscoped"

    def where(self, table: str) -> tuple[str, list[str]] | None:
        """The condition on `table`'s rows in this scope and its arguments, or None when
        no row of the table can be in it."""
        expr = PROJECT_OF[table]
        if self.project is None:
            return ("TRUE", []) if expr is None else (f"{expr} IS NULL", [])
        if expr is None:
            return None
        return f"{expr} = $1", [self.project]


def is_terminal() -> bool:
    """stdin and stdout are both a terminal: a person is at the keyboard."""
    return sys.stdin.isatty() and sys.stdout.isatty()


def terminal_name() -> str:
    for fd in (0, 1):
        try:
            return os.ttyname(fd)
        except OSError:
            continue
    return "unknown"


def os_user() -> str:
    try:
        return getpass.getuser()
    except Exception:  # noqa: BLE001 - no user name is an answer too
        return "unknown"


async def _tables(con: asyncpg.Connection, tables: tuple[str, ...]) -> list[str]:
    return [
        t for t in tables
        if await con.fetchval("SELECT to_regclass($1)", f"public.{t}") is not None
    ]


async def legacy_counts(
    con: asyncpg.Connection, scope: AdoptionScope, tables: tuple[str, ...] = tuple(PROJECT_OF)
) -> dict[str, int]:
    """Legacy rows of each table in `scope` (0 for a table it cannot reach)."""
    counts: dict[str, int] = {}
    for table in await _tables(con, tables):
        where = scope.where(table)
        if where is None:
            counts[table] = 0
            continue
        condition, args = where
        counts[table] = await con.fetchval(
            f"SELECT count(*) FROM public.{table}"  # noqa: S608 - a name from PROJECT_OF
            f" WHERE identity_partition IS NULL AND origin_agent IS NULL AND {condition}",
            *args,
        )
    return counts


async def adopt(
    con: asyncpg.Connection,
    *,
    adoption_id: str,
    partition: str,
    scope: AdoptionScope,
    tables: tuple[str, ...] = tuple(PROJECT_OF),
    user: str,
    terminal: str,
) -> dict[str, int]:
    """In one transaction: the adoption row, then the scope's legacy rows set to
    `partition`. Returns the rows changed per table; nothing at all when there are none."""
    require_identity()
    if os.environ.get("AXON_OWNER_ROLE", "").strip() and await con.fetchval(
        "SELECT to_regprocedure($1)", ADOPT_FUNCTION
    ) is not None:
        return await _adopt_by_function(
            con, adoption_id=adoption_id, partition=partition, scope=scope, user=user,
            terminal=terminal)
    async with con.transaction():
        counts = await legacy_counts(con, scope, tables)
        if not any(counts.values()):
            return counts
        await con.execute(
            "INSERT INTO provenance.adoption"
            " (adoption_id, identity_partition, scope, counts, os_user, terminal)"
            " VALUES ($1, $2, $3, $4::jsonb, $5, $6)",
            adoption_id, partition, scope.label, json.dumps(counts, sort_keys=True), user,
            terminal,
        )
        changed: dict[str, int] = {}
        for table, count in counts.items():
            where = scope.where(table)
            if not count or where is None:
                changed[table] = 0
                continue
            condition, args = where
            slot = f"${len(args) + 1}"
            status = await con.execute(
                f"UPDATE public.{table} SET identity_partition = {slot}"  # noqa: S608
                f" WHERE identity_partition IS NULL AND origin_agent IS NULL AND {condition}",
                *args, partition,
            )
            changed[table] = int(status.split()[-1])
        return changed


ADOPT_FUNCTION = "provenance.adopt_legacy(text, text, boolean, uuid, text, text)"


async def _adopt_by_function(
    con: asyncpg.Connection, *, adoption_id: str, partition: str, scope: AdoptionScope,
    user: str, terminal: str,
) -> dict[str, int]:
    """`provenance.adopt_legacy` (0014): one transaction, inside the function."""
    import uuid

    result = await con.fetchval(
        "SELECT provenance.adopt_legacy($1, $2, $3, $4, $5, $6)::text",
        partition, scope.project, scope.project is None, uuid.UUID(hex=adoption_id), user,
        terminal,
    )
    return {table: int(n) for table, n in json.loads(result).items()}


async def legacy_counts_at(
    dsn: str, scope: AdoptionScope, tables: tuple[str, ...] = tuple(PROJECT_OF)
) -> dict[str, int]:
    """`legacy_counts` on its own connection to `dsn`."""
    con = await pg_migrations.owner_connect(dsn)
    try:
        return await legacy_counts(con, scope, tables)
    finally:
        await con.close()


async def adopt_at(dsn: str, **kwargs) -> dict[str, int]:
    """`adopt` on its own connection to `dsn`: one database, one transaction."""
    con = await pg_migrations.owner_connect(dsn)
    try:
        return await adopt(con, **kwargs)
    finally:
        await con.close()


def after_store_commit() -> None:
    """Between the store's commit and the legacy lessons database's. Tests replace it
    to stop the run there (crit 28)."""
