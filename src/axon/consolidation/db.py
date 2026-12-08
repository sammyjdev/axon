"""The one way into a consolidation transaction."""

from __future__ import annotations

import contextlib
import json
from collections.abc import AsyncIterator

import asyncpg

#: The option the guard triggers of 0012 read (door 2).
GUARD_OPTION = "axon.consolidating"


async def init_connection(con: asyncpg.Connection) -> None:
    await con.set_type_codec(
        "jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog"
    )


@contextlib.asynccontextmanager
async def consolidation_transaction(
    con: asyncpg.Connection, *, readonly: bool = False
) -> AsyncIterator[asyncpg.Connection]:
    """A transaction in which Postgres refuses every write to ``public.decisions``."""
    isolation = "repeatable_read" if readonly else None
    async with con.transaction(isolation=isolation, readonly=readonly):
        await con.execute(f"SET LOCAL {GUARD_OPTION} = 'on'")
        yield con
