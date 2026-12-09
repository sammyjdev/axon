"""S3 (criteria 21-26): undo, the view without a copy of the text, 10,000 decisions, docs."""

from __future__ import annotations

import random
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

pytestmark = pytest.mark.pg

pytest.importorskip("testcontainers.postgres")
import asyncpg  # noqa: E402

from axon.consolidation import consolidate as C  # noqa: E402
from axon.consolidation import view as V  # noqa: E402
from tests._store_helpers import STAMP_SQL, stamp_row  # noqa: E402
from tests.consolidation import _helpers as h  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
LOAD_SEED = "fase2-load1"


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


def keys(items: list[dict]) -> set[tuple[str, str]]:
    return {(i["id"], i["fingerprint"]) for i in items}


def merged(items: list[dict]) -> list[dict]:
    return [i for i in items if i["kind"] == "merged"]


async def test_t21_ac21_undo_gives_back_the_view_before_apply(db) -> None:
    """T-21 AC21: WHEN undo --act --by runs on an applied act THEN the event undone, and view returns the (id, fingerprint) set from before apply."""
    dsn, parts, con, _ = db
    await C.propose(dsn, "demo-a")
    act = await h.act_of(con, parts["demo-a"]["exact"][0][0])
    before = keys(await V.view(dsn, "demo-a"))
    await C.apply(dsn, act)
    assert keys(await V.view(dsn, "demo-a")) != before
    assert h.run_cli("undo", "--act", str(act), "--by", "Ana Teste")[0] == 0
    assert keys(await V.view(dsn, "demo-a")) == before
    kinds = [r["kind"] for r in await con.fetch(
        "SELECT kind FROM consolidation.act_event WHERE act_id = $1 ORDER BY id", act)]
    assert kinds == ["approved", "applied", "undone"]
    assert h.run_cli("undo", "--act", str(act), "--by", "Ana") == (2, "refused: already_undone\n")
    other = await h.act_of(con, parts["demo-a"]["exact"][1][0])
    assert h.run_cli("undo", "--act", str(other), "--by", "Ana") == (2, "refused: not_applied\n")


async def test_t22_ac22_origin_unchanged_and_sources_keep_their_fingerprints(db, capsys) -> None:
    """T-22 AC22: after propose, approve, apply and undo on two partitions THEN the dump sha256 equals the one before the first propose, and 100% of applied sources match act_source."""
    dsn, _, con, _ = db
    before = await h.dump_hash(con)
    for part in ("demo-a", "demo-b"):
        await C.propose(dsn, part)
    for act in [r["id"] for r in await con.fetch("SELECT id FROM consolidation.act ORDER BY id")]:
        if await h.last_kind(con, act) == "proposed":
            await C.approve(dsn, act, "Ana Teste")
        await C.apply(dsn, act)
        if act % 3 == 0:
            await C.undo(dsn, act, "Ana Teste")
    assert await h.dump_hash(con) == before
    applied = "(SELECT kind FROM consolidation.act_event e WHERE e.act_id = s.act_id ORDER BY e.id DESC LIMIT 1) = 'applied'"
    total = await con.fetchval(f"SELECT count(*) FROM consolidation.act_source s WHERE {applied}")  # noqa: S608
    same = await con.fetchval(
        "SELECT count(*) FROM consolidation.act_source s JOIN public.decisions d ON d.id = s.source_id"  # noqa: S608
        " WHERE consolidation.fingerprint(d.frontmatter, d.body, d.vault_path, d.created_at)"
        f" = s.fingerprint AND {applied}")
    assert total > 0 and same == total
    with capsys.disabled():  # into the CI log (criterion 26)
        print(f"\nT-22: dump sha256 {before} unchanged; {same}/{total} applied sources match")


async def test_t23_ac23_view_reads_the_text_live_and_unites_the_metadata(db) -> None:
    """T-23 AC23: WHEN view --partition demo-a runs THEN the uncovered demo-a decisions plus one item per applied act, with the live summary, the unions, the common status and consolidated_from; nothing from another partition."""
    dsn, parts, con, decisions = db
    like = parts["demo-a"]["contradictory"][0][0]
    a = await decisions.add_like(like, summary="Grupo V texto", files=[Path("a.py")],
                                 symbols=["s1"], tags=["t-one"], linked_decisions=["dec-005"],
                                 timestamp=datetime(2026, 6, 1, tzinfo=UTC))
    b = await decisions.add_like(like, summary="grupo v  texto", files=[Path("b.py")],
                                 symbols=["s2"], tags=["t-two"], linked_decisions=[a, "dec-007"],
                                 timestamp=datetime(2026, 6, 2, tzinfo=UTC))
    await C.propose(dsn, "demo-a")
    await C.propose(dsn, "demo-b")
    act = await h.act_of(con, a)
    await C.approve(dsn, act, "Ana")
    await C.apply(dsn, act)
    for g in parts["demo-a"]["exact"][:3] + parts["demo-b"]["exact"][:2]:
        await C.apply(dsn, await h.act_of(con, g[0]))
    items = await V.view(dsn, "demo-a")
    covered = {a, b} | {i for g in parts["demo-a"]["exact"][:3] for i in g}
    assert len([i for i in items if i["kind"] == "decision"]) == 402 - len(covered)
    assert not covered & {i["id"] for i in items if i["kind"] == "decision"}
    assert len(merged(items)) == 4 and {i["partition"] for i in items} == {"demo-a"}
    [item] = [i for i in merged(items) if i["act"] == act]
    assert item["summary"] == "grupo v  texto"  # the newest source, verbatim
    assert (item["files"], item["symbols"], item["tags"]) == (["a.py", "b.py"], ["s1", "s2"],
                                                               ["t-one", "t-two"])
    assert item["linked_decisions"] == ["dec-005", "dec-007"]
    assert item["status"] == "active"
    assert [s["id"] for s in item["consolidated_from"]] == [a, b]
    for s in item["consolidated_from"]:
        row = await con.fetchrow(
            "SELECT consolidation.fingerprint(frontmatter, body, vault_path, created_at) AS fp,"
            " created_at, frontmatter->>'git_hash' AS gh FROM public.decisions WHERE id = $1",
            s["id"])
        assert (s["fingerprint"], s["timestamp"], s["git_hash"]) == (
            row["fp"], row["created_at"].isoformat(), row["gh"])
    # no copy: the text the view shows is the one in decisions now
    assert "summary" not in {c for r in await con.fetch(
        "SELECT column_name AS c FROM information_schema.columns"
        " WHERE table_schema = 'consolidation'") for c in [r["c"]]}
    code, out = h.run_cli("view", "--partition", "demo-a")
    assert code == 0 and out.startswith(f"view demo-a: {len(items)} items (4 merged)")


async def test_t23_ac23_git_event_rewrite_makes_the_act_drift(db) -> None:
    """T-23 AC23: hooks/git_event.py rewrites one source's agent (save_decision) -> its act drifts and its sources show again."""
    dsn, parts, con, decisions = db
    await C.propose(dsn, "demo-a")
    pair = parts["demo-a"]["exact"][0]
    act = await h.act_of(con, pair[0])
    await C.apply(dsn, act)
    assert await V.drifted(dsn, "demo-a") == []
    existing = await decisions.get(pair[0])
    # what git_event.on_commit does when the agent of a captured commit differs
    await decisions.save(existing.model_copy(update={"agent": "codex"}))
    items = await V.view(dsn, "demo-a")
    assert all(i["act"] != act for i in merged(items))
    assert set(pair) <= {i["id"] for i in items}
    assert await V.drifted(dsn, "demo-a") == [act]
    assert h.run_cli("drifted", "--partition", "demo-a") == (0, f"drifted demo-a: 1 act(s)\nact {act}\n")
    await decisions.save(existing)  # the state is read, not stored: putting it back undrifts
    assert await V.drifted(dsn, "demo-a") == []


async def test_t23_ac23_rekey_repo_moves_a_source_and_the_act_drifts(db, tmp_path: Path) -> None:
    """T-23 AC23: `axon rekey-repo --apply` moves a source to another partition -> its act drifts; the source leaves demo-a."""
    dsn, parts, con, decisions = db
    checkout = tmp_path / "demo-moved"
    checkout.mkdir()
    git = ["git", "-C", str(checkout), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run([*git, "init", "-q"], check=True)  # noqa: S603
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)  # noqa: S603
    commit = subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True,  # noqa: S603
                            text=True).stdout.strip()
    like = parts["demo-a"]["contradictory"][0][0]
    ids = [await decisions.add_like(like, summary="Texto do rekey", git_hash=commit)
           for _ in range(2)]
    await C.propose(dsn, "demo-a")
    act = await h.act_of(con, ids[0])
    await C.apply(dsn, act)
    code, out = h.run_axon("rekey-repo", str(checkout), "--apply", "--only-key", "demo-a")
    assert code == 0, out
    assert await V.drifted(dsn, "demo-a") == [act]
    assert not set(ids) & {i["id"] for i in await V.view(dsn, "demo-a")}
    moved = {r["id"] for r in await con.fetch(
        "SELECT id FROM public.decisions WHERE frontmatter->>'repo' = 'demo-moved'")}
    assert moved == set(ids)
    await C.undo(dsn, act, "Ana")  # a drifted act can still be undone


async def test_t24_ac24_readers_are_byte_identical_with_applied_acts(db, tmp_path, monkeypatch):
    """T-24 AC24: WHEN applied acts exist THEN recall_context, .axon/context.md, axon_search and axon_get_context give the same bytes as with no act."""
    from axon.hooks.file_bridge import update_context_file
    from axon.mcp import server
    from axon.recall.strategy import recall_context
    from axon.store import open_store

    dsn, parts, con, _ = db
    root = tmp_path / "demo-a"
    root.mkdir()

    async def outputs() -> dict[str, str]:
        async with open_store("default") as opened:
            store = opened.sessions
            await store.init()
            path = await update_context_file(root, store=store)
            return {
                "recall_context": await recall_context("demo-a", store=store),
                "context.md": path.read_text(encoding="utf-8"),
                "axon_search": await server.axon_search(query="fila zeta", repo="demo-a"),
                "axon_get_context": await server.axon_get_context(repo="demo-a"),
            }

    before = await outputs()
    await C.propose(dsn, "demo-a")
    for g in parts["demo-a"]["exact"]:
        await C.apply(dsn, await h.act_of(con, g[0]))
    assert len((await h.acts_by_state(con, "demo-a"))["applied"]) == 30
    after = await outputs()
    assert after == before
    assert "fila zeta" in before["axon_search"].lower()


@pytest.fixture
def empty_dsn():
    from tests._store_helpers import fresh_database

    with fresh_database() as dsn:
        yield dsn


async def test_t25_ac25_ten_thousand_decisions_in_one_partition(empty_dsn, capsys) -> None:
    """T-25 AC25: WHEN 10,000 synthetic decisions (seed fase2-load1) are in one partition THEN propose <= 10 s, unchanged propose <= 2 s, view <= 5 s."""
    from axon.store.pg_migrations import apply_pg_migrations

    rng = random.Random(LOAD_SEED)
    base = datetime(2026, 1, 1, tzinfo=UTC)
    texts = [f"Decisao de carga {rng.getrandbits(48):012x}" for _ in range(9000)]
    texts += [texts[rng.randrange(9000)] for _ in range(1000)]  # about 1,000 duplicates
    rng.shuffle(texts)
    rows = [
        (f"dec-{n + 1:05d}",
         {"id": f"dec-{n + 1:05d}", "timestamp": (base + timedelta(seconds=n)).isoformat(),
          "agent": "manual", "repo": "demo-load", "files": [f"src/m{n % 50}.py"],
          "symbols": [], "summary": text, "validation_score": 0.0, "judged": False,
          "git_hash": None, "linked_decisions": [], "tags": [], "status": "active"},
         text, base + timedelta(seconds=n))
        for n, text in enumerate(texts)
    ]
    dsn = empty_dsn
    con = await asyncpg.connect(dsn)
    try:
        await h.init_jsonb(con)
        await apply_pg_migrations(con)
        stamp = await stamp_row(con, "decisions")
        await con.executemany(
            f"INSERT INTO decisions (id, frontmatter, body, vault_path, created_at, {STAMP_SQL})"
            " VALUES ($1, $2, $3, NULL, $4, $5, $6, $7, $8, $9)",
            [(*row, *stamp.values()) for row in rows])
        started = time.perf_counter()
        first = await C.propose(dsn, "demo-load")
        t_new = time.perf_counter() - started
        started = time.perf_counter()
        again = await C.propose(dsn, "demo-load")
        t_same = time.perf_counter() - started
        started = time.perf_counter()
        items = await V.view(dsn, "demo-load")
        t_view = time.perf_counter() - started
        acts = await con.fetchval("SELECT count(*) FROM consolidation.act")
    finally:
        await con.close()
    with capsys.disabled():  # into the CI log (criteria 25, 26)
        print(f"\nT-25 seed {LOAD_SEED}: 10,000 decisions, {acts} acts;"
              f" propose {t_new:.2f} s, unchanged propose {t_same:.2f} s, view {t_view:.2f} s")
    assert not first.unchanged and again.unchanged and acts > 0
    assert len(items) == 10_000
    assert t_new <= 10 and t_same <= 2 and t_view <= 5


def test_t26_ac26_docs_list_the_commands_and_the_way_back() -> None:
    """T-26 AC26: PROJECT_OVERVIEW lists axon consolidate {propose,approve,apply,undo,view,drifted}; storage.md holds 0012 and its way back."""
    overview = (ROOT / "docs" / "PROJECT_OVERVIEW.md").read_text(encoding="utf-8")
    assert "`axon consolidate {propose,approve,apply,undo,view,drifted}`" in overview
    storage = (ROOT / "docs" / "storage.md").read_text(encoding="utf-8")
    assert "## Migration 0012: consolidation" in storage
    assert "DELETE FROM schema_version WHERE version = '0012_consolidation';" in h.way_back_sql()
    reliability = (ROOT / "docs" / "RELIABILITY.md").read_text(encoding="utf-8")
    [row] = [ln for ln in reliability.splitlines() if ln.startswith("| Consolidation, I-03")]
    for words in ("122 of 122", "10,000", "fase2-load1", "run 48106448210", "2026-12-08"):
        assert words in row, words
