"""axon-gravacao-lenta, S1 on Postgres (crit 7-12, 14, 15): `axon_remember` looks up only
the rows with the same `fold_digest` (or none yet), answers as before, and the 0015 goes
and comes back. Each test on a database of its own with the three roles. Runs in CI."""

from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime

import pytest

pytestmark = pytest.mark.pg

from axon import provenance  # noqa: E402
from axon.core.decision import Decision  # noqa: E402
from axon.store import memory as M  # noqa: E402
from axon.store.memory import MemoryError, fold_digest, project_of  # noqa: E402
from benchmarks.remember import worker  # noqa: E402
from tests._store_helpers import execute, fetch, value  # noqa: E402
from tests.fase4._roles import invoke, roles_database  # noqa: E402

PROJECT = project_of("test-agent")
PG_DIR = M.__file__.rsplit("/", 1)[0] + "/migrations/pg"


@pytest.fixture
def db(monkeypatch):
    with roles_database() as made:
        assert invoke(["db", "migrate"], made.env()).exit_code == 0
        monkeypatch.setenv("AXON_PG_URL", made.app)
        monkeypatch.setenv("AXON_MIGRATE_ON_OPEN", "0")
        yield made


def _as(monkeypatch, *, partition: str = "personal", agent: str = "test-agent") -> None:
    monkeypatch.setenv("AXON_PARTITION", partition)
    monkeypatch.setenv("AXON_AGENT", agent)
    provenance.reset_for_tests()


async def _on(call):
    from axon.store import open_store

    async with open_store("default") as store:
        return await call(store)


def remember(text: str, project: str = PROJECT) -> tuple[bool, str]:
    return asyncio.run(_on(lambda s: s.memory.remember(project, text)))


def _rows(dsn: str, project: str = PROJECT) -> list[dict]:
    return asyncio.run(fetch(
        dsn, "SELECT id, body, fold_digest, origin_agent FROM decisions"
        " WHERE frontmatter->>'repo' = $1 ORDER BY id", project))


def _load(dsn: str, n: int, *, digest: bool, seed: str = "s1") -> None:
    assert asyncio.run(worker.load(dsn, n, seed, digest=digest))["rows"] >= n


async def _legacy(admin: str, id_: str, body: str | None, project: str = PROJECT) -> None:
    """An adopted legacy row: a partition, no origin; the guard is off for it alone."""
    import asyncpg

    con = await asyncpg.connect(admin)
    try:
        await con.execute("ALTER TABLE public.decisions DISABLE TRIGGER provenance_guard")
        fm = Decision(id=id_, timestamp=datetime(2025, 1, 1, tzinfo=UTC), agent="manual",
                      repo=project, summary=body or "legado", status="active")
        await con.execute(
            "INSERT INTO decisions (id, frontmatter, body, created_at, identity_partition)"
            " VALUES ($1, $2::jsonb, $3, now(), 'personal')",
            id_, json.dumps(fm.model_dump(mode="json")), body)
    finally:
        await con.execute(
            "ALTER TABLE public.decisions ENABLE ALWAYS TRIGGER provenance_guard")
        await con.close()


# --- crit 7: 0015 on 10,000 rows -----------------------------------------------------------

def test_0015_on_10000_rows_adds_column_and_index_and_changes_no_row(db):
    async def back_to_0014() -> None:
        """The database as 0014 left it: what the way back of 0015 drops, dropped by the
        owner here, so this test does not depend on `axon db way-back`."""
        import asyncpg

        con = await asyncpg.connect(db.migrate)
        try:
            await con.execute(f'SET ROLE "{db.owner_role}"')
            await con.execute(
                "DROP INDEX IF EXISTS public.decisions_fold_digest_idx;"
                " ALTER TABLE public.decisions DROP COLUMN IF EXISTS fold_digest;"
                " DELETE FROM public.schema_version WHERE version = '0015_fold_digest'")
            await con.execute("RESET ROLE")
        finally:
            await con.close()

    asyncio.run(back_to_0014())
    _load(db.app, 10_000, digest=False)
    state = ("SELECT count(*), md5(string_agg(concat_ws('|', id, body, frontmatter::text,"
             " identity_partition, origin_agent, origin_session, origin_commit,"
             " source_session), ',' ORDER BY id)) FROM decisions")
    before = asyncio.run(fetch(db.admin, state))

    t = time.monotonic()
    result = invoke(["db", "migrate"], db.env())
    took = time.monotonic() - t
    assert result.exit_code == 0, result.output
    assert "0015_fold_digest" in result.output
    assert took <= 5.0, took

    assert asyncio.run(fetch(db.admin, state)) == before
    assert asyncio.run(value(
        db.admin, "SELECT count(*) FROM decisions WHERE fold_digest IS NOT NULL")) == 0
    assert asyncio.run(value(
        db.admin, "SELECT to_regclass('public.decisions_fold_digest_idx')")) is not None


# --- crit 8: the lookup uses the index ---------------------------------------------------

def test_with_every_row_digested_the_lookup_reads_only_same_digest_rows_by_the_index(db):
    _load(db.app, 2_000, digest=True)
    asyncio.run(execute(db.admin, "ANALYZE decisions"))
    words = worker.vocabulary("s1")
    known = worker.text("s1", "base:7", words)

    async def lookup(text: str) -> tuple[list, list]:
        import asyncpg

        con = await asyncpg.connect(db.app)
        try:
            args = (PROJECT, "personal", fold_digest(text))
            rows = await con.fetch(M._LOOKUP, *args)
            plan = await con.fetchval("EXPLAIN (ANALYZE, FORMAT JSON) " + M._LOOKUP, *args)
            return [r["id"] for r in rows], json.loads(plan)
        finally:
            await con.close()

    def nodes(node: dict):
        yield node
        for child in node.get("Plans", []):
            yield from nodes(child)

    for text, ids in (("um texto que ninguém gravou", []), (known, ["dec-007"])):
        found, plan = asyncio.run(lookup(text))
        assert found == ids
        every = list(nodes(plan[0]["Plan"]))
        assert any(n.get("Index Name") == "decisions_fold_digest_idx" for n in every), plan
        removed = sum(n.get("Rows Removed by Filter", 0)
                      + n.get("Rows Removed by Index Recheck", 0) for n in every)
        assert removed <= 10, plan


# --- crit 9: the same answers ------------------------------------------------------------

def test_the_same_folded_text_is_already_remembered(db, monkeypatch):
    stored, first = remember("Café às 9")
    assert stored is True
    assert remember("CAFE AS 9") == (False, first)
    long = "x" * 250
    stored, long_one = remember(long + " um")  # whole text (dec-140): no cut at 250
    assert stored is True
    assert remember(long + " outro")[0] is True
    assert remember(long + " UM") == (False, long_one)
    _, accents = remember("\u0301\u0300")
    assert remember("\u0302") == (False, accents)

    assert remember("Café às 9", project_of("other"))[0] is True
    _as(monkeypatch, partition="employer")
    assert remember("Café às 9")[0] is True
    with pytest.raises(MemoryError) as refused:
        remember(" \n ")
    assert refused.value.code == "empty_text"


def test_a_planted_row_with_the_same_digest_and_another_text_does_not_count(db):
    _, planted = remember("outro texto")
    asyncio.run(execute(db.app, "UPDATE decisions SET fold_digest = $1 WHERE id = $2",
                        fold_digest("o texto certo"), planted))
    stored, new = remember("o texto certo")
    assert stored is True and new != planted


def test_the_first_id_in_id_order_is_the_answer_digested_or_not(db):
    _load(db.app, 3, digest=False)
    again = worker.text("s1", "base:2", worker.vocabulary("s1"))
    asyncio.run(execute(db.app, "INSERT INTO decisions (id, frontmatter, body, created_at,"
                        " identity_partition, origin_agent, origin_session, fold_digest)"
                        " SELECT 'dec-009', frontmatter, body, created_at, identity_partition,"
                        " origin_agent, origin_session, $1 FROM decisions WHERE id = 'dec-002'",
                        fold_digest(again)))
    assert remember(again.upper()) == (False, "dec-002")


# --- crit 10: the ids ---------------------------------------------------------------------

def test_the_id_is_the_largest_number_plus_one_and_a_failed_write_spends_none(
        db, monkeypatch):
    _load(db.app, 12, digest=True)
    assert remember("treze") == (True, "dec-013")
    asyncio.run(execute(db.app, "DELETE FROM decisions WHERE id = 'dec-013'"))

    def broken(*a, **k):
        raise RuntimeError("halfway")

    with monkeypatch.context() as patch:
        patch.setattr(M, "stamp", broken)
        with pytest.raises(RuntimeError):
            remember("falha no meio")
    assert remember("treze de novo") == (True, "dec-013")
    assert remember("quatorze") == (True, "dec-014")


# --- crit 11: every writer writes the digest ------------------------------------------------

def test_the_four_writers_write_the_digest_and_save_updates_it(db, monkeypatch):
    remember("pela ferramenta")

    async def writes(store):
        decisions = store.decisions
        now = datetime.now(UTC)
        added = await decisions.add_decision(Decision(
            id="dec-050", timestamp=now, agent="manual", repo=PROJECT,
            summary="Pelo Add Decision", status="active"))
        await decisions.save_decision(Decision(
            id="dec-060", timestamp=now, agent="manual", repo=PROJECT,
            summary="pelo save", status="active"))
        await decisions.save_decision(Decision(
            id="dec-060", timestamp=now, agent="manual", repo=PROJECT,
            summary="pelo save, texto trocado", status="active"))
        return added.id

    asyncio.run(_on(writes))
    _as(monkeypatch, agent=M.IMPORT_ORIGIN)
    long = "importado " + "y" * 400
    stored, imported = asyncio.run(_on(lambda s: s.memory.import_item(
        PROJECT, "m1", long, None)))
    assert stored

    rows = {r["id"]: r for r in _rows(db.admin)}
    assert all(r["fold_digest"] == fold_digest(r["body"]) for r in rows.values()), rows
    assert rows["dec-060"]["fold_digest"] == fold_digest("pelo save, texto trocado")
    assert rows[imported]["fold_digest"] == fold_digest(long) != fold_digest(long[:250])


# --- crit 12: rows written before 0015 ----------------------------------------------------

def test_10000_old_rows_are_digested_by_10_writes_and_a_repeat_is_found_at_once(db):
    _load(db.app, 10_000, digest=False)
    old = worker.text("s1", "base:9999", worker.vocabulary("s1"))
    assert remember(old.upper()) == (False, "dec-9999")
    for i in range(9):
        assert remember(f"texto novo {i}")[0] is True
    rows = _rows(db.admin)
    assert sum(r["fold_digest"] is None for r in rows) == 0
    assert all(r["fold_digest"] == fold_digest(r["body"]) for r in rows)


def test_a_write_digests_at_most_1000_old_rows(db):
    _load(db.app, 1_500, digest=False)
    remember("um texto novo")
    assert asyncio.run(value(
        db.admin, "SELECT count(*) FROM decisions WHERE fold_digest IS NULL")) == 500


async def _undigest_all(admin: str) -> None:
    """Every row back to no digest, as rows written before the 0015; the guard is off."""
    import asyncpg

    con = await asyncpg.connect(admin)
    try:
        await con.execute("ALTER TABLE public.decisions DISABLE TRIGGER provenance_guard")
        await con.execute("UPDATE decisions SET fold_digest = NULL")
    finally:
        await con.execute(
            "ALTER TABLE public.decisions ENABLE ALWAYS TRIGGER provenance_guard")
        await con.close()


def test_a_write_digests_only_old_rows_of_its_own_project_and_partition(db, monkeypatch):
    _as(monkeypatch)
    _, mine = remember("meu texto")
    _, other_project = remember("texto de outro projeto", project_of("other"))
    _as(monkeypatch, partition="employer")
    _, other_partition = remember("texto de outra particao")
    asyncio.run(_undigest_all(db.admin))
    _as(monkeypatch)
    assert remember("um texto novo")[0] is True
    rows = asyncio.run(fetch(db.admin, "SELECT id, fold_digest FROM decisions"))
    digests = {r["id"]: r["fold_digest"] for r in rows}
    assert digests[mine] == fold_digest("meu texto")
    assert digests[other_project] is None
    assert digests[other_partition] is None


def test_a_row_without_origin_stays_undigested_and_is_still_found(db):
    asyncio.run(_legacy(db.admin, "dec-001", "Texto Legado"))
    asyncio.run(_legacy(db.admin, "dec-002", None))
    assert remember("texto legado") == (False, "dec-001")
    assert remember("\u0301") == (False, "dec-002")  # folds to "", as a NULL body does
    assert remember("texto novo") == (True, "dec-003")
    rows = {r["id"]: r for r in _rows(db.admin)}
    assert rows["dec-001"]["fold_digest"] is None and rows["dec-002"]["fold_digest"] is None


def test_a_save_at_the_same_time_keeps_the_digest_of_its_new_text(db):
    _load(db.app, 3, digest=False)

    async def race() -> tuple[bool, str]:
        import asyncpg

        other = await asyncpg.connect(db.app)
        try:
            tx = other.transaction()
            await tx.start()
            await other.execute("UPDATE decisions SET body = $1, fold_digest = $2"
                                " WHERE id = 'dec-001'", "texto novo do save",
                                fold_digest("texto novo do save"))
            write = asyncio.create_task(_on(lambda s: s.memory.remember(PROJECT, "outra")))
            await asyncio.sleep(1.0)
            assert not write.done()  # its UPDATE waits for the row
            await tx.commit()
            return await write
        finally:
            await other.close()

    assert asyncio.run(race())[0] is True
    rows = {r["id"]: r for r in _rows(db.admin)}
    assert rows["dec-001"]["fold_digest"] == fold_digest("texto novo do save")
    assert all(r["fold_digest"] == fold_digest(r["body"]) for r in rows.values())


# --- crit 14: four connections at once ----------------------------------------------------

def test_four_connections_writing_at_once(db):
    async def at_once(texts: list[list[str]]) -> list[list[tuple[bool, str]]]:
        repos = [M.MemoryRepository(db.app) for _ in texts]

        async def one(repo, items):
            return [await repo.remember(PROJECT, t) for t in items]

        try:
            return await asyncio.gather(*(one(r, t) for r, t in zip(repos, texts,
                                                                    strict=True)))
        finally:
            for repo in repos:
                await repo.close()

    answers = asyncio.run(at_once([[f"texto {c}-{i}" for i in range(5)] for c in range(4)]))
    ids = sorted(int(a[1][4:]) for chunk in answers for a in chunk)
    assert all(a[0] for chunk in answers for a in chunk)
    assert ids == list(range(1, 21))

    same = asyncio.run(at_once([["o mesmo texto"]] * 4))
    flat = [chunk[0] for chunk in same]
    assert sorted(stored for stored, _ in flat) == [False, False, False, True]
    assert len({id_ for _, id_ in flat}) == 1


# --- crit 15: the way back of 0015 --------------------------------------------------------

def _way_back(db, *args: str):
    return invoke(["db", "way-back", *args, "--database", db.name], db.env())


_STATE = ("SELECT count(*), md5(string_agg(concat_ws('|', id, body, frontmatter::text,"
          " vault_path, created_at, identity_partition, origin_agent, origin_session,"
          " origin_commit, source_session), ',' ORDER BY id)) FROM decisions")


def test_way_back_0015_drops_index_column_and_row_and_migrate_brings_it_back(db):
    _load(db.app, 20, digest=True)
    before = asyncio.run(fetch(db.admin, _STATE))
    columns = asyncio.run(fetch(db.admin, "SELECT column_name, data_type FROM"
                                " information_schema.columns WHERE table_name = 'decisions'"
                                " AND column_name <> 'fold_digest' ORDER BY 1"))

    result = _way_back(db, "0015")
    assert result.exit_code == 0, result.output
    assert asyncio.run(fetch(db.admin, _STATE)) == before
    assert asyncio.run(fetch(db.admin, "SELECT column_name, data_type FROM"
                             " information_schema.columns WHERE table_name = 'decisions'"
                             " ORDER BY 1")) == columns
    assert asyncio.run(value(
        db.admin, "SELECT to_regclass('public.decisions_fold_digest_idx')")) is None
    assert asyncio.run(value(db.admin, "SELECT count(*) FROM schema_version"
                             " WHERE version = '0015_fold_digest'")) == 0

    again = _way_back(db, "0015")
    assert again.exit_code == 0 and "way-back 0015: not applied, nothing to do" in again.output

    assert invoke(["db", "migrate"], db.env()).exit_code == 0
    assert asyncio.run(value(
        db.admin, "SELECT count(*) FROM decisions WHERE fold_digest IS NULL")) == 20
    remember("depois da volta")
    assert asyncio.run(value(
        db.admin, "SELECT count(*) FROM decisions WHERE fold_digest IS NULL")) == 0


def test_way_back_0014_or_0013_with_0015_applied_exits_5_and_changes_nothing(db):
    _load(db.app, 5, digest=True)
    versions = "SELECT string_agg(version, ',' ORDER BY version) FROM schema_version"
    before = (asyncio.run(fetch(db.admin, _STATE)), asyncio.run(value(db.admin, versions)))
    for args in (["0014"], ["0013", "--read-only"], ["0013", "--full"]):
        result = _way_back(db, *args)
        assert result.exit_code == 5, (args, result.output)
        assert "way_back_order" in result.output
    assert (asyncio.run(fetch(db.admin, _STATE)),
            asyncio.run(value(db.admin, versions))) == before
