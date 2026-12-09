"""Legacy items stay read-only, are marked, and a person adopts them by project
(Fase 3, S4 crit 26-31). Postgres only; runs in CI.

The store and the legacy lessons database are two fresh databases. Items of a work
project (`work-sintetico`) and of a personal one (`pessoal`) are written through the
product, then made legacy by SQL with the guard off for that statement alone: the five
columns set to NULL, as a row written before 0013 has them. Two more personal items keep
their origin, so the marks can be checked on both kinds.
"""

from __future__ import annotations

import asyncio
import hashlib
import re

import pytest

pytestmark = pytest.mark.pg

pytest.importorskip("testcontainers.postgres")
import asyncpg  # noqa: E402

from axon import provenance  # noqa: E402
from axon.provenance import ORIGIN_UNKNOWN  # noqa: E402
from tests._store_helpers import fresh_database  # noqa: E402
from tests.partition import _rows as R  # noqa: E402
from tests.partition import test_leak as L  # noqa: E402

WORK, PESSOAL = "work-sintetico", "pessoal"
#: group -> (partition written in, project, rows, first decision number)
SEED = {"work": ("employer", WORK, 3, 600), "pess": ("personal", PESSOAL, 4, 700)}
OWN = ("own", "personal", PESSOAL, 2, 800)  # stays with its origin
_TAG = re.compile(r"mk(work|pess|own)\d\d")
COUNTERS = ("retrieved_count", "last_retrieved_at")


@pytest.fixture
def dbs(monkeypatch):
    with fresh_database() as store, fresh_database() as lessons:
        monkeypatch.setenv("AXON_PG_URL", store)
        monkeypatch.setenv("AXON_LESSONS_PG_URL", lessons)
        monkeypatch.setenv("AXON_WORK_PROJECTS", WORK)
        monkeypatch.delenv("AXON_SESSION_ID", raising=False)
        yield store, lessons


def _as(monkeypatch, partition: str) -> None:
    monkeypatch.setenv("AXON_PARTITION", partition)
    provenance.reset_for_tests()


async def _legacy(dsn: str, sessions: list[str], tables) -> None:
    con = await asyncpg.connect(dsn)
    try:
        for table in tables:
            await con.execute(f"ALTER TABLE public.{table} DISABLE TRIGGER provenance_guard")
            try:
                await con.execute(
                    f"UPDATE public.{table} SET identity_partition = NULL,"  # noqa: S608
                    " origin_agent = NULL, origin_session = NULL, origin_commit = NULL,"
                    " source_session = NULL WHERE origin_session = ANY($1::text[])", sessions)
            finally:
                await con.execute(
                    f"ALTER TABLE public.{table} ENABLE ALWAYS TRIGGER provenance_guard")
    finally:
        await con.close()


def _seed(dbs, monkeypatch) -> None:
    store, lessons = dbs
    sessions = []
    for group, (partition, project, count, base) in SEED.items():
        _as(monkeypatch, partition)
        asyncio.run(L._write_group(group, project=project, count=count, dec_base=base))
        sessions.append(provenance.require_scope().session)
    asyncio.run(_legacy(store, sessions, R.ITEM_TABLES))
    asyncio.run(_legacy(lessons, sessions, ("lessons",)))
    group, partition, project, count, base = OWN
    _as(monkeypatch, partition)
    asyncio.run(L._write_group(group, project=project, count=count, dec_base=base))


async def _fetch(dsn: str, sql: str, *args) -> list[dict]:
    con = await asyncpg.connect(dsn)
    try:
        return [dict(r) for r in await con.fetch(sql, *args)]
    finally:
        await con.close()


async def _legacy_dump(dsn: str, tables) -> dict[str, tuple[int, str]]:
    """Per table: the legacy rows (no origin) and the sha256 of their columns from before
    0013, delivery counters left out."""
    con = await asyncpg.connect(dsn)
    try:
        out = {}
        for table in tables:
            columns = [
                r["column_name"] for r in await con.fetch(
                    "SELECT column_name FROM information_schema.columns"
                    " WHERE table_schema = 'public' AND table_name = $1"
                    " ORDER BY ordinal_position", table)
                if r["column_name"] not in (*R.STAMP_COLUMNS, *COUNTERS)
            ]
            order = ", ".join(await R.primary_key(con, table))
            rows = await con.fetch(
                f"SELECT {', '.join(columns)} FROM public.{table}"  # noqa: S608
                f" WHERE origin_agent IS NULL ORDER BY {order}")
            out[table] = (len(rows), hashlib.sha256(
                repr([tuple(r) for r in rows]).encode()).hexdigest())
        return out
    finally:
        await con.close()


async def _partitions(dsn: str, table: str) -> dict:
    """(partition, has origin) -> rows."""
    rows = await _fetch(
        dsn, f"SELECT identity_partition AS p, origin_agent IS NOT NULL AS o, count(*) AS n"  # noqa: S608
        f" FROM public.{table} GROUP BY 1, 2")
    return {(r["p"], r["o"]): r["n"] for r in rows}


def _adopt(monkeypatch, *args: str, typed: str | None = None, terminal: bool = True):
    from typer.testing import CliRunner

    from axon.__main__ import app
    from axon.store import adoption

    monkeypatch.setattr(adoption, "is_terminal", lambda: terminal)
    return CliRunner().invoke(
        app, ["partition", "adopt-legacy", *args],
        input=None if typed is None else f"{typed}\n")


def _store_tables_with_project() -> list[str]:
    from axon.store.adoption import PROJECT_OF

    return [t for t, expr in PROJECT_OF.items() if expr is not None]


# -- crit 26, 27, 28, 31 -------------------------------------------------------------


def test_adoption_by_project_then_unscoped_with_an_interruption(dbs, monkeypatch):
    store, lessons = dbs
    _seed(dbs, monkeypatch)
    _as(monkeypatch, "personal")
    before = asyncio.run(_legacy_dump(store, R.ITEM_TABLES))
    before_lessons = asyncio.run(_legacy_dump(lessons, ("lessons",)))
    assert before["decisions"][0] == sum(count for _, _, count, _ in SEED.values())
    unchanged = asyncio.run(_fetch(store, "SELECT count(*) AS n FROM provenance.adoption"))

    # crit 27: refusals change nothing
    plain = _adopt(monkeypatch, "--partition", "personal", "--project", PESSOAL, terminal=False)
    assert plain.exit_code == 2 and "not_interactive" in plain.output, plain.output
    wrong = _adopt(monkeypatch, "--partition", "personal", "--project", PESSOAL, typed="employer")
    assert wrong.exit_code == 2 and "not_confirmed" in wrong.output, wrong.output
    work = _adopt(monkeypatch, "--partition", "personal", "--project", WORK, typed="personal")
    assert work.exit_code == 2 and "work_project" in work.output, work.output
    both = _adopt(monkeypatch, "--partition", "personal", "--project", PESSOAL, "--unscoped",
                  typed="personal")
    assert both.exit_code == 2, both.output
    assert asyncio.run(_legacy_dump(store, R.ITEM_TABLES)) == before
    assert asyncio.run(_fetch(store, "SELECT count(*) AS n FROM provenance.adoption")) == unchanged

    # crit 26: each project only into its own partition; the counts come first
    done = _adopt(monkeypatch, "--partition", "employer", "--project", WORK, typed="employer")
    assert done.exit_code == 0, done.output
    assert done.output.index("legacy row(s)") < done.output.index("Type the partition")
    done = _adopt(monkeypatch, "--partition", "personal", "--project", PESSOAL, typed="personal")
    assert done.exit_code == 0, done.output
    from axon.store.adoption import PROJECT_OF

    for table in _store_tables_with_project():
        rows = asyncio.run(_fetch(
            store, f"SELECT identity_partition AS p, {PROJECT_OF[table]} AS project"  # noqa: S608
            f" FROM public.{table} WHERE origin_agent IS NULL"))
        for row in rows:
            expected = {WORK: "employer", PESSOAL: "personal"}.get(row["project"])
            assert row["p"] == expected, (table, row)
    adoptions = asyncio.run(_fetch(
        store, "SELECT adoption_id, identity_partition, scope, counts, os_user, terminal"
        " FROM provenance.adoption ORDER BY id"))
    assert [(a["identity_partition"], a["scope"]) for a in adoptions] == [
        ("employer", f"project:{WORK}"), ("personal", f"project:{PESSOAL}")]
    assert all(a["os_user"] and a["terminal"] for a in adoptions)

    # crit 28: stopped after the store's commit, the legacy lessons stay unread
    from axon.store import adoption

    def stop() -> None:
        raise RuntimeError("stopped between the two commits")

    monkeypatch.setattr(adoption, "after_store_commit", stop)
    stopped = _adopt(monkeypatch, "--partition", "personal", "--unscoped", typed="personal")
    assert stopped.exit_code != 0
    assert asyncio.run(_partitions(store, "code_change"))[("personal", False)] == sum(
        count for _, _, count, _ in SEED.values())
    assert asyncio.run(_partitions(lessons, "lessons")).get((None, False))
    found = _tags(asyncio.run(_lesson_search()))
    assert found and all(t.startswith("own") for t in found), found
    monkeypatch.setattr(adoption, "after_store_commit", lambda: None)
    again = _adopt(monkeypatch, "--partition", "personal", "--unscoped", typed="personal")
    assert again.exit_code == 0, again.output
    assert (None, False) not in asyncio.run(_partitions(lessons, "lessons"))
    store_rows = asyncio.run(_fetch(store, "SELECT adoption_id, scope, counts"
                                           " FROM provenance.adoption ORDER BY id"))
    lesson_rows = asyncio.run(_fetch(lessons, "SELECT adoption_id, scope, counts"
                                              " FROM provenance.adoption ORDER BY id"))
    assert [r["scope"] for r in store_rows] == [
        f"project:{WORK}", f"project:{PESSOAL}", "unscoped"]
    assert [r["scope"] for r in lesson_rows] == ["unscoped"]
    # two runs, two ids, and the counts add up to the legacy rows
    assert lesson_rows[0]["adoption_id"] != store_rows[-1]["adoption_id"]
    import json

    assert json.loads(lesson_rows[0]["counts"])["lessons"] == before_lessons["lessons"][0]

    # Q2: a run with nothing left changes 0 rows and records nothing
    empty = _adopt(monkeypatch, "--partition", "personal", "--unscoped", typed="personal")
    assert empty.exit_code == 0 and "0 rows changed" in empty.output, empty.output
    assert len(asyncio.run(_fetch(store, "SELECT 1 FROM provenance.adoption"))) == 3

    # crit 31: no column from before 0013 changed, and no origin was invented
    assert asyncio.run(_legacy_dump(store, R.ITEM_TABLES)) == before
    assert asyncio.run(_legacy_dump(lessons, ("lessons",))) == before_lessons


async def _lesson_search() -> list:
    from axon.store.opening import open_store

    async with open_store("default") as store:
        return await store.lessons.search("leak", limit=100)


def _tags(value) -> set[str]:
    return {m.group(0)[2:] for m in _TAG.finditer(str(value))}


# -- crit 29, 30 -----------------------------------------------------------------------


async def _reads() -> dict[str, list]:
    """Read methods that return items, from `personal`, after adoption."""
    from axon.activity.models import ActivityFilters
    from axon.store.opening import open_store

    async with open_store("default") as store:
        s, d, a = store.session_rows, store.decisions, store.activity
        f, o, les = store.failures, store.outcomes, store.lessons
        return {
            "session.get_session_memories": await s.get_session_memories(PESSOAL, 100),
            "session.get_notes": await s.get_notes(PESSOAL, 100),
            "session.get_recent_changes": await s.get_recent_changes("leak.py", 100),
            "session.all_sessions": await s.all_sessions(),
            "decision.find_decisions_by_repo": await d.find_decisions_by_repo(PESSOAL, 100),
            "decision.get_adrs": await d.get_adrs(PESSOAL, 100),
            "activity.list_sessions": (await a.list_sessions(project=PESSOAL, limit=100))[0],
            "activity.search_messages": await a.search_messages("leak", limit=100),
            "activity.search_events": await a.search_events(
                "leak", filters=ActivityFilters(), limit=100, offset=0),
            "activity.recent_sessions": await a.recent_sessions(PESSOAL, limit=100),
            "failure.get_recent_failures": await f.get_recent_failures(PESSOAL, 100),
            "outcome.find_outcomes_by_tag": await o.find_outcomes_by_tag("leak", limit=100),
            "lessons.search": await les.search("leak", limit=100),
            "lessons.catalog": await les.catalog(),
        }


def test_an_adopted_item_is_marked_and_read_only(dbs, monkeypatch, tmp_path):
    from axon.core.decision import Decision
    from axon.models.lesson import LessonRecord
    from axon.store.opening import open_store
    from axon.store.session_store import SessionMemory

    store, lessons = dbs
    _seed(dbs, monkeypatch)
    for args in (("--project", PESSOAL), ("--unscoped",)):
        assert _adopt(monkeypatch, "--partition", "personal", *args,
                      typed="personal").exit_code == 0
    _as(monkeypatch, "personal")

    # crit 29: per surface, the marked items are exactly the legacy ones returned
    for name, items in asyncio.run(_reads()).items():
        assert items, name
        legacy = [i for i in items if _tags(i) and all(t.startswith("pess") for t in _tags(i))]
        own = [i for i in items if any(t.startswith("own") for t in _tags(i))]
        assert legacy and own, name
        assert all(str(i).count(ORIGIN_UNKNOWN) == 1 for i in legacy), (name, legacy[:2])
        assert all(ORIGIN_UNKNOWN not in str(i) for i in own), (name, own[:2])
    # and on the text surfaces
    from axon.hooks.file_bridge import update_context_file

    repo = L._git_repo(tmp_path).rename(tmp_path / PESSOAL)

    async def text_surfaces() -> dict[str, str]:
        from axon.mcp import server
        from axon.store.opening import close_process_store, open_process_store

        await open_process_store()
        try:
            out = {
                "mcp.get_session_memory": await server.get_session_memory(PESSOAL),
                "mcp.axon_search": await server.axon_search("leak", PESSOAL),
                "mcp.axon_get_context": await server.axon_get_context(PESSOAL, 20000),
            }
        finally:
            await close_process_store()
        async with open_store("default") as opened:
            path = await update_context_file(repo, store=opened.sessions)
        out["context.md"] = path.read_text(encoding="utf-8")
        return out

    for name, text in asyncio.run(text_surfaces()).items():
        legacy = {t for t in _tags(text) if t.startswith("pess")}
        assert legacy, name
        assert text.count(ORIGIN_UNKNOWN) >= len(legacy), (name, text)
        for line in text.splitlines():
            if "mkown" in line:
                assert ORIGIN_UNKNOWN not in line, (name, line)
            elif "mkpess" in line and "leak mkpess" in line:
                assert ORIGIN_UNKNOWN in line, (name, line)

    # crit 30: every write path on a legacy item refuses, and the row stays equal
    before = asyncio.run(_legacy_dump(store, R.ITEM_TABLES))
    before_lessons = asyncio.run(_legacy_dump(lessons, ("lessons",)))
    legacy_tag = "mkpess00"
    lesson_id = asyncio.run(_fetch(lessons, "SELECT id FROM lessons WHERE source = $1",
                                   f"src-{legacy_tag}"))[0]["id"]
    retrieved = asyncio.run(_fetch(lessons, "SELECT retrieved_count FROM lessons WHERE id = $1",
                                   lesson_id))[0]["retrieved_count"]

    async def writes() -> dict[str, str]:
        codes = {}
        async with open_store("default") as opened:
            calls = {
                "decision upsert": lambda: opened.sessions.save_decision(Decision(
                    id="dec-700", timestamp=L._T0, agent="manual", repo=PESSOAL,
                    summary="rewritten")),
                "lesson update": lambda: opened.lessons.update(LessonRecord(
                    id=lesson_id, kind="agent-error", triggers=["x"], mistake="rewritten",
                    tell="t", fix="f", source="s")),
                "memory upsert": lambda: opened.sessions.save_session_memory(SessionMemory(
                    project=PESSOAL, summary="rewritten", raw_turns=9,
                    session_id=f"h-{legacy_tag}")),
                "end session": lambda: opened.session_rows.end_session(legacy_tag),
            }
            for name, call in calls.items():
                try:
                    await call()
                except provenance.ScopeRefused as refused:
                    codes[name] = refused.code
                else:
                    codes[name] = "stored"
        return codes

    assert asyncio.run(writes()) == dict.fromkeys(
        ("decision upsert", "lesson update", "memory upsert", "end session"), "legacy_read_only")
    assert asyncio.run(_legacy_dump(store, R.ITEM_TABLES)) == before
    assert asyncio.run(_legacy_dump(lessons, ("lessons",))) == before_lessons
    # a delivery still counts
    asyncio.run(_lesson_search())
    assert asyncio.run(_fetch(lessons, "SELECT retrieved_count FROM lessons WHERE id = $1",
                              lesson_id))[0]["retrieved_count"] == retrieved + 1


def test_the_unadopted_legacy_rows_are_not_read_in_any_partition(dbs, monkeypatch):
    _seed(dbs, monkeypatch)
    for partition in ("client", "employer", "personal"):
        _as(monkeypatch, partition)
        for name, items in asyncio.run(_reads_any()).items():
            assert not {t for t in _tags(items) if not t.startswith("own")}, (partition, name)


async def _reads_any() -> dict[str, list]:
    from axon.store.opening import open_store

    async with open_store("default") as store:
        return {
            "decisions": await store.decisions.all_decisions(),
            "memories": await store.session_rows.all_memories(),
            "lessons": await store.lessons.catalog(),
            "events": [await store.activity.list_session_events(f"mkpess{i:02d}")
                       for i in range(4)],
        }
