"""The same lessons, loaded twice, come back in the same order.

A lesson's id is a uuid4 minted at write time, and `search` ordered only by rank and
`created_at`. Lessons that tie on both had no defined order, so two loads of the same
lessons could return a different top 5. A comparison between two runs then cannot tell
a real change from the draw of the ids (seen in a local proof of concept on invented
data: 8 of 95 top-5 lists moved between two loads of the same base).

Ties are broken by a key derived from the lesson's content, compared as bytes, and only
then by id. Each load here goes into its own fresh database, in opposite insertion
order, with new uuid4 and the same `created_at`.
"""
from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import asyncpg
import pytest
from testcontainers.postgres import PostgresContainer

from axon.models.lesson import LessonRecord
from axon.store.lessons import LessonStore

pytestmark = pytest.mark.pg

_SAME_TIME = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)

# Six lessons with one document: same kind, triggers, mistake, tell and fix, so they tie
# on rank; only `source` tells them apart, and it is part of the content key.
_SOURCES = [f"notes/lesson-{c}" for c in "qmazkf"]

_QUERIES = [
    ("reading command output into a bash array", {}),
    ("mapfile not found", {"kind": "agent-error"}),
    ("bash array", {"triggers": ["bash"]}),
]


def _lessons() -> list[LessonRecord]:
    return [
        LessonRecord(
            kind="agent-error",
            triggers=["shell-script", "bash"],
            mistake="used mapfile, which bash 3.2 does not have",
            tell="line 3: mapfile: command not found",
            fix="read -r -d '' into an array",
            source=source,
            created_at=_SAME_TIME,
        )
        for source in _SOURCES
    ]


@pytest.fixture(scope="module")
def pg_admin_dsn():
    with PostgresContainer(
        "pgvector/pgvector:pg16", username="axon", password="axon", dbname="axon"
    ) as pg:
        yield pg.get_connection_url().replace("postgresql+psycopg2://", "postgresql://")


async def _fresh_store(admin_dsn: str, name: str) -> LessonStore:
    con = await asyncpg.connect(admin_dsn)
    try:
        await con.execute(f'DROP DATABASE IF EXISTS "{name}"')
        await con.execute(f'CREATE DATABASE "{name}"')
    finally:
        await con.close()
    store = LessonStore(dsn=admin_dsn.rsplit("/", 1)[0] + f"/{name}")
    await store.init()
    return store


async def _load_and_search(admin_dsn: str, name: str, lessons: list[LessonRecord]):
    store = await _fresh_store(admin_dsn, name)
    for lesson in lessons:
        await store.insert(lesson)
    results = []
    for query, filters in _QUERIES:
        found = await store.search(query, limit=5, **filters)
        results.append([lesson.source for lesson in found])
    return results


async def test_c6_c7_two_loads_in_opposite_order_return_the_same_top5(pg_admin_dsn):
    first = _lessons()
    # New uuid4 for the second load, same content and created_at, reverse insertion.
    second = [lesson.model_copy(update={"id": uuid4()}) for lesson in first]
    second.reverse()
    assert {lesson.id for lesson in first}.isdisjoint({lesson.id for lesson in second})

    load_a = await _load_and_search(pg_admin_dsn, "tie_break_load_a", first)
    load_b = await _load_and_search(pg_admin_dsn, "tie_break_load_b", second)

    for (query, _), a, b in zip(_QUERIES, load_a, load_b, strict=True):
        assert len(a) == 5, query
        assert a == b, f"top-5 differs between loads for {query!r}: {a} vs {b}"

