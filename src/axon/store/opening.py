"""`open_store`: the one way to a store (F1.1a door 3).

Before F2.1 there is one identity, `default`, and the only backend is Postgres. A
`Store` hands out the repositories of `axon.store.protocols`; they migrate the database
once per store, when it is opened or, failing that, on the first operation.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from collections.abc import Callable
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING, Any, Self

from axon.store.errors import StoreSchemaBehind, StoreSchemaTooNew, schema_too_new

if TYPE_CHECKING:
    from axon.store.lessons_route import RoutedLessons
    from axon.store.protocols import (
        ActivityRepository,
        DecisionRepository,
        FailureRepository,
        OutcomeRepository,
    )
    from axon.store.session_store import SessionStore

logger = logging.getLogger(__name__)

_DEFAULT_DSN_ENV = "AXON_PG_URL"
#: A failed open is reported by the operation that follows it, not dialled twice.
_OPEN_ERROR_TTL_S = 5.0
#: A server starts with its database down; the first call reports it.
_STARTUP_TIMEOUT_S = 5.0


def _require_default(identity: str) -> None:
    if identity != "default":
        raise ValueError("only the 'default' store exists before F2.1")


def _dsn_env() -> str:
    """The variable that holds the DSN: `AXON_PG_URL`, unless the file an absolute
    AXON_CONFIG names says another. A folder's file never does: the database would
    depend on where a command runs."""
    from axon.config.runtime import _load_toml_payload

    config = os.environ.get("AXON_CONFIG", "")
    if not config.strip() or not Path(config).expanduser().is_absolute():
        return _DEFAULT_DSN_ENV
    table: Any = _load_toml_payload()
    for key in ("storage", "postgres", "identities", "default"):
        table = table.get(key) if isinstance(table, dict) else None
    name = table.get("dsn_env") if isinstance(table, dict) else None
    return name if isinstance(name, str) and name else _DEFAULT_DSN_ENV


def resolve_dsn(identity: str) -> str:
    """The DSN of an identity's store, read now: no import-time copy of it exists."""
    _require_default(identity)
    from axon.config.runtime import _default_pg_url

    name = _dsn_env()
    if name == _DEFAULT_DSN_ENV:
        return os.environ.get(name, _default_pg_url())
    dsn = os.environ.get(name)
    if not dsn:
        raise RuntimeError(
            f"{name} is not set. [storage.postgres.identities.default] names it as the"
            " database of the default store."
        )
    return dsn


class Store:
    """One identity's store. Use it as a context manager, or close it."""

    def __init__(self, dsn: str, *, migrate: bool = True) -> None:
        self.dsn = dsn
        self.lessons_location: str | None = None
        #: Set by `open_process_store`: the process keeps this store until it is closed.
        self.held = False
        self._migrate = migrate
        self._ready = False
        self._ready_lock = asyncio.Lock()
        self._open_error: tuple[Exception, float] | None = None
        self._parts: dict[str, Any] = {}

    async def __aenter__(self) -> Self:
        """Open it. A database that cannot be reached is reported by the first operation,
        so a command that touches no row works without one."""
        try:
            await self.ready()
        except (StoreSchemaTooNew, StoreSchemaBehind):
            raise
        except Exception as exc:  # noqa: BLE001 - raised again by the first operation
            logger.debug("the store could not be opened: %s", exc)
            self._open_error = (exc, time.monotonic())
        return self

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        exc: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        await self.close()

    async def ready(self) -> None:
        """Refuse a newer schema, migrate and read the lessons route, once."""
        if self._ready:
            return
        async with self._ready_lock:
            if self._ready:
                return
            if self._open_error is not None:
                error, at = self._open_error
                self._open_error = None
                if time.monotonic() - at < _OPEN_ERROR_TTL_S:
                    raise error
            from axon.store import pg_migrations

            self.lessons_location = await pg_migrations.open_database(
                self.dsn, migrate=self._migrate
            )
            self._ready = True

    async def ping(self) -> None:
        """Reach the database, and change nothing in it."""
        from axon.store import pg_migrations

        await pg_migrations.ping(self.dsn)

    async def close(self) -> None:
        parts, self._parts = self._parts, {}
        self._ready = False
        for part in parts.values():
            close = getattr(part, "close", None)
            if close is not None:
                await close()

    def _part(self, name: str, build: Callable[[], Any]) -> Any:
        if name not in self._parts:
            made = build()
            # asked of the class: a stand-in may answer to any name
            bind = getattr(type(made), "bind_store", None)
            if bind is not None:
                bind(made, self)
            self._parts[name] = made
        return self._parts[name]

    # The classes are looked up in their modules on each use, so a replaced class is used.

    @property
    def sessions(self) -> SessionStore:
        """Sessions, notes and memories, with the decisions: what every capture needs."""
        from axon.store import session_store

        return self._part("sessions", lambda: session_store.SessionStore("./data/axon.db"))

    @property
    def decisions(self) -> DecisionRepository:
        from axon.store import pg_decision_repository

        return self._part(
            "decisions", lambda: pg_decision_repository.PostgresDecisionRepository(self.dsn)
        )

    @property
    def session_rows(self) -> Any:
        from axon.store import pg_session_repository

        return self._part(
            "session_rows", lambda: pg_session_repository.PostgresSessionRepository(self.dsn)
        )

    @property
    def activity(self) -> ActivityRepository:
        from axon.store import pg_activity_repository

        return self._part(
            "activity", lambda: pg_activity_repository.PostgresActivityRepository(dsn=self.dsn)
        )

    @property
    def memory(self) -> Any:
        """Agent memories as decisions of `openbot-<agent>` (Fase 4)."""
        from axon.store import memory

        return self._part("memory", lambda: memory.MemoryRepository(self.dsn))

    @property
    def failures(self) -> FailureRepository:
        from axon.store import failure_store

        return self._part("failures", lambda: failure_store.FailureStore(self.dsn))

    @property
    def outcomes(self) -> OutcomeRepository:
        from axon.store import outcome_store

        return self._part("outcomes", lambda: outcome_store.OutcomeStore(self.dsn))

    @property
    def lessons(self) -> RoutedLessons:
        from axon.store import lessons_route

        return self._part("lessons", lambda: lessons_route.RoutedLessons(self))


def open_store(identity: str, *, migrate: bool = True) -> Store:
    """The store of `identity`, opened by `async with`.

    `migrate=False` is for a read that must not change the database, such as a dry run.
    """
    _require_default(identity)
    return Store(resolve_dsn(identity), migrate=migrate)


class _Process:
    store: Store | None = None
    loop: asyncio.AbstractEventLoop | None = None
    open_error: StoreSchemaTooNew | None = None


def _running_loop() -> asyncio.AbstractEventLoop | None:
    try:
        return asyncio.get_running_loop()
    except RuntimeError:
        return None


def process_store() -> Store:
    """The store of this process: one per DSN and event loop, opened on first use. One
    that `open_process_store` opened is kept on its loop, and no config is read."""
    import axon.store

    loop = _running_loop()
    if _Process.store is not None and _Process.store.held and loop is _Process.loop:
        return _Process.store
    dsn = resolve_dsn("default")
    other_loop = loop is not None and _Process.loop is not None and loop is not _Process.loop
    if _Process.store is None or _Process.store.dsn != dsn or other_loop:
        _Process.store = axon.store.open_store("default")
        _Process.loop = loop
    elif _Process.loop is None:
        _Process.loop = loop
    return _Process.store


async def open_process_store() -> Store:
    """Open this process's store at startup. A database that is down does not stop a
    server: the first call that needs it reports it."""
    store = process_store()
    store.held = True
    try:
        await asyncio.wait_for(store.ready(), _STARTUP_TIMEOUT_S)
    except Exception as exc:  # noqa: BLE001 - see the docstring
        _Process.open_error = schema_too_new(exc)
        if _Process.open_error is not None:
            store.held = False
            raise
        logger.warning("the store could not be opened at startup: %s", exc)
    return store


def process_open_error() -> StoreSchemaTooNew | None:
    return _Process.open_error


async def close_process_store() -> None:
    store, _Process.store, _Process.loop = _Process.store, None, None
    if store is not None:
        await store.close()
