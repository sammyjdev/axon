"""axon-gravacao-lenta, crit 13: the same sequence of operations on two equal databases
with the real schema and the app role, one written by a frozen copy of `_remember_on` and
`_next_id` as they were at 718d087 (read every row, compare after `fold`), the other by
the code of this tree. Every answer, every id and the final rows (less dates, session and
`fold_digest`) must be equal. 500 operations per seed, 3 seeds. Runs in CI."""

from __future__ import annotations

import asyncio
import json
import random
import unicodedata
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytestmark = pytest.mark.pg

from axon import provenance  # noqa: E402
from axon.core.decision import SUMMARY_MAX_LEN, Decision  # noqa: E402
from axon.store import memory as M  # noqa: E402
from axon.store.memory import MemoryError, fold, project_of  # noqa: E402
from axon.store.pg_decision_repository import PostgresDecisionRepository  # noqa: E402
from tests.fase4._roles import invoke, roles_database  # noqa: E402

PROJECTS = (project_of("test-agent"), project_of("outro-agente"))
PARTITIONS = ("personal", "employer")
WORDS = ("café", "ação", "reunião", "às", "nove", "horário", "Brasília", "pão", "maçã",
         "deploy", "revisão", "teste", "banco", "memória", "índice", "número", "fim")
OPS = 500


# --- the frozen copy, 718d087: src/axon/store/memory.py:139-164 and
# --- src/axon/store/pg_decision_repository.py:63-68 ---------------------------------------

_OLD_SELECT = (
    "SELECT id, frontmatter, body, created_at, origin_agent, source_session FROM decisions"
    " WHERE frontmatter->>'repo' = $1 AND identity_partition = $2"
)
_OLD_LOCK = 0x61786F6E64656331


async def _old_next_id(con) -> str:
    value = await con.fetchval(
        "SELECT COALESCE(MAX(CAST(SUBSTRING(id FROM 5) AS INTEGER)), 0)"
        " FROM decisions WHERE id LIKE 'dec-%'"
    )
    return f"dec-{(value or 0) + 1:03d}"


async def _old_remember_on(con, scope: Any, project: str, body: str) -> tuple[bool, str]:
    key = fold(body).strip()
    async with con.transaction():
        await con.execute("SELECT pg_advisory_xact_lock($1)", _OLD_LOCK)
        rows = await con.fetch(_OLD_SELECT + " ORDER BY id", project, scope.partition)
        for row in rows:
            if fold(row["body"] or "").strip() == key:
                return False, row["id"]
        await provenance.register_session(con, scope)
        now = datetime.now(UTC)
        decision = Decision(
            id=await _old_next_id(con), timestamp=now, agent="manual", repo=project,
            summary=body, status="active")
        await con.execute(
            "INSERT INTO decisions"
            " (id, frontmatter, body, vault_path, created_at,"
            " identity_partition, origin_agent, origin_session, origin_commit,"
            " source_session)"
            " VALUES ($1, $2, $3, NULL, $4, $5, $6, $7, $8, $9)",
            decision.id, decision.model_dump(mode="json"), body, now,
            *provenance.stamp(scope))
        return True, decision.id


# --- one side: a connection for remember, the repositories for the other writers ------------

class Side:
    def __init__(self, dsn: str, old: bool) -> None:
        self.dsn, self.old = dsn, old
        self.memory = M.MemoryRepository(dsn)
        self.decisions = PostgresDecisionRepository(dsn)
        self.con: Any = None

    async def open(self) -> None:
        import asyncpg

        self.con = await asyncpg.connect(self.dsn)
        await M._init_conn(self.con)

    async def close(self) -> None:
        await self.con.close()
        await self.memory.close()
        if self.decisions._pool is not None:
            await self.decisions._pool.close()

    async def remember(self, project: str, text: str) -> Any:
        scope = provenance.require_scope(project=project)
        if not text.strip():
            return "empty_text"
        body = text[:SUMMARY_MAX_LEN]
        if self.old:
            return await _old_remember_on(self.con, scope, project, body)
        return await self.memory._remember_on(self.con, scope, project, body)

    async def import_item(self, project: str, source: str, text: str, at: datetime) -> Any:
        try:
            return await self.memory.import_item(project, source, text, at)
        except MemoryError as exc:
            return exc.code

    async def add(self, decision: Decision) -> str:
        return (await self.decisions.add_decision(decision)).id

    async def save(self, decision: Decision) -> str:
        await self.decisions.save_decision(decision)
        return decision.id

    async def delete_largest(self) -> str:
        return await self.con.fetchval(
            "DELETE FROM decisions WHERE id = (SELECT id FROM decisions"
            " WHERE id ~ '^dec-[0-9]+$' AND origin_agent IS NOT NULL"
            " ORDER BY CAST(SUBSTRING(id FROM 5) AS INTEGER) DESC LIMIT 1) RETURNING id")

    async def rows(self) -> list[tuple]:
        out = []
        for r in await self.con.fetch(
                "SELECT id, frontmatter, body, vault_path, identity_partition, origin_agent,"
                " origin_commit, source_session FROM decisions ORDER BY id"):
            fm = {k: v for k, v in r["frontmatter"].items() if k != "timestamp"}
            out.append((r["id"], json.dumps(fm, sort_keys=True), r["body"], r["vault_path"],
                        r["identity_partition"], r["origin_agent"], r["origin_commit"],
                        r["source_session"]))
        return out


# --- the starting database ----------------------------------------------------------------

async def _seed(admin: str, app: str, *, digest_some: bool) -> None:
    """The same rows on both sides: repeats already stored, a NULL body, rows without a
    digest, adopted legacy rows; on the new side some rows carry their digest already."""
    import asyncpg

    con = await asyncpg.connect(app)
    try:
        await M._init_conn(con)
        for partition in PARTITIONS:
            await con.execute(
                "INSERT INTO provenance.process_session"
                " (id, origin_agent, identity_partition, process_kind, started_at)"
                " VALUES ($1, 'seed', $2, 'test', now())", f"seed-{partition}", partition)
        texts = ["Café às nove", "CAFE AS NOVE", "reunião de revisão", None, "pão e maçã",
                 "Reuniao de Revisao", "\u0301", "deploy no fim", "teste do banco"]
        base = datetime(2026, 1, 1, tzinfo=UTC)
        for k, body in enumerate(texts * 2, start=1):
            project = PROJECTS[k % 2]
            partition = PARTITIONS[(k // 3) % 2]
            fm = Decision(id=f"dec-{k:03d}", timestamp=base, agent="manual", repo=project,
                          summary=body or "sem corpo", status="active")
            await con.execute(
                "INSERT INTO decisions (id, frontmatter, body, created_at, identity_partition,"
                " origin_agent, origin_session) VALUES ($1, $2, $3, $4, $5, 'seed', $6)",
                fm.id, fm.model_dump(mode="json"), body, base + timedelta(minutes=k),
                partition, f"seed-{partition}")
        if digest_some:
            for r in await con.fetch("SELECT id, body FROM decisions WHERE id < 'dec-010'"):
                await con.execute("UPDATE decisions SET fold_digest = $1 WHERE id = $2",
                                  M.fold_digest(r["body"]), r["id"])
    finally:
        await con.close()
    con = await asyncpg.connect(admin)
    try:
        await con.execute("ALTER TABLE public.decisions DISABLE TRIGGER provenance_guard")
        for k, body in ((30, "Café às nove"), (31, "legado sem origem"), (32, None)):
            fm = Decision(id=f"dec-{k:03d}", timestamp=base, agent="manual",
                          repo=PROJECTS[0], summary=body or "x", status="active")
            await con.execute(
                "INSERT INTO decisions (id, frontmatter, body, created_at, identity_partition)"
                " VALUES ($1, $2::jsonb, $3, $4, 'personal')",
                fm.id, json.dumps(fm.model_dump(mode="json")), body, base)
    finally:
        await con.execute(
            "ALTER TABLE public.decisions ENABLE ALWAYS TRIGGER provenance_guard")
        await con.close()


# --- the operations -----------------------------------------------------------------------

def _variant(text: str, r: random.Random) -> str:
    """The same text after `fold`: case and accents changed, spaces around."""
    plain = "".join(c for c in unicodedata.normalize("NFD", text)
                    if unicodedata.category(c) != "Mn")
    return r.choice([text.upper(), plain, plain.lower(), f"  {text.title()} "])


def _operations(seed: int) -> list[tuple]:
    r = random.Random(seed)  # noqa: S311 - a seeded test sequence
    said: list[str] = ["Café às nove", "reunião de revisão", "legado sem origem"]
    ops: list[tuple] = []
    for i in range(OPS):
        project = r.choice(PROJECTS)
        partition = r.choice(PARTITIONS)
        kind = r.choices(["new", "repeat", "long", "accents", "empty", "import", "add",
                          "save", "delete"], [30, 30, 8, 3, 2, 7, 7, 8, 5])[0]
        if kind == "new":
            text = " ".join(r.choice(WORDS) for _ in range(r.randint(1, 6)))
            said.append(text)
            ops.append(("remember", partition, project, text))
        elif kind == "repeat":
            ops.append(("remember", partition, project, _variant(r.choice(said), r)))
        elif kind == "long":
            head = r.choice(said).ljust(SUMMARY_MAX_LEN, "z")
            ops.append(("remember", partition, project, head + r.choice(WORDS) * 10))
        elif kind == "accents":
            ops.append(("remember", partition, project, r.choice(["\u0301", "\u0300\u0302"])))
        elif kind == "empty":
            ops.append(("remember", partition, project, r.choice(["", "  \n"])))
        elif kind == "import":
            text = " ".join(r.choice(WORDS) for _ in range(r.randint(60, 90)))
            said.append(text[:SUMMARY_MAX_LEN])
            ops.append(("import", partition, project, f"src-{i % 40}", text))
        elif kind in ("add", "save"):
            text = r.choice([r.choice(said), " ".join(r.sample(WORDS, 3))])
            said.append(text)
            ops.append((kind, partition, project, f"dec-{r.randint(1, 60):03d}", text))
        else:
            ops.append(("delete", partition))
    return ops


async def _apply(side: Side, op: tuple) -> Any:
    kind, partition = op[0], op[1]
    _scope(partition, M.IMPORT_ORIGIN if kind == "import" else "test-agent")
    try:
        if kind == "remember":
            return await side.remember(op[2], op[3])
        if kind == "import":
            return await side.import_item(op[2], op[3], op[4], datetime(2026, 2, 1, tzinfo=UTC))
        if kind in ("add", "save"):
            decision = Decision(id=op[3], timestamp=datetime(2026, 3, 1, tzinfo=UTC),
                                agent="manual", repo=op[2], summary=op[4], status="active")
            return await (side.add(decision) if kind == "add" else side.save(decision))
        return await side.delete_largest()
    except provenance.ScopeRefused as exc:
        return ("refused", exc.code)


_CURRENT: dict[str, tuple[str, str]] = {}


def _scope(partition: str, agent: str) -> None:
    import os

    if _CURRENT.get("now") != (partition, agent):
        os.environ["AXON_PARTITION"] = partition
        os.environ["AXON_AGENT"] = agent
        provenance.reset_for_tests()
        _CURRENT["now"] = (partition, agent)


@pytest.mark.parametrize("seed", [20261224, 7, 1013])
def test_old_and_new_answer_the_same_on_every_operation(seed, monkeypatch):
    monkeypatch.setenv("AXON_MIGRATE_ON_OPEN", "0")
    monkeypatch.setenv("AXON_PARTITION", "personal")
    monkeypatch.setenv("AXON_AGENT", "test-agent")
    _CURRENT.clear()
    with roles_database() as old_db, roles_database() as new_db:
        for made in (old_db, new_db):
            assert invoke(["db", "migrate"], made.env()).exit_code == 0

        async def run() -> None:
            await _seed(old_db.admin, old_db.app, digest_some=False)
            await _seed(new_db.admin, new_db.app, digest_some=True)
            old, new = Side(old_db.app, old=True), Side(new_db.app, old=False)
            await old.open()
            await new.open()
            try:
                assert await old.rows() == await new.rows()
                kinds: dict[str, int] = {}
                for n, op in enumerate(_operations(seed)):
                    a, b = await _apply(old, op), await _apply(new, op)
                    assert a == b, (n, op, a, b)
                    kinds[op[0]] = kinds.get(op[0], 0) + 1
                    if n % 100 == 99:
                        assert await old.rows() == await new.rows(), n
                assert await old.rows() == await new.rows()
                assert set(kinds) == {"remember", "import", "add", "save", "delete"}, kinds
                already = await new.con.fetchval(
                    "SELECT count(*) FROM decisions WHERE fold_digest IS NULL"
                    " AND origin_agent IS NULL")
                assert already >= 1  # the legacy rows stayed as they were
            finally:
                await old.close()
                await new.close()

        asyncio.run(run())
    _CURRENT.clear()
    provenance.reset_for_tests()
