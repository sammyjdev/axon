"""Shared by the consolidation tests: the dump hash, row counts, the way back of 0012."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import asyncpg

from axon.store.pg_migrations import PG_MIGRATIONS_DIR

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
    await con.execute(
        "INSERT INTO public.decisions (id, frontmatter, body, vault_path, created_at)"
        " VALUES ($1, $2::jsonb, $3, NULL, '2026-01-01T00:00:00Z'::timestamptz"
        " + make_interval(mins => $4))",
        f"dec-{n:03d}",
        '{"repo": "%s", "status": "active", "summary": "Texto sintetico %d"}' % (repo, n),
        f"Texto sintetico {n}",
        n,
    )
