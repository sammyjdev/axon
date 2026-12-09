"""What `axon db` does to the store's database, on a connection of its own (Fase 4).

Kept under `axon/store/`, the only place a database driver is imported.
"""

from __future__ import annotations

from axon.store import pg_migrations


async def migrate(dsn: str, *, owner_role: str | None, app_role: str | None) -> list[str]:
    """`axon db migrate`: the versions applied (crit 1, 3). The reads before the first
    file are made as the owner too, since the migrate role reads nothing on its own."""
    con = await pg_migrations.owner_connect(dsn)
    try:
        return await pg_migrations.migrate_as_owner(
            con, owner_role=owner_role, app_role=app_role)
    finally:
        await con.close()


async def status(dsn: str, *, app_role: str | None) -> tuple[set[str], list[str], list[str]]:
    """`axon db status`: (applied, pending, missing grant lines), read as the owner."""
    con = await pg_migrations.owner_connect(dsn)
    try:
        applied = await pg_migrations.applied_versions(con)
        pending = await pg_migrations.pending_versions(con)
        missing = await pg_migrations.missing_grants(con, app_role) if app_role else []
        return applied, pending, missing
    finally:
        await con.close()
