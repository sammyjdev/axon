"""One step of `benchmarks.remember`, run inside the tree it measures.

`python -B worker.py <tree> <step> <json-args>`: `<tree>/src` goes first on `sys.path`, so
`axon` is that tree's. Steps (each prints one JSON object on its last stdout line):

- `load`: N rows of one project and partition, by SQL, stamped as the tool stamps them;
- `round`: reset to exactly N rows, then `writes` calls of the real `axon_remember`, each
  split into L (read and fold), M (`_next_id`), R (lock, INSERT, commit) and `outros`;
- `explain`: `EXPLAIN (ANALYZE, BUFFERS)` of the read and of `_next_id` captured in a write;
- `fill`: the time of each write while rows without `fold_digest` remain, then `writes` more.

Only stdlib, asyncpg and the tree's own `axon`. Texts are pseudo-words made from a seed.
"""

from __future__ import annotations

import asyncio
import json
import random
import re
import statistics
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

PARTITION = "personal"
_LETTERS = "abcdefghijlmnoprstuvçãéíóú"
_DONE = re.compile(r"^remembered (dec-\d+)$")


def vocabulary(seed: str, size: int = 4000) -> list[str]:
    r = random.Random(f"{seed}:words")  # noqa: S311 (seeded test data)
    return ["".join(r.choice(_LETTERS) for _ in range(r.randint(2, 10))) for _ in range(size)]


def text(seed: str, tag: str, words: list[str]) -> str:
    """A text of 12 to 30 pseudo-words, at most 250 characters, the same for a seed and tag."""
    r = random.Random(f"{seed}:{tag}")  # noqa: S311 (seeded test data)
    return " ".join(r.choice(words) for _ in range(r.randint(12, 30)))[:250]


class _Parts:
    """The time of the current write, per part, in seconds."""

    def __init__(self) -> None:
        self.active = False
        self.in_next = False
        self.reset()

    def reset(self) -> None:
        self.L = self.M = self.R = 0.0
        self.captured: dict[str, tuple[str, str, tuple]] = {}


PARTS = _Parts()


def _kind_of_read(sql: str) -> str | None:
    return "L" if "FROM decisions" in sql else None


def _kind_of_write(sql: str) -> str | None:
    s = sql.lstrip()
    if "pg_advisory_xact_lock" in s or s.startswith("INSERT INTO decisions"):
        return "R"
    if s.startswith("UPDATE decisions"):
        return "L"
    return None


class _Tx:
    def __init__(self, tx: Any) -> None:
        self._tx = tx

    async def __aenter__(self) -> Any:
        t = time.perf_counter()
        try:
            return await self._tx.__aenter__()
        finally:
            PARTS.R += time.perf_counter() - t

    async def __aexit__(self, *exc: Any) -> Any:
        t = time.perf_counter()
        try:
            return await self._tx.__aexit__(*exc)
        finally:
            PARTS.R += time.perf_counter() - t


class _Timed:
    """The connection `_remember_on` gets: the same calls, each one timed into its part."""

    def __init__(self, con: Any) -> None:
        self._con = con

    def __getattr__(self, name: str) -> Any:
        return getattr(self._con, name)

    def transaction(self, *a: Any, **k: Any) -> _Tx:
        return _Tx(self._con.transaction(*a, **k))

    async def _timed(self, method: str, kind: str | None, sql: str, *args: Any) -> Any:
        if PARTS.in_next:
            PARTS.captured.setdefault("M", (method, sql, args))
            return await getattr(self._con, method)(sql, *args)
        if kind == "L" and method != "execute" and method != "executemany":
            PARTS.captured.setdefault("L", (method, sql, args))
        t = time.perf_counter()
        try:
            return await getattr(self._con, method)(sql, *args)
        finally:
            if kind is not None:
                setattr(PARTS, kind, getattr(PARTS, kind) + time.perf_counter() - t)

    async def fetch(self, sql: str, *args: Any, **k: Any) -> Any:
        return await self._timed("fetch", _kind_of_read(sql), sql, *args)

    async def fetchrow(self, sql: str, *args: Any, **k: Any) -> Any:
        return await self._timed("fetchrow", _kind_of_read(sql), sql, *args)

    async def fetchval(self, sql: str, *args: Any, **k: Any) -> Any:
        return await self._timed("fetchval", _kind_of_read(sql), sql, *args)

    async def execute(self, sql: str, *args: Any, **k: Any) -> Any:
        return await self._timed("execute", _kind_of_write(sql), sql, *args)

    async def executemany(self, sql: str, args: Any, **k: Any) -> Any:
        return await self._timed("executemany", _kind_of_write(sql), sql, args)


def instrument() -> None:
    """Wrap `_remember_on`, `fold` and `_next_id` of `axon.store.memory` with timers."""
    from axon.store import memory

    remember_on = memory.MemoryRepository._remember_on
    fold = memory.fold
    next_id = memory._next_id

    async def timed_remember_on(self: Any, con: Any, *a: Any, **k: Any) -> Any:
        PARTS.active = True
        try:
            return await remember_on(self, _Timed(con), *a, **k)
        finally:
            PARTS.active = False

    def timed_fold(value: str) -> str:
        if not PARTS.active:
            return fold(value)
        t = time.perf_counter()
        try:
            return fold(value)
        finally:
            PARTS.L += time.perf_counter() - t

    async def timed_next_id(con: Any) -> str:
        PARTS.in_next = True
        t = time.perf_counter()
        try:
            return await next_id(con)
        finally:
            PARTS.M += time.perf_counter() - t
            PARTS.in_next = False

    memory.MemoryRepository._remember_on = timed_remember_on
    memory.fold = timed_fold
    memory._next_id = timed_next_id


async def _connect(dsn: str) -> Any:
    import asyncpg

    con = await asyncpg.connect(dsn)
    await con.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads,
                             schema="pg_catalog")
    return con


def _digest_of() -> Any:
    """The tree's `fold_digest`, or None when the tree has none."""
    from axon.store import memory

    return getattr(memory, "fold_digest", None)


async def load(dsn: str, n: int, seed: str, *, digest: bool = True) -> dict[str, Any]:
    """N rows `dec-001`.. of this agent's project by SQL, with the columns and frontmatter
    `_remember_on` writes, `fold_digest` too when the tree has it and `digest` is set."""
    from axon.core.decision import Decision
    from axon.provenance import register_session, require_scope, stamp
    from axon.store.memory import project_of

    scope = require_scope()
    project = project_of(scope.agent)
    require_scope(project=project)
    words = vocabulary(seed)
    digest_of = _digest_of() if digest else None
    base = datetime(2026, 1, 1, tzinfo=UTC)
    rows = []
    for k in range(1, n + 1):
        body = text(seed, f"base:{k}", words)
        now = base + timedelta(seconds=k)
        decision = Decision(id=f"dec-{k:03d}", timestamp=now, agent="manual", repo=project,
                            summary=body, status="active")
        row = (decision.id, decision.model_dump(mode="json"), body, now, *stamp(scope))
        rows.append(row + ((digest_of(body),) if digest_of else ()))
    con = await _connect(dsn)
    try:
        async with con.transaction():
            await register_session(con, scope)
            columns = ("id, frontmatter, body, vault_path, created_at, identity_partition,"
                       " origin_agent, origin_session, origin_commit, source_session")
            values = "$1, $2, $3, NULL, $4, $5, $6, $7, $8, $9"
            if digest_of:
                columns, values = columns + ", fold_digest", values + ", $10"
            await con.executemany(
                f"INSERT INTO decisions ({columns}) VALUES ({values})", rows)  # noqa: S608
        count = await con.fetchval("SELECT count(*) FROM decisions")
    finally:
        await con.close()
    return {"project": project, "rows": count, "digest": bool(digest_of)}


async def _reset(dsn: str, project: str, n: int) -> int:
    """Delete every row of `project` numbered above N; returns the rows left."""
    con = await _connect(dsn)
    try:
        await con.execute(
            "DELETE FROM decisions WHERE frontmatter->>'repo' = $1 AND id ~ '^dec-[0-9]+$'"
            " AND CAST(SUBSTRING(id FROM 5) AS bigint) > $2", project, n)
        return await con.fetchval(
            "SELECT count(*) FROM decisions WHERE frontmatter->>'repo' = $1", project)
    finally:
        await con.close()


async def _writes(project: str, texts: list[str]) -> list[dict[str, float]]:
    from axon.mcp import memory_tools

    out = []
    for body in texts:
        PARTS.reset()
        t = time.perf_counter()
        answer = await memory_tools.axon_remember(body)
        total = time.perf_counter() - t
        if not _DONE.fullmatch(answer):
            raise SystemExit(f"unexpected answer: {answer.split(' ')[0]}")
        ms = {k: getattr(PARTS, k) * 1000 for k in ("L", "M", "R")}
        ms["total"] = total * 1000
        ms["outros"] = ms["total"] - ms["L"] - ms["M"] - ms["R"]
        out.append({k: round(v, 4) for k, v in ms.items()})
    return out


async def round_(dsn: str, n: int, seed: str, tag: str, writes: int) -> dict[str, Any]:
    from axon.provenance import require_scope
    from axon.store import close_process_store, open_process_store
    from axon.store.memory import project_of

    project = project_of(require_scope().agent)
    left = await _reset(dsn, project, n)
    if left != n:
        raise SystemExit(f"round starts at {left} rows, not {n}")
    words = vocabulary(seed)
    texts = [text(seed, f"{tag}:{i}", words) for i in range(writes)]
    instrument()
    await open_process_store()
    try:
        timings = await _writes(project, texts)
    finally:
        await close_process_store()
    captured = {k: [v[0], v[1]] for k, v in PARTS.captured.items()}
    await _reset(dsn, project, n)
    return {"rows": n, "tag": tag, "writes": timings, "sql": captured}


async def explain(dsn: str, n: int, seed: str) -> dict[str, Any]:
    """One write to capture the SQL of the read (L) and of `_next_id` (M), the reset to N
    rows, then `EXPLAIN (ANALYZE, BUFFERS)` of each with the same arguments."""
    from axon.provenance import require_scope
    from axon.store import close_process_store, open_process_store
    from axon.store.memory import project_of

    project = project_of(require_scope().agent)
    words = vocabulary(seed)
    instrument()
    await open_process_store()
    try:
        await _writes(project, [text(seed, "explain", words)])
    finally:
        await close_process_store()
    captured = dict(PARTS.captured)
    await _reset(dsn, project, n)
    con = await _connect(dsn)
    plans = {}
    try:
        for part in ("L", "M"):
            _, sql, args = captured[part]
            rows = await con.fetch(f"EXPLAIN (ANALYZE, BUFFERS) {sql}", *args)
            plans[part] = {"sql": sql, "plan": [r[0] for r in rows]}
    finally:
        await con.close()
    return {"rows": n, "plans": plans}


async def fill(dsn: str, n: int, seed: str, writes: int) -> dict[str, Any]:
    """With N rows loaded without `fold_digest`: the time of each write until none is left
    empty, then `writes` more. No manual ANALYZE."""
    from axon.provenance import require_scope
    from axon.store import close_process_store, open_process_store
    from axon.store.memory import project_of

    project = project_of(require_scope().agent)
    words = vocabulary(seed)
    con = await _connect(dsn)

    async def empty() -> int:
        return await con.fetchval(
            "SELECT count(*) FROM decisions WHERE frontmatter->>'repo' = $1"
            " AND fold_digest IS NULL", project)

    filling: list[dict[str, Any]] = []
    instrument()
    await open_process_store()
    try:
        i = 0
        while await empty() and i < 1000:
            [t] = await _writes(project, [text(seed, f"fill:{i}", words)])
            filling.append({**t, "empty_after": await empty()})
            i += 1
        after = await _writes(project, [text(seed, f"after:{k}", words) for k in range(writes)])
    finally:
        await close_process_store()
        await con.close()
    totals = [w["total"] for w in after]
    return {"rows": n, "filling": filling, "after": after,
            "after_median_ms": statistics.median(totals) if totals else None}


def main(argv: list[str]) -> None:
    tree, step, raw = Path(argv[0]).resolve(), argv[1], json.loads(argv[2])
    sys.path.insert(0, str(tree / "src"))
    import axon

    where = Path(axon.__file__).resolve()
    if tree / "src" not in where.parents:
        raise SystemExit(f"axon is not the tree's: {where}")
    dsn = raw.pop("dsn")
    if step == "load":
        result = asyncio.run(load(dsn, raw["n"], raw["seed"], digest=raw.get("digest", True)))
    elif step == "round":
        result = asyncio.run(round_(dsn, raw["n"], raw["seed"], raw["tag"], raw["writes"]))
    elif step == "explain":
        result = asyncio.run(explain(dsn, raw["n"], raw["seed"]))
    elif step == "fill":
        result = asyncio.run(fill(dsn, raw["n"], raw["seed"], raw["writes"]))
    else:
        raise SystemExit(f"unknown step {step}")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
