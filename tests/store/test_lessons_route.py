"""Where a store keeps its lessons (F1.1a door 16, [new A3])."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest

pytestmark = pytest.mark.pg

pytest.importorskip("testcontainers.postgres")
from typer.testing import CliRunner  # noqa: E402

from axon.__main__ import app  # noqa: E402
from axon.mcp import server  # noqa: E402
from axon.models.lesson import LessonRecord  # noqa: E402
from axon.store.lessons import LessonStore  # noqa: E402
from tests._store_helpers import default_store, execute, fetch, fresh_database, value  # noqa: E402

_LESSON = {
    "kind": "agent-error", "triggers": ["t"], "mistake": "a made-up mistake", "tell": "t",
    "fix": "f", "source": "s",
}


@pytest.fixture
def databases(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[str, str]]:
    """(identity database, lessons database), both empty; the variables name them."""
    with fresh_database() as identity, fresh_database() as lessons:
        monkeypatch.setenv("AXON_PG_URL", identity)
        monkeypatch.setenv("AXON_LESSONS_PG_URL", lessons)
        # where the base kept a store of an earlier test's database
        monkeypatch.setattr(server, "_lesson_store", None, raising=False)
        yield identity, lessons


async def _open() -> None:
    async with default_store():
        pass


async def _record() -> None:
    await server._record_lesson_impl(**_LESSON)


async def _lessons(dsn: str) -> int:
    if await value(dsn, "SELECT to_regclass('lessons')") is None:
        return 0
    return await value(dsn, "SELECT count(*) FROM lessons")


def test_legacy_route_uses_the_lessons_database(databases):
    identity, lessons = databases

    asyncio.run(_record())

    assert asyncio.run(_lessons(lessons)) == 1
    # the table is there, and stays empty
    assert asyncio.run(value(identity, "SELECT count(*) FROM lessons")) == 0
    assert asyncio.run(fetch(identity, "SELECT * FROM store_meta")) == []


def test_identity_route_uses_the_identity_database(databases, monkeypatch):
    identity, lessons = databases
    asyncio.run(_open())
    asyncio.run(
        execute(identity, "INSERT INTO store_meta VALUES ('lessons_location', 'identity')")
    )
    # never read on this route: a value that could not work changes nothing
    monkeypatch.setenv("AXON_LESSONS_PG_URL", "postgresql://made-up@127.0.0.1:1/x")

    asyncio.run(_record())
    found = asyncio.run(server.axon_search_lessons("mistake"))

    assert asyncio.run(_lessons(identity)) == 1
    assert asyncio.run(_lessons(lessons)) == 0
    assert "a made-up mistake" in found

    monkeypatch.delenv("AXON_LESSONS_PG_URL")
    assert "a made-up mistake" in asyncio.run(server.axon_search_lessons("mistake"))


def test_legacy_route_in_the_identity_database(databases, monkeypatch):
    """A setup whose AXON_LESSONS_PG_URL names the identity database keeps its table."""
    identity, _ = databases
    monkeypatch.setenv("AXON_LESSONS_PG_URL", identity)

    async def earlier() -> None:
        store = LessonStore(dsn=identity)
        await store.init()
        await store.insert(LessonRecord(**{**_LESSON, "mistake": "an earlier mistake"}))

    asyncio.run(earlier())
    asyncio.run(_open())
    asyncio.run(_record())

    assert asyncio.run(_lessons(identity)) == 2
    assert asyncio.run(value(identity, "SELECT to_regclass('store_meta')")) is not None
    assert "an earlier mistake" in asyncio.run(server.axon_search_lessons("earlier"))


def test_open_does_not_resolve_lessons_dsn(databases, monkeypatch, tmp_path: Path):
    identity, _ = databases
    monkeypatch.delenv("AXON_LESSONS_PG_URL")
    monkeypatch.chdir(tmp_path)

    asyncio.run(_open())
    result = CliRunner().invoke(app, ["note", "made up"])
    assert result.exit_code == 0, result.output
    assert asyncio.run(value(identity, "SELECT count(*) FROM session_note")) == 1

    with pytest.raises(RuntimeError, match="^AXON_LESSONS_PG_URL is not set"):
        asyncio.run(server.axon_search_lessons("mistake"))


def test_the_identity_table_is_the_one_lesson_store_creates(databases):
    identity, lessons = databases
    columns = (
        "SELECT column_name, data_type, is_nullable, column_default"
        " FROM information_schema.columns WHERE table_name = 'lessons' ORDER BY ordinal_position"
    )

    asyncio.run(_open())
    asyncio.run(LessonStore(dsn=lessons).init())

    assert asyncio.run(fetch(identity, columns)) == asyncio.run(fetch(lessons, columns))


async def test_a_lesson_write_still_needs_an_identity(no_identity):
    from axon.identity import IdentityMissingError

    with pytest.raises(IdentityMissingError):
        await server._get_lesson_store().insert(LessonRecord(**_LESSON))
