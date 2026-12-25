"""Agent memory as decisions (Fase 4, door 5): one memory is one `active` decision of the
project `openbot-<agent>`, in the partition of the process.

- `remember`: store a text as received (up to SUMMARY_MAX_LEN), with no model in the path
  (D6); the same text after `fold` in the same project and partition is stored once.
- `recall`: the decisions of the project that share a word of 3+ characters with the query.
- `forget`: delete one decision of the project and partition; anything else is `not_found`.

Every call runs on the pool of `axon.store.pool`: the statement timeout when set, and one
retry on a new connection when the pooled one is dead.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import asyncpg

from axon.core.decision import SUMMARY_MAX_LEN, Decision
from axon.identity import require_identity
from axon.provenance import marked, read_partition, register_session, require_scope, stamp
from axon.store.pg_decision_repository import _DECISION_ID_LOCK, _next_id
from axon.store.pool import create_pool, run_on

if TYPE_CHECKING:
    from axon.store.opening import Store

PROJECT_PREFIX = "openbot-"
_ID = re.compile(r"^dec-\d{3,}$")
_WORD = re.compile(r"[a-z0-9]+")


def project_of(agent: str) -> str:
    return f"{PROJECT_PREFIX}{agent}"


def fold(text: str) -> str:
    from axon.validity.facts import fold as _fold

    return _fold(text)


def fold_digest(text: str | None) -> str:
    """The `fold_digest` of a body (dec-140): sha256, in hex, of `fold(text).strip()`; no
    body counts as the empty text. The one definition every writer and the lookup use."""
    key = fold(text or "").strip()
    return hashlib.sha256(key.encode("utf-8", "surrogatepass")).hexdigest()


def words(text: str) -> set[str]:
    """The distinct words of 3+ characters of `text`, folded."""
    return {w for w in _WORD.findall(fold(text)) if len(w) >= 3}


@dataclass(frozen=True)
class Memory:
    id: str
    text: str
    created_at: datetime
    origin_agent: str | None
    source_session: str | None = None


class MemoryError(Exception):  # noqa: A001 - the module's own error, never builtins
    """A refusal with a closed code: `empty_text`, `not_found`."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


async def _init_conn(con: asyncpg.Connection) -> None:
    import json

    await con.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads,
                             schema="pg_catalog")


def _memory(row: Any) -> Memory:
    return Memory(
        id=row["id"],
        text=marked(row["body"] or row["frontmatter"].get("summary", ""), row),
        created_at=row["created_at"],
        origin_agent=row["origin_agent"],
        source_session=row["source_session"],
    )


_SELECT = (
    "SELECT id, frontmatter, body, created_at, origin_agent, source_session FROM decisions"
    " WHERE frontmatter->>'repo' = $1 AND identity_partition = $2"
)


#: The rows `remember` compares (dec-140): the same digest, or none yet, in id order. The
#: equality of the folded text is still decided in Python.
_LOOKUP = (
    "SELECT id, body FROM decisions"
    " WHERE frontmatter->>'repo' = $1 AND identity_partition = $2"
    " AND (fold_digest = $3 OR fold_digest IS NULL) ORDER BY id"
)

#: Rows of the same project and partition, with an origin and no digest, that one write
#: fills, in id order (F-06: the `fold_digest IS NULL` in the UPDATE keeps a value another
#: writer set).
_BACKFILL_BATCH = 1000
_BACKFILL_PICK = (
    "SELECT id, body FROM decisions"
    " WHERE frontmatter->>'repo' = $1 AND identity_partition = $2"
    " AND fold_digest IS NULL AND origin_agent IS NOT NULL ORDER BY id LIMIT $3"
)
_BACKFILL_SET = (
    "UPDATE decisions SET fold_digest = $2 WHERE id = $1 AND fold_digest IS NULL"
)


class MemoryRepository:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._pool: asyncpg.Pool | None = None
        self._pool_lock = asyncio.Lock()
        self._open_first: Callable[[], Awaitable[None]] | None = None

    def bind_store(self, store: Store) -> None:
        self._open_first = store.ready

    async def _ensure_pool(self) -> asyncpg.Pool:
        if self._pool is None:
            async with self._pool_lock:
                if self._pool is None:
                    if self._open_first is not None:
                        await self._open_first()
                    self._pool = await create_pool(
                        self._dsn, init=_init_conn, min_size=1, max_size=3)
        return self._pool

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.close()
            self._pool = None

    async def all_of(self, project: str) -> list[Memory]:
        """Every memory of `project` in this partition, oldest first."""
        partition = read_partition()
        pool = await self._ensure_pool()

        async def call(con: asyncpg.Connection) -> list[Memory]:
            rows = await con.fetch(_SELECT + " ORDER BY created_at, id", project, partition)
            return [_memory(r) for r in rows]

        return await run_on(pool, call)

    async def remember(self, project: str, text: str) -> tuple[bool, str]:
        """(stored, id): False with the id of the memory that holds the same folded text."""
        scope = require_scope(project=project)
        require_identity(record=False)
        if not text.strip():
            raise MemoryError("empty_text")
        body = text[:SUMMARY_MAX_LEN]
        pool = await self._ensure_pool()
        return await run_on(pool, lambda con: self._remember_on(con, scope, project, body))

    async def _remember_on(
        self, con: asyncpg.Connection, scope: Any, project: str, body: str
    ) -> tuple[bool, str]:
        """One transaction: the same folded text found, or one decision inserted."""
        require_identity(record=False)
        key = fold(body).strip()
        digest = fold_digest(body)
        async with con.transaction():
            await con.execute("SELECT pg_advisory_xact_lock($1)", _DECISION_ID_LOCK)
            rows = await con.fetch(_LOOKUP, project, scope.partition, digest)
            found = next(
                (row["id"] for row in rows if fold(row["body"] or "").strip() == key), None)
            # up to `_BACKFILL_BATCH` old rows of this project and partition get their digest
            # in this transaction; rows without an origin stay as they are (the guard of
            # 0013 keeps them read-only)
            old = await con.fetch(
                _BACKFILL_PICK, project, scope.partition, _BACKFILL_BATCH)
            if old:
                await con.executemany(
                    _BACKFILL_SET, [(r["id"], fold_digest(r["body"])) for r in old])
            if found is not None:
                return False, found
            await register_session(con, scope)
            now = datetime.now(UTC)
            decision = Decision(
                id=await _next_id(con), timestamp=now, agent="manual", repo=project,
                summary=body, status="active")
            await con.execute(
                "INSERT INTO decisions"
                " (id, frontmatter, body, vault_path, created_at,"
                " identity_partition, origin_agent, origin_session, origin_commit,"
                " source_session, fold_digest)"
                " VALUES ($1, $2, $3, NULL, $4, $5, $6, $7, $8, $9, $10)",
                decision.id, decision.model_dump(mode="json"), body, now,
                *stamp(scope), digest)
            return True, decision.id

    async def forget(self, project: str, memory_id: str) -> None:
        """Delete that one decision of `project` in this partition, or `not_found`."""
        scope = require_scope(project=project)
        require_identity(record=False)
        if not _ID.fullmatch(memory_id or ""):
            raise MemoryError("not_found")
        pool = await self._ensure_pool()
        status = await run_on(
            pool, lambda con: self._forget_on(con, project, memory_id, scope.partition))
        if status != "DELETE 1":
            raise MemoryError("not_found")

    async def _forget_on(
        self, con: asyncpg.Connection, project: str, memory_id: str, partition: str
    ) -> str:
        require_identity(record=False)
        return await con.execute(
            "DELETE FROM decisions WHERE id = $1 AND frontmatter->>'repo' = $2"
            " AND identity_partition = $3",
            memory_id, project, partition)


    # --- import, export and R11 (Fase 4, S5, crit 23-25) -----------------------------

    async def import_item(
        self, project: str, source_id: str, text: str, created_at: datetime | None
    ) -> tuple[bool, str]:
        """One OpenBot memory as one decision of `project`, origin `import-openbot`:
        (False, id) when that source id was imported already (a second run imports 0)."""
        scope = require_scope(project=project)
        require_identity(record=False)
        if scope.agent != IMPORT_ORIGIN:
            raise MemoryError("wrong_origin")
        if not text.strip():
            raise MemoryError("empty_text")
        source = f"{SOURCE_PREFIX}{source_id}"
        pool = await self._ensure_pool()
        return await run_on(pool, lambda con: self._import_on(
            con, scope, project, source, text, created_at or datetime.now(UTC)))

    async def _import_on(
        self, con: asyncpg.Connection, scope: Any, project: str, source: str, text: str,
        created_at: datetime,
    ) -> tuple[bool, str]:
        require_identity(record=False)
        async with con.transaction():
            await con.execute("SELECT pg_advisory_xact_lock($1)", _DECISION_ID_LOCK)
            known = await con.fetchval(
                "SELECT id FROM decisions WHERE frontmatter->>'repo' = $1"
                " AND identity_partition = $2 AND source_session = $3 ORDER BY id LIMIT 1",
                project, scope.partition, source)
            if known is not None:
                return False, known
            await register_session(con, scope)
            decision = Decision(
                id=await _next_id(con), timestamp=created_at, agent="manual", repo=project,
                summary=text[:SUMMARY_MAX_LEN], status="active")
            await con.execute(
                "INSERT INTO decisions"
                " (id, frontmatter, body, vault_path, created_at,"
                " identity_partition, origin_agent, origin_session, origin_commit,"
                " source_session, fold_digest)"
                " VALUES ($1, $2, $3, NULL, $4, $5, $6, $7, $8, $9, $10)",
                decision.id, decision.model_dump(mode="json"), text, created_at,
                *stamp(scope, source_session=source), fold_digest(text))
            return True, decision.id

    async def written_since(
        self, project: str, origin: str, since: datetime
    ) -> list[tuple[str, str, datetime]]:
        """(id, literal text, created_at) of the decisions of `project` in this partition
        written by `origin` at or after `since`, oldest first (crit 24)."""
        partition = read_partition()
        pool = await self._ensure_pool()

        async def call(con: asyncpg.Connection) -> list[tuple[str, str, datetime]]:
            rows = await con.fetch(
                "SELECT id, body, frontmatter, created_at FROM decisions"
                " WHERE frontmatter->>'repo' = $1 AND identity_partition = $2"
                " AND origin_agent = $3 AND created_at >= $4 ORDER BY created_at, id",
                project, partition, origin, since)
            return [(r["id"], r["body"] or r["frontmatter"].get("summary", ""),
                     r["created_at"]) for r in rows]

        return await run_on(pool, call)

    async def projects_like(self, prefix: str) -> list[str]:
        """The projects of this partition whose name starts with `prefix`."""
        partition = read_partition()
        pool = await self._ensure_pool()

        async def call(con: asyncpg.Connection) -> list[str]:
            rows = await con.fetch(
                "SELECT DISTINCT frontmatter->>'repo' AS repo FROM decisions"
                " WHERE identity_partition = $1 AND starts_with(frontmatter->>'repo', $2)"
                " ORDER BY 1", partition, prefix)
            return [r["repo"] for r in rows]

        return await run_on(pool, call)


#: The origin of an import from OpenBot (crit 23): the only agent that may run it.
IMPORT_ORIGIN = "import-openbot"
SOURCE_PREFIX = "openbot-memory:"


def r11_counts(project: str, partition: str, memories: list[Memory]) -> dict[str, Any]:
    """Numbers only (crit 25): decisions and dated-status ones, in total, per origin agent
    and per UTC creation date."""
    from axon.openbot.rules import is_dated_status

    def bucket() -> dict[str, int]:
        return {"decisions": 0, "dated_status": 0}

    total = bucket()
    by_origin: dict[str, dict[str, int]] = {}
    by_day: dict[str, dict[str, int]] = {}
    for m in memories:
        dated = int(is_dated_status(m.text))
        day = m.created_at.astimezone(UTC).date().isoformat()
        for counts in (total, by_origin.setdefault(m.origin_agent or "unknown", bucket()),
                       by_day.setdefault(day, bucket())):
            counts["decisions"] += 1
            counts["dated_status"] += dated
    return {
        "project": project, "partition": partition, **total,
        "by_origin": dict(sorted(by_origin.items())), "by_day": dict(sorted(by_day.items())),
    }


def rank(memories: list[Memory], query: str, limit: int) -> list[Memory]:
    """The memories that share a word of 3+ characters with `query`: more distinct query
    words first, then newer, then id. Pure."""
    wanted = words(query)
    scored = []
    for m in memories:
        shared = len(wanted & words(m.text))
        if shared:
            scored.append((shared, m))
    scored.sort(key=lambda pair: (-pair[0], -pair[1].created_at.timestamp(), pair[1].id))
    return [m for _, m in scored[:limit]]


def owner_of(project: str) -> str:
    """The agent that owns the memories of `project`: its name without `openbot-`."""
    return project.removeprefix(PROJECT_PREFIX)


def recall_lines(
    memories: list[Memory], by_project: Mapping[str, list[Memory]], now: datetime
) -> list[str]:
    """`- <id> (<YYYY-MM-DD>): [owner: <agent>] <text>` per memory, in the order given, with
    the I-01 label before the text when the flag is on. `by_project` holds every memory
    read, per project; a memory's owner is its project's agent, whatever its origin, and
    its label is computed only from the memories of its own project. The text is put on
    one line, so a line break in it cannot forge a line with another owner."""
    from axon.config.runtime import recall_validity_labels
    from axon.recall import validity_labels

    project_by_id = {m.id: p for p, items in by_project.items() for m in items}
    labels: dict[str, str] = {}
    if recall_validity_labels() and memories:
        for project in dict.fromkeys(project_by_id[m.id] for m in memories):
            decisions = [
                Decision(id=m.id, timestamp=m.created_at, agent="manual", repo=project,
                         summary=m.text[:SUMMARY_MAX_LEN], status="active")
                for m in by_project[project]
            ]
            labels.update(validity_labels.decision_labels(decisions, project, now))

    return [
        f"- {m.id} ({m.created_at.astimezone(UTC).date().isoformat()}):"
        f" [owner: {owner_of(project_by_id[m.id])}]"
        f" {_one_line(validity_labels.with_label(m.text, labels.get(m.id)))}"
        for m in memories
    ]


def _one_line(text: str) -> str:
    """`text` on one line: every line break `str.splitlines` knows (`\\n`, `\\r`, `\\u2028`,
    ...) becomes a space, so a stored text can never forge another recall line."""
    return " ".join(text.splitlines())
