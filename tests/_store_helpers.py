"""Fresh databases in the suite's shared container, and counters for what opens a store."""

from __future__ import annotations

import asyncio
import contextlib
import os
import sys
import uuid
from collections.abc import AsyncIterator, Iterator
from types import SimpleNamespace
from typing import Any

import pytest


async def execute(dsn: str, sql: str, *args: Any) -> None:
    import asyncpg

    con = await asyncpg.connect(dsn)
    try:
        await con.execute(sql, *args)
    finally:
        await con.close()


async def fetch(dsn: str, sql: str, *args: Any) -> list[dict[str, Any]]:
    import asyncpg

    con = await asyncpg.connect(dsn)
    try:
        return [dict(row) for row in await con.fetch(sql, *args)]
    finally:
        await con.close()


async def value(dsn: str, sql: str, *args: Any) -> Any:
    rows = await fetch(dsn, sql, *args)
    return next(iter(rows[0].values())) if rows else None


@contextlib.contextmanager
def fresh_database() -> Iterator[str]:
    """The DSN of a new empty database in the shared container, dropped at the end."""
    admin = os.environ["AXON_PG_URL"]
    if "axon_tests_have_no_database" in admin:
        pytest.skip("needs the test Postgres container")
    name = f"t_{uuid.uuid4().hex[:12]}"
    asyncio.run(execute(admin, f"CREATE DATABASE {name}"))
    try:
        yield f"{admin.rsplit('/', 1)[0]}/{name}"
    finally:
        asyncio.run(execute(admin, f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))


@contextlib.asynccontextmanager
async def default_store() -> AsyncIterator[Any]:
    """`open_store("default")`; before it exists, the facade that migrated on first use.

    So a test of what is stored fails on what is stored, not on a missing name.
    """
    import axon.store

    if hasattr(axon.store, "open_store"):
        async with axon.store.open_store("default") as store:
            yield store
        return
    from axon.store.session_store import SessionStore

    facade = SessionStore()
    await facade.get_notes("p")
    try:
        yield SimpleNamespace(sessions=facade)
    finally:
        await facade.close()


def count_opens(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    """How often the migration runner ran and `open_store` was called."""
    import axon.store
    from axon.store import pg_migrations

    counts = {"migrations": 0, "open_store": 0}
    runner = pg_migrations.apply_pg_migrations

    async def counted(*args: Any, **kwargs: Any) -> None:
        counts["migrations"] += 1
        await runner(*args, **kwargs)

    for module in list(sys.modules.values()):
        if getattr(module, "__name__", "").startswith("axon.") and (
            getattr(module, "apply_pg_migrations", None) is runner
        ):
            monkeypatch.setattr(module, "apply_pg_migrations", counted)

    original = getattr(axon.store, "open_store", None)
    if original is not None:
        def opened(*args: Any, **kwargs: Any) -> Any:
            counts["open_store"] += 1
            return original(*args, **kwargs)

        monkeypatch.setattr(axon.store, "open_store", opened)
    return counts
