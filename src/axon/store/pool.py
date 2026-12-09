"""The connection pools of the store's repositories (Fase 4, crit 19).

- `AXON_STATEMENT_TIMEOUT_MS`: every pooled connection runs with that `statement_timeout`.
- A call on a connection that died (Postgres restarted, the backend was terminated) is run
  once more on a new connection, so a restart does not fail the next call.

With the variable unset a pool is as before.
"""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

import asyncpg

STATEMENT_TIMEOUT_ENV = "AXON_STATEMENT_TIMEOUT_MS"

#: A connection that cannot be used again: closed, broken, or ended by the server.
DEAD_CONNECTION = (
    asyncpg.ConnectionDoesNotExistError,
    asyncpg.InterfaceError,
    asyncpg.exceptions.AdminShutdownError,
    ConnectionResetError,
)

_T = TypeVar("_T")


def statement_timeout_ms() -> int | None:
    raw = os.environ.get(STATEMENT_TIMEOUT_ENV, "").strip()
    if not raw:
        return None
    value = int(raw)
    if value <= 0:
        raise ValueError(f"{STATEMENT_TIMEOUT_ENV} must be a positive number of milliseconds")
    return value


async def create_pool(dsn: str, **kwargs: Any) -> asyncpg.Pool:
    """`asyncpg.create_pool`, with the statement timeout when the variable is set."""
    timeout = statement_timeout_ms()
    if timeout is not None:
        settings = dict(kwargs.pop("server_settings", None) or {})
        settings["statement_timeout"] = str(timeout)
        kwargs["server_settings"] = settings
    return await asyncpg.create_pool(dsn, **kwargs)


async def run_on(pool: asyncpg.Pool, call: Callable[[asyncpg.Connection], Awaitable[_T]]) -> _T:
    """`call` on a pooled connection; once more on a new one when that connection is dead."""
    try:
        async with pool.acquire() as con:
            return await call(con)
    except DEAD_CONNECTION:
        await pool.expire_connections()
        async with pool.acquire() as con:
            return await call(con)
