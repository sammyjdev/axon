"""Shared by the consolidation tests: the dump hash, row counts, the way back of 0012."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import asyncpg

from axon.store.pg_migrations import PG_MIGRATIONS_DIR
from tests._store_helpers import stamp_row

DOC = Path(__file__).resolve().parents[2] / "docs" / "storage.md"
WAY_BACK_HEADING = "## Code downgrade after 0012"
TABLES = ("act", "act_source", "act_event", "merged_item", "partition_watermark")

#: sha256 of every row of public.decisions, ordered by id.
DUMP_SQL = (
    "SELECT encode(sha256(convert_to(COALESCE(string_agg("
    "id || E'\\x1f' || frontmatter::text || E'\\x1f' || COALESCE(body, '') || E'\\x1f' || "
    "COALESCE(vault_path, '') || E'\\x1f' || (created_at AT TIME ZONE 'UTC')::text, "
    "E'\\n' ORDER BY id), ''), 'UTF8')), 'hex') FROM public.decisions"
)


async def dump_hash(con: asyncpg.Connection) -> str:
    return await con.fetchval(DUMP_SQL)


async def row_counts(con: asyncpg.Connection) -> dict[str, int]:
    return {
        t: await con.fetchval(f"SELECT count(*) FROM consolidation.{t}")  # noqa: S608
        for t in TABLES
    }


def migrations_through(folder: Path, last: str) -> Path:
    """A copy of the shipped migrations whose names sort up to `last` (e.g. "0011")."""
    folder.mkdir(parents=True, exist_ok=True)
    for path in PG_MIGRATIONS_DIR.glob("*.sql"):
        if path.name[:4] <= last:
            shutil.copy(path, folder / path.name)
    return folder


def way_back_sql() -> str:
    text = DOC.read_text(encoding="utf-8")
    assert text.count(f"{WAY_BACK_HEADING}\n") == 1
    section = re.split(r"^## ", text.split(f"{WAY_BACK_HEADING}\n", 1)[1], maxsplit=1,
                       flags=re.M)[0]
    [block] = re.findall(r"```sql\n(.*?)```", section, flags=re.S)
    return block


async def guard_triggers(con: asyncpg.Connection) -> set[str]:
    rows = await con.fetch(
        "SELECT tgname FROM pg_trigger WHERE tgrelid = 'public.decisions'::regclass"
        " AND NOT tgisinternal"
    )
    return {r["tgname"] for r in rows}


async def insert_decision(con: asyncpg.Connection, n: int, repo: str = "demo-a") -> None:
    """A fictional row written straight to the table (outside any consolidation)."""
    stamp = await stamp_row(con, "decisions")
    extra = "".join(f", {column}" for column in stamp)
    slots = "".join(f", ${i}" for i in range(5, 5 + len(stamp)))
    await con.execute(
        f"INSERT INTO public.decisions (id, frontmatter, body, vault_path, created_at{extra})"
        " VALUES ($1, $2::jsonb, $3, NULL, '2026-01-01T00:00:00Z'::timestamptz"
        f" + make_interval(mins => $4){slots})",
        f"dec-{n:03d}",
        '{"repo": "%s", "status": "active", "summary": "Texto sintetico %d"}' % (repo, n),
        f"Texto sintetico {n}",
        n,
        *stamp.values(),
    )


async def last_kind(con: asyncpg.Connection, act_id: int) -> str | None:
    return await con.fetchval(
        "SELECT kind FROM consolidation.act_event WHERE act_id = $1 ORDER BY id DESC LIMIT 1",
        act_id)


async def acts_by_state(con: asyncpg.Connection, partition: str) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for r in await con.fetch(
        "SELECT a.id, (SELECT kind FROM consolidation.act_event e WHERE e.act_id = a.id"
        " ORDER BY e.id DESC LIMIT 1) AS kind FROM consolidation.act a WHERE a.partition = $1"
        " ORDER BY a.id", partition):
        out.setdefault(r["kind"], []).append(r["id"])
    return out


async def source_sets(con: asyncpg.Connection, partition: str) -> set[frozenset[str]]:
    sets: dict[int, set[str]] = {}
    for r in await con.fetch(
        "SELECT s.act_id, s.source_id FROM consolidation.act_source s"
        " JOIN consolidation.act a ON a.id = s.act_id WHERE a.partition = $1", partition):
        sets.setdefault(r["act_id"], set()).add(r["source_id"])
    return {frozenset(v) for v in sets.values()}


async def act_of(con: asyncpg.Connection, source_id: str) -> int:
    return await con.fetchval(
        "SELECT act_id FROM consolidation.act_source WHERE source_id = $1 ORDER BY act_id LIMIT 1",
        source_id)


async def forge_act(con: asyncpg.Connection, partition: str, ids: list[str],
                    kind: str = "approved") -> int:
    """An act written by hand, for refusals that a normal propose cannot reach."""
    stamp = await stamp_row(con, "consolidation.act")
    extra = ", identity_partition" if stamp else ""
    act = await con.fetchval(
        "INSERT INTO consolidation.act (partition, decider, group_key, source_set_hash, watermark"
        f"{extra}) VALUES ($1, 'test:forged', 'k', $2, 'w'{', $3' if stamp else ''}) RETURNING id",
        partition, f"forged-{'-'.join(ids)}-{kind}", *stamp.values())
    for sid in ids:
        await con.execute(
            "INSERT INTO consolidation.act_source"
            " (act_id, source_id, fingerprint, repo, status, ts, git_hash)"
            " SELECT $1, id, consolidation.fingerprint(frontmatter, body, vault_path, created_at),"
            " frontmatter->>'repo', frontmatter->>'status', created_at, frontmatter->>'git_hash'"
            " FROM public.decisions WHERE id = $2", act, sid)
    await con.execute(
        "INSERT INTO consolidation.act_event (act_id, kind, actor) VALUES ($1, $2, 'test')",
        act, kind)
    return act


class Decisions:
    """The real repository on a test database: what `axon` itself uses to write decisions."""

    def __init__(self, dsn: str) -> None:
        from axon.store.pg_decision_repository import PostgresDecisionRepository

        self.repo = PostgresDecisionRepository(dsn)

    async def get(self, decision_id: str):
        from axon.core.decision import Decision

        pool = await self.repo._ensure_pool()  # noqa: SLF001
        fm = await pool.fetchval("SELECT frontmatter FROM decisions WHERE id = $1", decision_id)
        return Decision(**fm)

    async def add_like(self, like_id: str, **changes) -> str:
        base = await self.get(like_id)
        stored = await self.repo.add_decision(base.model_copy(update={"id": "dec-001", **changes}))
        return stored.id

    async def save(self, decision) -> None:
        await self.repo.save_decision(decision)

    async def close(self) -> None:
        if self.repo._pool is not None:  # noqa: SLF001
            await self.repo._pool.close()  # noqa: SLF001


def run_cli(*argv: str) -> tuple[int, str]:
    """`axon consolidate ...` through typer, in a thread so it may call asyncio.run."""
    return run_axon("consolidate", *argv)


def run_axon(*argv: str) -> tuple[int, str]:
    """`axon ...` through typer, in a thread so it may call asyncio.run."""
    import concurrent.futures

    from typer.testing import CliRunner

    from axon.__main__ import app

    def go():
        result = CliRunner().invoke(app, list(argv))
        return result.exit_code, result.output

    with concurrent.futures.ThreadPoolExecutor(1) as pool:
        return pool.submit(go).result()


async def init_jsonb(con: asyncpg.Connection) -> None:
    import json

    await con.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads,
                             schema="pg_catalog")
