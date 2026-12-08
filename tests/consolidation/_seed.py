"""1,200 fictional decisions written by `add_decision` (criterion 9), and the case manifest."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

from axon.core.decision import Decision
from axon.store.pg_decision_repository import PostgresDecisionRepository

DEMO = ("demo-a", "demo-b")
WORK = "work-sintetico"
PER_PARTITION = 400
SHARED_TEXTS = [f"Texto compartilhado sintetico {n}: manter a convencao comum" for n in range(1, 6)]
BASE_TS = datetime(2026, 1, 1, tzinfo=UTC)


class _Builder:
    def __init__(self, repo: PostgresDecisionRepository, partition: str, counter: list[int]):
        self.repo, self.partition, self.counter = repo, partition, counter
        self.cases: dict[str, list[list[str]]] = {}
        self.total = 0

    async def add(self, summary: str, files: list[str], symbols: list[str], status: str) -> str:
        self.counter[0] += 1
        n = self.counter[0]
        stored = await self.repo.add_decision(Decision(
            id="dec-001",
            timestamp=BASE_TS + timedelta(minutes=n),
            agent="manual",
            repo=self.partition,
            files=[Path(f) for f in files],
            symbols=symbols,
            summary=summary,
            git_hash=hashlib.sha1(f"synthetic-{n}".encode()).hexdigest(),  # noqa: S324
            status=status,  # type: ignore[arg-type]
            tags=["synthetic"],
        ))
        self.total += 1
        return stored.id

    async def group(self, case: str, members: list[tuple[str, list[str], list[str], str]]):
        ids = [await self.add(*m) for m in members]
        self.cases.setdefault(case, []).append(ids)


def _meta(part: str, k: int) -> tuple[list[str], list[str]]:
    return [f"src/{part}/mod{k}.py"], [f"{part}.mod{k}.run"]


async def _demo(repo: PostgresDecisionRepository, part: str, counter: list[int]) -> dict:
    b = _Builder(repo, part, counter)
    for k in range(30):  # exact duplicates: 20 pairs and 10 triples, all active or all draft
        status = "active" if k % 2 == 0 else "draft"
        files, symbols = _meta(part, k)
        text = f"Usar fila zeta para o job {part} {k:03d}"
        variants = [text, text.upper() if k % 3 == 0 else text.replace(" ", "  "), text]
        size = 3 if k >= 20 else 2
        await b.group("exact", [(variants[i], files, symbols, status) for i in range(size)])
    for k in range(10):  # same text, other files or symbols
        files, symbols = _meta(part, 100 + k)
        text = f"Registrar auditoria no modulo {part} {k:03d}"
        other = ((files + [f"src/{part}/extra{k}.py"], symbols) if k % 2 == 0
                 else (files, symbols + [f"{part}.extra{k}"]))
        await b.group("same_text_other_meta",
                      [(text, files, symbols, "active"), (text, *other, "active")])
    for k in range(10):  # contradictory: same file, other text
        files, symbols = _meta(part, 200 + k)
        await b.group("contradictory", [
            (f"Usar cache local no modulo {part} {k:03d}", files, symbols, "active"),
            (f"Nunca usar cache local no modulo {part} {k:03d}", files, symbols, "active"),
        ])
    for k in range(15):  # duplicates with a superseded or deprecated member
        files, symbols = _meta(part, 300 + k)
        text = f"Trocar o formato de log {part} {k:03d}"
        old = "superseded" if k < 8 else "deprecated"
        await b.group("superseded_dups",
                      [(text, files, symbols, old), (text, files, symbols, "active")])
    for k, text in enumerate(SHARED_TEXTS):  # the same text in both demo partitions
        await b.group("shared", [(text, [f"src/shared/s{k}.py"], [f"shared.s{k}"], "active")])
    for k in range(PER_PARTITION - b.total):  # unique filler
        files, symbols = _meta(part, 1000 + k)
        await b.add(f"Decisao unica sintetica {part} {k:03d}", files, symbols,
                    "active" if k % 4 else "draft")
    assert b.total == PER_PARTITION, b.total
    return {**b.cases, "total": b.total}


async def _work(repo: PostgresDecisionRepository, counter: list[int]) -> dict:
    b = _Builder(repo, WORK, counter)
    for k in range(30):  # duplicates here prove that the gate, not missing data, refuses
        files, symbols = _meta(WORK, k)
        text = f"Usar fila zeta para o job {WORK} {k:03d}"
        await b.group("exact", [(text, files, symbols, "active")] * 2)
    for k in range(PER_PARTITION - b.total):
        files, symbols = _meta(WORK, 1000 + k)
        await b.add(f"Decisao unica sintetica {WORK} {k:03d}", files, symbols, "active")
    return {**b.cases, "total": b.total}


async def seed(dsn: str) -> dict:
    """Write the 1,200 decisions into an empty, migrated database; return the manifest."""
    repo = PostgresDecisionRepository(dsn)
    pool = await repo._ensure_pool()  # noqa: SLF001
    try:
        async with pool.acquire() as con:
            assert not await con.fetchval("SELECT count(*) FROM decisions")
        counter = [0]
        partitions = {part: await _demo(repo, part, counter) for part in DEMO}
        partitions[WORK] = await _work(repo, counter)
    finally:
        await pool.close()
    return {"decisions": sum(p["total"] for p in partitions.values()), "partitions": partitions}
