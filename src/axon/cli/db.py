"""`axon db`: the database of the store as an operator handles it (Fase 4).

- `migrate`: apply the pending migrations, as `AXON_OWNER_ROLE` when it is set, then the
  grants of `AXON_APP_ROLE` (crit 1, 3).
- `status`: the applied and pending versions and each missing grant (crit 3).

The DSN is the store's (`AXON_PG_URL`). Nothing here prints a DSN or a password.
"""

from __future__ import annotations

import asyncio
import os

import typer

from axon.store import pg_migrations

db_app = typer.Typer(help="The store's database: migrate, status, way back, dump, restore check.")


def _dsn() -> str:
    from axon.store import resolve_dsn

    return resolve_dsn("default")


def _roles() -> tuple[str | None, str | None]:
    try:
        owner = pg_migrations.role_name(
            os.environ.get(pg_migrations.OWNER_ROLE_ENV), pg_migrations.OWNER_ROLE_ENV)
        app = pg_migrations.role_name(
            os.environ.get(pg_migrations.APP_ROLE_ENV), pg_migrations.APP_ROLE_ENV)
    except ValueError as exc:
        typer.echo(f"axon db: {exc}", err=True)
        raise typer.Exit(1) from None
    return owner, app


@db_app.command("migrate")
def migrate() -> None:
    """Apply the pending migrations (as AXON_OWNER_ROLE when set), then the grants of
    AXON_APP_ROLE when set."""
    from axon.store import admin

    owner, app = _roles()
    applied = asyncio.run(admin.migrate(_dsn(), owner_role=owner, app_role=app))
    listed = f" ({', '.join(applied)})" if applied else ""
    typer.echo(f"migrated: {len(applied)} applied{listed}")
    if app is not None:
        typer.echo(f"grants: applied to {app}")


@db_app.command("status")
def status() -> None:
    """Print the applied and pending versions and each missing grant of AXON_APP_ROLE.
    Exit 0 with nothing pending and no grant missing, 3 otherwise."""
    from axon.store import admin

    _, app = _roles()
    applied, pending, missing = asyncio.run(admin.status(_dsn(), app_role=app))
    typer.echo(f"applied {len(applied)}, pending {len(pending)}")
    for version in pending:
        typer.echo(f"pending {version}")
    for line in missing:
        typer.echo(line)
    if pending or missing:
        raise typer.Exit(3)


@db_app.command("way-back")
def way_back(
    version: str = typer.Argument(..., help="0014 | 0013"),
    database: str = typer.Option(..., "--database", help="Must be the DSN's database"),
    read_only: bool = typer.Option(False, "--read-only", help="0013: the read-only form"),
    full: bool = typer.Option(False, "--full", help="0013: the full form"),
) -> None:
    """Run a documented way back in one transaction (docs/storage.md). G-ops on a server.
    Exit 3: another database; 4: --full with a partitioned row; 5: 0013 before 0014."""
    from axon.store import wayback

    if version == "0013" and read_only == full:
        typer.echo("axon db way-back 0013: give exactly one of --read-only or --full", err=True)
        raise typer.Exit(1)
    if version == "0014" and (read_only or full):
        typer.echo("axon db way-back 0014 takes no form", err=True)
        raise typer.Exit(1)
    owner, _ = _roles()
    mode = "read-only" if read_only else "full" if full else None
    try:
        line = asyncio.run(wayback.way_back(
            _dsn(), version, database=database, mode=mode, owner_role=owner))
    except wayback.WayBackRefused as refused:
        typer.echo(refused.line, err=True)
        raise typer.Exit(refused.exit_code) from None
    typer.echo(line)
