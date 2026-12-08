"""S2 (criteria 8-20): propose, approve and apply only what passes the gate."""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime
from unittest import mock

import pytest

pytestmark = pytest.mark.pg

pytest.importorskip("testcontainers.postgres")
import asyncpg  # noqa: E402

from axon.consolidation import consolidate as C  # noqa: E402
from axon.identity import Gates  # noqa: E402
from axon.store.errors import StoreSchemaTooNew  # noqa: E402
from tests.consolidation import _helpers as h  # noqa: E402
from tests.consolidation._seed import WORK  # noqa: E402


def item(id_: str, summary: str = "t", status: str = "active", **kw) -> dict:
    return {"id": id_, "summary": summary, "status": status, "files": ["a.py"],
            "symbols": ["s"], **kw}


@pytest.fixture
async def db(seeded):
    dsn, manifest = seeded
    con = await asyncpg.connect(dsn)
    decisions = h.Decisions(dsn)
    try:
        yield dsn, manifest["partitions"], con, decisions
    finally:
        await decisions.close()
        await con.close()


# ── the rule, without a database ────────────────────────────────────────────


def test_t11_ac11_normalized_text_makes_one_group() -> None:
    """T-11 AC11: "Usar fila zeta" and "usar  fila zeta" -> one group; NFC and casefold too."""
    groups = C.plan_groups([item("dec-001", "Usar fila zeta"), item("dec-002", "usar  fila zeta")])
    assert [g.ids for g in groups] == [["dec-001", "dec-002"]]
    assert not groups[0].needs_person
    assert len(C.plan_groups([item("dec-001", "café pronto"),
                              item("dec-002", "CAFÉ  pronto")])) == 1


def test_t11_ac11_other_text_mixed_status_or_superseded_makes_no_group() -> None:
    """T-11 AC11: "usar fila zeta" and "usar fila beta" on the same file -> no act; mixed, superseded or deprecated -> no act."""
    assert C.plan_groups([item("dec-001", "usar fila zeta"), item("dec-002", "usar fila beta")]) == []
    for pair in (("active", "draft"), ("active", "superseded"), ("active", "deprecated"),
                 ("superseded", "superseded"), ("deprecated", "deprecated")):
        assert C.plan_groups([item("dec-001", "x", pair[0]), item("dec-002", "x", pair[1])]) == []


def test_t11_ac11_other_metadata_waits_for_a_person() -> None:
    """T-11 AC11: equal texts whose files, symbols, tags, linked_decisions, agent, judged or validation_score differ -> proposed."""
    for field, other in (("files", ["b.py"]), ("symbols", ["z"]), ("tags", ["other"]),
                         ("linked_decisions", ["dec-009"]), ("agent", "codex"),
                         ("judged", True), ("validation_score", 3.0)):
        [group] = C.plan_groups([item("dec-001"), item("dec-002", **{field: other})])
        assert group.needs_person, field
    assert not C.plan_groups([item("dec-001"), item("dec-002")])[0].needs_person


# ── propose ────────────────────────────────────────────────────────────────


async def test_t09_ac9_seed_has_the_case_mix(db) -> None:
    """T-09 AC9: WHEN the fixture seeds THEN 1,200 decisions by add_decision, 400 per partition, with the PoC case mix."""
    dsn, parts, con, _ = db
    assert await con.fetchval("SELECT count(*) FROM public.decisions") == 1200
    for part in ("demo-a", "demo-b", WORK):
        assert await con.fetchval(
            "SELECT count(*) FROM public.decisions WHERE frontmatter->>'repo' = $1", part) == 400
    for part in ("demo-a", "demo-b"):
        cases = parts[part]
        assert {k: len(v) for k, v in cases.items() if k != "total"} == {
            "exact": 30, "same_text_other_meta": 10, "contradictory": 10,
            "superseded_dups": 15, "shared": 5}
    assert "work-sintetico" in os.environ["AXON_WORK_PROJECTS"]


async def test_t10_ac10_demo_a_30_approved_10_proposed_none_for_the_rest(db) -> None:
    """T-10 AC10: WHEN propose --partition demo-a runs THEN 30 acts approved by rule:exact-dup-v1, 10 proposed, 0 for the other cases."""
    dsn, parts, con, _ = db
    code, out = h.run_cli("propose", "--partition", "demo-a")
    assert (code, out.strip()) == (0, "propose demo-a: 30 approved by rule, 10 proposed")
    states = await h.acts_by_state(con, "demo-a")
    assert {k: len(v) for k, v in states.items()} == {"approved": 30, "proposed": 10}
    assert {r["decider"] for r in await con.fetch("SELECT decider FROM consolidation.act")} == {
        "rule:exact-dup-v1"}
    sets = await h.source_sets(con, "demo-a")
    cases = parts["demo-a"]
    assert sets == {frozenset(g) for g in cases["exact"] + cases["same_text_other_meta"]}
    used = set().union(*sets)
    for forbidden in ("contradictory", "superseded_dups", "shared"):
        assert not used & {i for g in cases[forbidden] for i in g}, forbidden


async def test_t08_ac8_propose_reads_only_its_partition_and_opens_through_open_database(db):
    """T-08 AC8: WHEN propose runs THEN only that partition is read; a newer schema stops it with StoreSchemaTooNew and exit 1."""
    dsn, parts, con, _ = db
    await C.propose(dsn, "demo-a")
    repos = {r["repo"] for r in await con.fetch("SELECT DISTINCT repo FROM consolidation.act_source")}
    assert repos == {"demo-a"}
    await con.execute("INSERT INTO schema_version (version, applied_at) VALUES ('9999_future', now())")
    before = await h.row_counts(con)
    with pytest.raises(StoreSchemaTooNew):
        await C.propose(dsn, "demo-b")
    code, _ = h.run_cli("propose", "--partition", "demo-b")
    assert code == 1
    assert await h.row_counts(con) == before


async def test_t12_ac12_unchanged_watermark_writes_nothing(db) -> None:
    """T-12 AC12: WHEN propose runs again with the watermark unchanged THEN 0 rows, `unchanged: demo-a`, exit 0."""
    dsn, _, con, _ = db
    await C.propose(dsn, "demo-a")
    before = await h.row_counts(con)
    code, out = h.run_cli("propose", "--partition", "demo-a")
    assert (code, out.strip()) == (0, "unchanged: demo-a")
    assert await h.row_counts(con) == before


async def test_t12_ac12_a_group_with_an_act_gets_no_second_one(db) -> None:
    """T-12 AC12: a new decision changes the watermark; only the new set gets an act, old sets get none."""
    dsn, parts, con, decisions = db
    await C.propose(dsn, "demo-a")
    acts = await con.fetchval("SELECT count(*) FROM consolidation.act")
    await decisions.add_like(parts["demo-a"]["contradictory"][0][0], summary="Texto unico novo")
    assert not (await C.propose(dsn, "demo-a")).unchanged
    assert await con.fetchval("SELECT count(*) FROM consolidation.act") == acts
    await decisions.add_like(parts["demo-a"]["exact"][0][0])
    assert not (await C.propose(dsn, "demo-a")).unchanged
    assert await con.fetchval("SELECT count(*) FROM consolidation.act") == acts + 1
    assert (await C.propose(dsn, "demo-a")).unchanged


# ── apply ──────────────────────────────────────────────────────────────────


async def test_t13_ac13_apply_writes_ids_only_and_applied_in_one_transaction(db) -> None:
    """T-13 AC13: WHEN apply runs on an approved act THEN one merged_item with act, partition and the newest source's id, no text, and the event applied."""
    dsn, parts, con, decisions = db
    spec = [  # newest first in id order, so time order and id order differ
        ("Grupo M1 texto", datetime(2026, 6, 3, tzinfo=UTC)),
        ("grupo m1 texto", datetime(2026, 6, 1, tzinfo=UTC)),
        ("GRUPO M1  TEXTO", datetime(2026, 6, 2, tzinfo=UTC)),
    ]
    like = parts["demo-a"]["contradictory"][0][0]
    ids = [await decisions.add_like(like, summary=s, timestamp=ts) for s, ts in spec]
    await C.propose(dsn, "demo-a")
    act = await h.act_of(con, ids[0])
    assert await h.last_kind(con, act) == "approved"
    code, out = h.run_cli("apply", "--act", str(act))
    assert code == 0, out
    assert await h.last_kind(con, act) == "applied"
    row = dict(await con.fetchrow("SELECT * FROM consolidation.merged_item WHERE act_id = $1", act))
    assert set(row) == {"id", "act_id", "partition", "representative_id", "created_at"}
    assert (row["partition"], row["representative_id"]) == ("demo-a", ids[0])


async def test_t14_ac14_stale_source_is_refused(db) -> None:
    """T-14 AC14: save_decision rewrote one source's summary after propose -> stale, event refused:stale, no merged_item, exit 2."""
    dsn, parts, con, decisions = db
    await C.propose(dsn, "demo-a")
    pair = parts["demo-a"]["exact"][0]
    act = await h.act_of(con, pair[0])
    original = await decisions.get(pair[0])
    await decisions.save(original.model_copy(update={"summary": "Reescrito depois da proposta"}))
    code, out = h.run_cli("apply", "--act", str(act))
    assert (code, out.strip()) == (2, "refused: stale")
    assert await h.last_kind(con, act) == "refused:stale"
    assert await con.fetchval("SELECT count(*) FROM consolidation.merged_item") == 0


async def test_t15_ac15_cross_partition_and_partition_unknown(db) -> None:
    """T-15 AC15: sources not all in the act's partition -> cross_partition; one with an empty repo -> partition_unknown; exit 2."""
    dsn, parts, con, decisions = db
    a, b = parts["demo-a"]["exact"][0][0], parts["demo-b"]["exact"][0][0]
    forged = await h.forge_act(con, "demo-a", [a, b])
    assert h.run_cli("apply", "--act", str(forged)) == (2, "refused: cross_partition\n")
    assert await h.last_kind(con, forged) == "refused:cross_partition"
    empty = await decisions.add_like(a, repo="")
    forged2 = await h.forge_act(con, "demo-a", [a, empty])
    with pytest.raises(C.Refusal, match="partition_unknown"):
        await C.apply(dsn, forged2)
    assert await h.last_kind(con, forged2) == "refused:partition_unknown"
    assert await con.fetchval("SELECT count(*) FROM consolidation.merged_item") == 0


async def test_t16_ac16_restricted_partition_and_missing_identity_write_nothing(db, no_identity):
    """T-16 AC16: a work_projects partition -> restricted_partition; no identity -> identity_missing; exit 2 and 0 rows."""
    dsn, parts, con, _ = db
    before = await h.row_counts(con)
    assert h.run_cli("propose", "--partition", "demo-a") == (2, "refused: identity_missing\n")
    with pytest.raises(C.Refusal, match="identity_missing"):
        await C.apply(dsn, 1)
    assert await h.row_counts(con) == before


async def test_t16_ac16_work_partition_is_refused(db) -> None:
    """T-16 AC16: propose and apply of a partition listed in work_projects -> restricted_partition, exit 2, nothing written."""
    dsn, parts, con, _ = db
    before = await h.row_counts(con)
    assert h.run_cli("propose", "--partition", WORK) == (2, "refused: restricted_partition\n")
    assert await h.row_counts(con) == before
    forged = await h.forge_act(con, WORK, parts[WORK]["exact"][0])
    before = await h.row_counts(con)
    assert h.run_cli("apply", "--act", str(forged)) == (2, "refused: restricted_partition\n")
    assert await h.row_counts(con) == before
    with mock.patch("axon.consolidation.consolidate.resolve_gates",
                    return_value=Gates(None, False, None)), pytest.raises(C.Refusal):
        C.gate_partition("demo-a")  # unconfigured work projects fail closed


async def test_t17_ac17_not_approved_then_approve_records_name_and_time(db) -> None:
    """T-17 AC17: apply on a proposed act -> not_approved, exit 2; approve --by records the name and the time."""
    dsn, parts, con, _ = db
    await C.propose(dsn, "demo-a")
    act = await h.act_of(con, parts["demo-a"]["same_text_other_meta"][0][0])
    assert h.run_cli("apply", "--act", str(act)) == (2, "refused: not_approved\n")
    assert h.run_cli("approve", "--act", str(act), "--by", "Ana Teste")[0] == 0
    event = await con.fetchrow(
        "SELECT kind, actor, at FROM consolidation.act_event WHERE act_id = $1"
        " ORDER BY id DESC LIMIT 1", act)
    assert (event["kind"], event["actor"]) == ("approved", "Ana Teste")
    assert event["at"] is not None
    assert h.run_cli("apply", "--act", str(act))[0] == 0
    assert h.run_cli("approve", "--act", str(act), "--by", " ") == (2, "refused: name_missing\n")


async def test_t18_ac18_source_already_consolidated(db) -> None:
    """T-18 AC18: IF a source belongs to another applied, not undone act THEN refused:source_already_consolidated, exit 2."""
    dsn, parts, con, decisions = db
    await C.propose(dsn, "demo-a")
    pair = parts["demo-a"]["exact"][0]
    first = await h.act_of(con, pair[0])
    await C.apply(dsn, first)
    new_id = await decisions.add_like(pair[0])
    await C.propose(dsn, "demo-a")
    second = await con.fetchval(
        "SELECT act_id FROM consolidation.act_source WHERE source_id = $1", new_id)
    assert await h.last_kind(con, second) == "approved"
    assert h.run_cli("apply", "--act", str(second)) == (
        2, "refused: source_already_consolidated\n")
    assert await h.last_kind(con, second) == "refused:source_already_consolidated"


async def test_t19_ac19_two_applies_or_two_proposes_at_once(db) -> None:
    """T-19 AC19: two apply of one act at once -> one applied, the other already_applied; two propose -> the second writes 0 rows."""
    dsn, parts, con, _ = db
    results = await asyncio.gather(C.propose(dsn, "demo-a"), C.propose(dsn, "demo-a"))
    assert sorted(r.unchanged for r in results) == [False, True]
    assert await con.fetchval("SELECT count(*) FROM consolidation.act") == 40
    assert await con.fetchval("SELECT count(*) FROM consolidation.partition_watermark") == 1
    act = await h.act_of(con, parts["demo-a"]["exact"][1][0])
    results = await asyncio.gather(C.apply(dsn, act), C.apply(dsn, act), return_exceptions=True)
    refusals = [r for r in results if isinstance(r, C.Refusal)]
    assert [r.code for r in refusals] == ["already_applied"], results
    assert await con.fetchval(
        "SELECT count(*) FROM consolidation.merged_item WHERE act_id = $1", act) == 1
    assert h.run_cli("apply", "--act", str(act)) == (2, "refused: already_applied\n")


async def test_t20_ac20_failure_after_the_merged_item_rolls_back(db) -> None:
    """T-20 AC20: IF apply fails after the merged_item and before applied THEN rollback, 0 merged_item for that act."""
    dsn, parts, con, _ = db
    await C.propose(dsn, "demo-a")
    act = await h.act_of(con, parts["demo-a"]["exact"][2][0])

    async def boom(c: asyncpg.Connection) -> None:
        assert await c.fetchval(
            "SELECT count(*) FROM consolidation.merged_item WHERE act_id = $1", act) == 1
        raise RuntimeError("injected failure")

    with pytest.raises(RuntimeError, match="injected"):
        await C.apply(dsn, act, _after_merged_item=boom)
    assert await con.fetchval(
        "SELECT count(*) FROM consolidation.merged_item WHERE act_id = $1", act) == 0
    assert await h.last_kind(con, act) == "approved"


async def test_t02_ac2_the_origin_is_unchanged_after_propose_and_apply(db) -> None:
    """T-02 AC2: propose and apply run in consolidation transactions: the dump sha256 of decisions does not change."""
    dsn, parts, con, _ = db
    before = await h.dump_hash(con)
    await C.propose(dsn, "demo-a")
    await C.apply(dsn, await h.act_of(con, parts["demo-a"]["exact"][3][0]))
    assert await h.dump_hash(con) == before
