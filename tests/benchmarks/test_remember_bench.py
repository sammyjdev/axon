"""`benchmarks.remember` (axon-gravacao-lenta, crit 2 and 3): it refuses any database but
a disposable one on 127.0.0.1:55500-55599 before connecting, and the rows it loads by SQL
look like the rows `axon_remember` writes."""

from __future__ import annotations

import asyncio

import pytest

from benchmarks.remember import __main__ as bench
from benchmarks.remember import worker


@pytest.mark.parametrize("dsn", [
    "postgresql://bench@127.0.0.1:5432/axonbench",
    "postgresql://bench@localhost:55500/axonbench",
    "postgresql://bench@127.0.0.1:55600/axonbench",
    "postgresql://bench@127.0.0.1/axonbench",
    "postgresql://bench@127.0.0.1:55500/axonbench?host=10.0.0.1",
    "postgresql://bench@127.0.0.1:55500,127.0.0.1:5432/axonbench",
    "mysql://bench@127.0.0.1:55500/axonbench",
])
def test_any_other_database_exits_2_before_connecting(dsn, monkeypatch, tmp_path):
    import asyncpg

    def no_connect(*a, **k):
        raise AssertionError("connected")

    monkeypatch.setattr(asyncpg, "connect", no_connect)
    with pytest.raises(SystemExit) as refused:
        bench.main(["--dsn", dsn, "--out", str(tmp_path / "out.json")])
    assert refused.value.code == 2
    assert not (tmp_path / "out.json").exists()


def test_the_disposable_cluster_passes_the_check():
    bench.check_dsn("postgresql://bench@127.0.0.1:55500/axonbench")
    bench.check_dsn("postgresql://bench@127.0.0.1:55599/axonbench")


def test_texts_are_the_same_for_a_seed_and_differ_between_tags():
    words = worker.vocabulary("s")
    assert worker.vocabulary("s") == words
    one, again, other = (worker.text("s", t, words) for t in ("a", "a", "b"))
    assert one == again != other
    assert 0 < len(one) <= 250


@pytest.mark.pg
def test_a_loaded_row_has_the_columns_and_keys_of_a_written_one(monkeypatch):
    from tests._store_helpers import fetch
    from tests.fase4._roles import invoke, roles_database

    with roles_database() as db:
        assert invoke(["db", "migrate"], db.env()).exit_code == 0
        monkeypatch.setenv("AXON_PG_URL", db.app)
        monkeypatch.setenv("AXON_MIGRATE_ON_OPEN", "0")
        loaded = asyncio.run(worker.load(db.app, 3, "seed"))
        assert loaded["rows"] == 3

        async def write() -> str:
            from axon.mcp import memory_tools
            from axon.store import close_process_store, open_process_store

            await open_process_store()
            try:
                return await memory_tools.axon_remember("um texto gravado pela ferramenta")
            finally:
                await close_process_store()

        assert asyncio.run(write()) == "remembered dec-004"
        rows = asyncio.run(fetch(db.admin, "SELECT * FROM decisions ORDER BY id"))
        assert [r["id"] for r in rows] == ["dec-001", "dec-002", "dec-003", "dec-004"]

        def shape(row: dict) -> tuple:
            import json

            fm = row["frontmatter"]
            fm = json.loads(fm) if isinstance(fm, str) else fm
            filled = frozenset(k for k, v in row.items() if v is not None)
            return filled, frozenset(fm)

        assert len({shape(r) for r in rows}) == 1
        assert len({(r["origin_agent"], r["identity_partition"]) for r in rows}) == 1
