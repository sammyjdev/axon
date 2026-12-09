"""Fase 4, S4 on Postgres (crit 15, 17, 19): memories are decisions of `openbot-<agent>`
in the process partition; the statement timeout and the retry on a dead connection.
Runs in CI, each test on a database of its own."""

from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.pg

import asyncpg  # noqa: E402

from axon import provenance  # noqa: E402
from axon.observability.traced_tool import error_code  # noqa: E402
from axon.store.memory import MemoryError, project_of, rank  # noqa: E402
from tests._store_helpers import fetch, fresh_database, value  # noqa: E402

PROJECT = project_of("test-agent")
DIGEST = "Digest diário às 09:00 (horário de Brasília)"


@pytest.fixture
def dsn(monkeypatch):
    with fresh_database() as url:
        monkeypatch.setenv("AXON_PG_URL", url)
        yield url


async def _with_memory(call):
    from axon.store import open_store

    async with open_store("default") as store:
        return await call(store.memory)


def _as(monkeypatch, partition: str) -> None:
    monkeypatch.setenv("AXON_PARTITION", partition)
    provenance.reset_for_tests()


def test_remember_stores_one_active_decision_with_the_process_scope(dsn):
    stored = asyncio.run(_with_memory(lambda m: m.remember(PROJECT, DIGEST)))
    assert stored[0] is True
    rows = asyncio.run(fetch(
        dsn, "SELECT id, body, frontmatter->>'repo' AS repo, frontmatter->>'status' AS status,"
        " frontmatter->>'agent' AS agent, identity_partition, origin_agent FROM decisions"))
    [row] = rows
    assert row["id"] == stored[1]
    assert row["body"] == DIGEST
    assert (row["repo"], row["status"], row["agent"]) == (PROJECT, "active", "manual")
    assert (row["identity_partition"], row["origin_agent"]) == ("personal", "test-agent")


def test_the_same_folded_text_is_stored_once(dsn):
    first = asyncio.run(_with_memory(lambda m: m.remember(PROJECT, DIGEST)))
    again = asyncio.run(_with_memory(
        lambda m: m.remember(PROJECT, "DIGEST DIARIO AS 09:00 (HORARIO DE BRASILIA)")))
    assert again == (False, first[1])
    assert asyncio.run(value(dsn, "SELECT count(*) FROM decisions")) == 1


def test_empty_text_stores_nothing(dsn):
    with pytest.raises(MemoryError) as refused:
        asyncio.run(_with_memory(lambda m: m.remember(PROJECT, " \n\t ")))
    assert refused.value.code == "empty_text"


def test_recall_reads_only_the_project_and_the_partition(dsn, monkeypatch):
    asyncio.run(_with_memory(lambda m: m.remember(PROJECT, DIGEST)))
    asyncio.run(_with_memory(lambda m: m.remember(project_of("other"), "digest de outro")))
    mine = asyncio.run(_with_memory(lambda m: m.all_of(PROJECT)))
    assert [m.text for m in rank(mine, "horario digest", 5)] == [DIGEST]

    _as(monkeypatch, "employer")
    assert asyncio.run(_with_memory(lambda m: m.all_of(PROJECT))) == []


def test_forget_deletes_one_memory_of_the_project_and_partition(dsn, monkeypatch):
    _, kept = asyncio.run(_with_memory(lambda m: m.remember(PROJECT, "fica")))
    _, gone = asyncio.run(_with_memory(lambda m: m.remember(PROJECT, "sai")))
    _, elsewhere = asyncio.run(_with_memory(lambda m: m.remember(project_of("other"), "outro")))

    asyncio.run(_with_memory(lambda m: m.forget(PROJECT, gone)))
    left = {m.id for m in asyncio.run(_with_memory(lambda m: m.all_of(PROJECT)))}
    assert left == {kept}

    for memory_id in (gone, elsewhere, "dec-999", "not-an-id"):
        with pytest.raises(MemoryError) as refused:
            asyncio.run(_with_memory(lambda m, i=memory_id: m.forget(PROJECT, i)))
        assert refused.value.code == "not_found"

    _as(monkeypatch, "employer")
    with pytest.raises(MemoryError):
        asyncio.run(_with_memory(lambda m: m.forget(PROJECT, kept)))
    assert asyncio.run(value(dsn, "SELECT count(*) FROM decisions")) == 2


def test_axon_forget_on_the_command_line(dsn):
    from typer.testing import CliRunner

    from axon.__main__ import app

    _, memory_id = asyncio.run(_with_memory(lambda m: m.remember(PROJECT, "apagar")))
    runner = CliRunner()
    done = runner.invoke(app, ["forget", "--project", PROJECT, "--id", memory_id])
    assert done.exit_code == 0 and f"forgotten {memory_id}" in done.output
    again = runner.invoke(app, ["forget", "--project", PROJECT, "--id", memory_id])
    assert again.exit_code == 1 and "not_found" in again.output
    assert asyncio.run(value(dsn, "SELECT count(*) FROM decisions")) == 0


def test_a_statement_past_the_limit_ends_with_timeout(dsn, monkeypatch):
    from axon.store.pool import create_pool, run_on

    monkeypatch.setenv("AXON_STATEMENT_TIMEOUT_MS", "500")

    async def slow():
        pool = await create_pool(dsn, min_size=1, max_size=1)
        try:
            return await run_on(pool, lambda con: con.fetchval("SELECT pg_sleep(2)"))
        finally:
            await pool.close()

    with pytest.raises(asyncpg.QueryCanceledError) as cancelled:
        asyncio.run(slow())
    assert error_code(cancelled.value) == "timeout"


def test_without_the_variable_no_statement_timeout(dsn, monkeypatch):
    from axon.store.pool import create_pool, run_on

    monkeypatch.delenv("AXON_STATEMENT_TIMEOUT_MS", raising=False)

    async def setting():
        pool = await create_pool(dsn, min_size=1, max_size=1)
        try:
            return await run_on(pool, lambda con: con.fetchval("SHOW statement_timeout"))
        finally:
            await pool.close()

    assert asyncio.run(setting()) == "0"


def test_after_every_pool_connection_is_terminated_the_next_call_succeeds(dsn):
    from axon.store import open_store

    async def scenario() -> list[str]:
        async with open_store("default") as store:
            await store.memory.remember(PROJECT, DIGEST)
            admin = await asyncpg.connect(dsn)
            try:
                ended = await admin.fetchval(
                    "SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity"
                    " WHERE datname = current_database() AND pid <> pg_backend_pid()")
            finally:
                await admin.close()
            assert ended >= 1
            await asyncio.sleep(0.2)
            return [m.id for m in await store.memory.all_of(PROJECT)]

    assert len(asyncio.run(scenario())) == 1
