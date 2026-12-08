"""Consolidation reads only the process's identity partition (Fase 3, S3 crit 24)."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.pg

pytest.importorskip("testcontainers.postgres")
import asyncpg  # noqa: E402

from axon import provenance  # noqa: E402
from axon.consolidation import consolidate as C  # noqa: E402
from axon.consolidation import view as V  # noqa: E402
from tests.consolidation import _helpers as h  # noqa: E402


@pytest.fixture
async def db(seeded):
    dsn, manifest = seeded
    con = await asyncpg.connect(dsn)
    try:
        yield dsn, manifest["partitions"], con
    finally:
        await con.close()


def _as(monkeypatch, partition: str) -> None:
    monkeypatch.setenv("AXON_PARTITION", partition)
    provenance.reset_for_tests()


async def _unguarded(con: asyncpg.Connection, table: str, sql: str, *args) -> object:
    """One statement with the partition guard of `table` off, then on again, ALWAYS."""
    await con.execute(f"ALTER TABLE {table} DISABLE TRIGGER provenance_guard")
    try:
        return await con.fetchval(sql, *args)
    finally:
        await con.execute(f"ALTER TABLE {table} ENABLE ALWAYS TRIGGER provenance_guard")


async def test_a_new_act_records_the_process_partition(db) -> None:
    dsn, _, con = db
    await C.propose(dsn, "demo-a")
    assert set(await con.fetchval(
        "SELECT array_agg(DISTINCT identity_partition) FROM consolidation.act")) == {"personal"}


async def test_an_act_written_before_0013_counts_as_not_applied(db) -> None:
    """Its sources come back one by one, under the read rule; no merged item for it."""
    dsn, parts, con = db
    ids = list(parts["demo-a"]["exact"][0])
    before = await V.view(dsn, "demo-a")
    act = await _unguarded(
        con, "consolidation.act",
        "INSERT INTO consolidation.act (partition, decider, group_key, source_set_hash,"
        " watermark) VALUES ('demo-a', 'test:pre-0013', 'k', 'pre-0013', 'w') RETURNING id")
    for sid in ids:
        await con.execute(
            "INSERT INTO consolidation.act_source"
            " (act_id, source_id, fingerprint, repo, status, ts, git_hash)"
            " SELECT $1, id, consolidation.fingerprint(frontmatter, body, vault_path,"
            " created_at), frontmatter->>'repo', frontmatter->>'status', created_at,"
            " frontmatter->>'git_hash' FROM public.decisions WHERE id = $2", act, sid)
    await con.execute(
        "INSERT INTO consolidation.merged_item (act_id, partition, representative_id)"
        " VALUES ($1, 'demo-a', $2)", act, ids[0])
    await con.execute(
        "INSERT INTO consolidation.act_event (act_id, kind, actor) VALUES ($1, 'applied', 't')",
        act)
    assert await h.last_kind(con, act) == "applied"

    after = await V.view(dsn, "demo-a")

    assert after == before
    shown = {i["id"] for i in after if i["kind"] == "decision"}
    assert set(ids) <= shown
    assert all(i.get("act") != act for i in after)
    assert act not in await V.drifted(dsn, "demo-a")
    # and its partition is none the process has: every step on it is refused
    for step in (lambda: C.approve(dsn, act, "Ana"), lambda: C.apply(dsn, act),
                 lambda: C.undo(dsn, act, "Ana")):
        with pytest.raises(C.Refusal, match="cross_partition"):
            await step()


async def test_apply_refuses_a_source_of_another_partition(db) -> None:
    dsn, parts, con = db
    await C.propose(dsn, "demo-a")
    source = parts["demo-a"]["exact"][0][0]
    act = await h.act_of(con, source)
    assert await h.last_kind(con, act) == "approved"
    await _unguarded(
        con, "public.decisions",
        "UPDATE public.decisions SET identity_partition = 'employer' WHERE id = $1", source)

    with pytest.raises(C.Refusal, match="cross_partition"):
        await C.apply(dsn, act)
    assert await h.last_kind(con, act) == "refused:cross_partition"
    assert await con.fetchval(
        "SELECT count(*) FROM consolidation.merged_item WHERE act_id = $1", act) == 0
    # the moved source is not in this partition's view any more
    assert source not in {i["id"] for i in await V.view(dsn, "demo-a")}


async def test_another_partition_sees_none_of_the_decisions_or_acts(db, monkeypatch) -> None:
    dsn, parts, con = db
    await C.propose(dsn, "demo-a")
    act = await h.act_of(con, parts["demo-a"]["exact"][0][0])
    await C.apply(dsn, act)
    assert [i for i in await V.view(dsn, "demo-a") if i["kind"] == "merged"]

    _as(monkeypatch, "employer")

    assert await V.view(dsn, "demo-a") == []
    assert await V.drifted(dsn, "demo-a") == []
    for step in (lambda: C.approve(dsn, act, "Ana"), lambda: C.apply(dsn, act),
                 lambda: C.undo(dsn, act, "Ana")):
        with pytest.raises(C.Refusal, match="cross_partition"):
            await step()
    result = await C.propose(dsn, "demo-a")
    assert (result.approved, result.proposed) == (0, 0)
    assert await con.fetchval(
        "SELECT count(*) FROM consolidation.act WHERE identity_partition = 'employer'") == 0
