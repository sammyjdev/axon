"""I-04 S4 (criteria 28, 30, 31): axon_search_lessons behind [recall] abstention."""

from __future__ import annotations

import os
from pathlib import Path
from uuid import UUID

import pytest

pytestmark = pytest.mark.pg

pytest.importorskip("testcontainers.postgres")
import asyncpg  # noqa: E402

from axon.mcp import server  # noqa: E402
from axon.models.lesson import LessonRecord  # noqa: E402
from axon.store.lessons import LessonStore  # noqa: E402
from tests._store_helpers import fresh_database  # noqa: E402

LESSONS = [
    LessonRecord(kind="agent-error", triggers=["shell-script"],
                 mistake="heredoc attached to the last command in a && chain",
                 tell="the command hangs on stdin with no error",
                 fix="give the heredoc its own command", source="forge/a"),
    LessonRecord(kind="craft-lesson", triggers=["git"],
                 mistake="rebased a shared branch", tell="the push was rejected",
                 fix="merge instead of rebase on shared branches", source="forge/b"),
]
QUERIES = ["heredoc hangs", "heredoc kubernetes rollback strategy", "rebase shared branch",
           "nothing matches zzzz"]


def _b0e712a_output(query: str, results: list[LessonRecord]) -> str:
    """axon_search_lessons as written on b0e712a."""
    if not results:
        return f"no lessons matching {query!r}."
    return "\n".join(
        f"- {r.id} ({r.kind}, triggers={r.triggers}): {r.mistake} | tell: {r.tell} | fix: {r.fix}"
        for r in results
    )


@pytest.fixture
def dsn():
    with fresh_database() as url:
        yield url


@pytest.fixture
async def lessons(dsn, monkeypatch):
    store = LessonStore(dsn=dsn)
    await store.init()
    ids = [await store.insert(lesson) for lesson in LESSONS]
    monkeypatch.setattr(server, "_get_lesson_store", lambda: store)
    return store, ids


def _flag(on: bool) -> None:
    cfg = Path(os.environ["AXON_CONFIG"])
    cfg.write_text(f"[recall]\nabstention = {'true' if on else 'false'}\n", encoding="utf-8")


async def _counts(dsn: str) -> dict:
    con = await asyncpg.connect(dsn)
    try:
        return {str(r["id"]): r["retrieved_count"]
                for r in await con.fetch("SELECT id, retrieved_count FROM lessons")}
    finally:
        await con.close()


async def test_t28_ac28_flag_off_is_byte_identical_and_credits_as_before(dsn, lessons) -> None:
    """T-28 AC28: WHILE the flag is off THEN axon_search_lessons is byte-identical to b0e712a and retrieved_count changes exactly as there."""
    store, _ = lessons
    for flag in ("off", "missing file"):
        if flag == "off":
            _flag(False)
        else:
            Path(os.environ["AXON_CONFIG"]).unlink(missing_ok=True)
        for query in QUERIES:
            before = await _counts(dsn)
            out = await server.axon_search_lessons(query=query)
            after = await _counts(dsn)
            delivered = [line.split(" ", 2)[1] for line in out.splitlines()
                         if line.startswith("- ")]
            # b0e712a credits exactly the lessons it returns, once
            assert {k: after[k] - before[k] for k in after} == {
                k: int(k in delivered) for k in after}
            records = [await store.get(UUID(i)) for i in delivered]
            assert out == _b0e712a_output(query, records)
    assert (await server.axon_search_lessons(query="nothing matches zzzz")) == (
        "no lessons matching 'nothing matches zzzz'.")
    assert (await server.axon_search_lessons(query="heredoc kubernetes rollback strategy")
            ).startswith("- ")  # what abstention would hide is delivered while off


async def test_t30_ac30_flag_on_and_abstain_says_so_and_credits_nothing(dsn, lessons) -> None:
    """T-30 AC30: WHEN the flag is on and the rule abstains THEN `no lessons matching '<q>' (abstained: <reason>).` and no retrieved_count changes."""
    _flag(True)
    before = await _counts(dsn)
    query = "heredoc kubernetes rollback strategy"
    out = await server.axon_search_lessons(query=query)
    assert out == "no lessons matching 'heredoc kubernetes rollback strategy' (abstained: low_coverage)."
    assert await _counts(dsn) == before


async def test_t31_ac31_flag_on_and_keep_is_the_same_text(dsn, lessons) -> None:
    """T-31 AC31: WHEN the flag is on and the rule keeps THEN the same text as with the flag off."""
    for query in ("heredoc hangs", "rebase shared branch"):
        _flag(False)
        off = await server.axon_search_lessons(query=query)
        _flag(True)
        on = await server.axon_search_lessons(query=query)
        assert on == off and on.startswith("- ")
