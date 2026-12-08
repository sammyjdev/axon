"""Which database holds a store's lessons (F1.1a door 16).

The `store_meta` row `lessons_location` says it. `identity`: the store's own database,
and AXON_LESSONS_PG_URL is never read. No row, `legacy`: the database that variable
names, with no fallback, as before. The route is read when the store opens; the variable
only inside a lesson operation, so every other command works without it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from axon.identity import require_identity
from axon.models.lesson import LessonRecord
from axon.provenance import require_scope
from axon.store.lessons import LessonHandle, LessonStore, resolve_lessons_dsn

if TYPE_CHECKING:
    from axon.store.opening import Store


class RoutedLessons:
    """The lessons of one store, wherever its route keeps them."""

    def __init__(self, store: Store) -> None:
        self._store = store
        self._legacy_ready = False

    async def _target(self) -> LessonStore:
        # The route comes first: guessing it would write a lesson where the other
        # processes of this store do not read.
        await self._store.ready()
        if self._store.lessons_location == "identity":
            return LessonStore(dsn=self._store.dsn)
        target = LessonStore(dsn=resolve_lessons_dsn())
        if not self._legacy_ready:
            # the legacy database has no runner: its part of 0013 comes from init
            await target.init()
            self._legacy_ready = True
        return target

    async def init(self) -> None:
        await self._target()

    async def insert(self, lesson: LessonRecord) -> UUID:
        require_scope()
        require_identity(record=False)
        return await (await self._target()).insert(lesson)

    async def get(self, lesson_id: UUID) -> LessonRecord | None:
        return await (await self._target()).get(lesson_id)

    async def get_by_source(self, source: str) -> LessonRecord | None:
        return await (await self._target()).get_by_source(source)

    async def update(self, lesson: LessonRecord) -> None:
        require_scope()
        require_identity(record=False)
        await (await self._target()).update(lesson)

    async def search(
        self,
        query: str,
        *,
        kind: str | None = None,
        triggers: list[str] | None = None,
        limit: int = 5,
        abstention: bool = False,
    ) -> list[LessonRecord]:
        target = await self._target()
        return await target.search(
            query, kind=kind, triggers=triggers, limit=limit, abstention=abstention
        )

    async def catalog(self) -> list[LessonHandle]:
        return await (await self._target()).catalog()

    async def close(self) -> None:
        """No-op: a lesson store opens a connection per call."""
