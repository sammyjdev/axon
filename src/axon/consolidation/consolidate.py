"""Propose, approve, apply and undo consolidation acts (I-03). No LLM: the decider is the
rule ``exact-dup-v1`` or a person.

Every transaction is a consolidation transaction (``db.consolidation_transaction``), so
Postgres refuses any write to ``public.decisions`` in it. The state of an act is its last
event; nothing in ``consolidation`` is ever updated or deleted.
"""

from __future__ import annotations

import hashlib
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import asyncpg

from axon.consolidation.db import consolidation_transaction, init_connection
from axon.identity import IdentityMissingError, require_identity, resolve_gates
from axon.provenance import ScopeRefused, read_partition, require_scope

RULE = "rule:exact-dup-v1"
FP_SQL = "consolidation.fingerprint(frontmatter, body, vault_path, created_at)"
#: The fields whose difference sends a group of equal texts to a person.
META_FIELDS = ("files", "symbols", "tags", "linked_decisions", "agent", "judged",
               "validation_score")
_LAST_KIND = (
    "(SELECT kind FROM consolidation.act_event e WHERE e.act_id = {act}"
    " ORDER BY e.id DESC LIMIT 1)"
)


class Refusal(Exception):  # noqa: N818
    """A refusal with a code. The CLI exits 2."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Group:
    key: str
    ids: list[str]
    needs_person: bool


@dataclass(frozen=True)
class ProposeResult:
    partition: str
    unchanged: bool
    approved: int = 0
    proposed: int = 0
    watermark: str = ""


def normalize_text(text: str) -> str:
    """NFC, casefold, collapsed whitespace."""
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def _meta(item: dict[str, Any]) -> tuple:
    return (
        frozenset(map(str, item.get("files") or [])),
        frozenset(item.get("symbols") or []),
        frozenset(item.get("tags") or []),
        frozenset(item.get("linked_decisions") or []),
        item.get("agent"),
        bool(item.get("judged", False)),
        float(item.get("validation_score", 0.0) or 0.0),
    )


def plan_groups(items: list[dict[str, Any]]) -> list[Group]:
    """Groups of equal normalized text (rule exact-dup-v1). A group that mixes statuses or
    has a superseded or deprecated member is no group; one whose metadata differ waits
    for a person."""
    buckets: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        buckets.setdefault(normalize_text(item["summary"]), []).append(item)
    groups = []
    for key in sorted(buckets):
        members = buckets[key]
        if len(members) < 2:
            continue
        statuses = {m["status"] for m in members}
        if len(statuses) != 1 or not statuses <= {"active", "draft"}:
            continue
        metas = {_meta(m) for m in members}
        groups.append(Group(key, sorted(m["id"] for m in members), len(metas) > 1))
    return groups


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def set_hash(rows: list[tuple[str, str]]) -> str:
    """The hash of a set of (id, fingerprint): the watermark of a partition, or the key
    of an act's sources."""
    return _sha("\n".join(f"{i}:{fp}" for i, fp in sorted(rows)))


def gate_scope() -> None:
    """The process's partition and declared origin (Fase 3), before the identity."""
    try:
        require_scope()
    except ScopeRefused as refusal:
        raise Refusal(refusal.code) from None


def gate_identity() -> None:
    try:
        require_identity(record=False)
    except IdentityMissingError:
        raise Refusal("identity_missing") from None


def gate_partition(partition: str) -> None:
    """A work project, or work projects that are not configured, is refused."""
    names = resolve_gates().work_projects
    if names is None or partition.strip().lower() in names:
        raise Refusal("restricted_partition")


async def connect(dsn: str) -> asyncpg.Connection:
    """Open the store as AXON does (refuse a newer schema, apply 0012), then connect."""
    from axon.store.pg_migrations import open_database

    await open_database(dsn, migrate=True)
    con = await asyncpg.connect(dsn)
    try:
        await init_connection(con)
    except BaseException:
        await con.close()
        raise
    return con


async def _lock(con: asyncpg.Connection, partition: str) -> None:
    await con.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
        f"axon-consolidation:{partition}",
    )


async def last_kind(con: asyncpg.Connection, act_id: int) -> str | None:
    return await con.fetchval(f"SELECT {_LAST_KIND.format(act='$1')}", act_id)


async def _act(con: asyncpg.Connection, act_id: int) -> asyncpg.Record:
    """The act, when it belongs to the process's partition (Fase 3). An act of another
    partition, or one written before 0013 (NULL), is refused with `cross_partition`."""
    act = await con.fetchrow("SELECT * FROM consolidation.act WHERE id = $1", act_id)
    if act is None:
        raise Refusal("unknown_act")
    if act["identity_partition"] != read_partition():
        raise Refusal("cross_partition")
    return act


async def _event(con: asyncpg.Connection, act_id: int, kind: str, actor: str) -> None:
    require_identity(record=False)
    await con.execute(
        "INSERT INTO consolidation.act_event (act_id, kind, actor) VALUES ($1, $2, $3)",
        act_id, kind, actor,
    )


async def propose(dsn: str, partition: str) -> ProposeResult:
    """Group the partition by the rule and write acts, when its watermark changed."""
    if not partition.strip():
        raise Refusal("partition_unknown")
    gate_scope()
    gate_identity()
    gate_partition(partition)
    return await _propose(dsn, partition)


async def _propose(dsn: str, partition: str) -> ProposeResult:
    require_identity(record=False)  # the store backstop (F0.4); gate_identity refused first
    con = await connect(dsn)
    try:
        async with consolidation_transaction(con):
            await _lock(con, partition)
            rows = await con.fetch(
                f"SELECT id, frontmatter, created_at, {FP_SQL} AS fp"  # noqa: S608
                " FROM public.decisions WHERE frontmatter->>'repo' = $1"
                " AND identity_partition = $2 ORDER BY id",
                partition, read_partition(),
            )
            watermark = set_hash([(r["id"], r["fp"]) for r in rows])
            last = await con.fetchval(
                "SELECT watermark FROM consolidation.partition_watermark WHERE partition = $1"
                " ORDER BY id DESC LIMIT 1", partition)
            if last == watermark:
                return ProposeResult(partition, True, watermark=watermark)
            by_id = {r["id"]: r for r in rows}
            items = [{"id": r["id"], **r["frontmatter"]} for r in rows]
            known = {
                r["source_set_hash"] for r in await con.fetch(
                    "SELECT source_set_hash FROM consolidation.act WHERE partition = $1"
                    " AND identity_partition = $2",
                    partition, read_partition())
            }
            approved = proposed = 0
            for group in plan_groups(items):
                members = [(i, by_id[i]["fp"]) for i in group.ids]
                key = set_hash(members)
                if key in known:
                    continue
                known.add(key)
                act_id = await con.fetchval(
                    "INSERT INTO consolidation.act (partition, decider, group_key,"
                    " source_set_hash, watermark, identity_partition)"
                    " VALUES ($1, $2, $3, $4, $5, $6) RETURNING id",
                    partition, RULE, group.key, key, watermark, require_scope().partition)
                await con.executemany(
                    "INSERT INTO consolidation.act_source"
                    " (act_id, source_id, fingerprint, repo, status, ts, git_hash)"
                    " VALUES ($1, $2, $3, $4, $5, $6, $7)",
                    [
                        (act_id, i, fp, by_id[i]["frontmatter"]["repo"],
                         by_id[i]["frontmatter"]["status"], by_id[i]["created_at"],
                         by_id[i]["frontmatter"].get("git_hash"))
                        for i, fp in members
                    ],
                )
                await _event(con, act_id, "proposed" if group.needs_person else "approved", RULE)
                if group.needs_person:
                    proposed += 1
                else:
                    approved += 1
            await con.execute(
                "INSERT INTO consolidation.partition_watermark (partition, watermark)"
                " VALUES ($1, $2)", partition, watermark)
            return ProposeResult(partition, False, approved, proposed, watermark)
    finally:
        await con.close()


async def approve(dsn: str, act_id: int, by: str) -> None:
    """A person marks a ``proposed`` act as safe; the event records the name and time."""
    if not by.strip():
        raise Refusal("name_missing")
    gate_scope()
    gate_identity()
    con = await connect(dsn)
    try:
        async with consolidation_transaction(con):
            act = await _act(con, act_id)
            gate_partition(act["partition"])
            await _lock(con, act["partition"])
            if await last_kind(con, act_id) != "proposed":
                raise Refusal("not_proposed")
            await _event(con, act_id, "approved", by.strip())
    finally:
        await con.close()


def _refusal_code(act: asyncpg.Record, recorded: list, current: dict) -> str | None:
    """The first reason this act must not be applied, or None."""
    partition = act["partition"]
    live = [current[r["source_id"]] for r in recorded if r["source_id"] in current]
    # a source moved to, or adopted into, another identity partition than the act's
    if any(row["identity_partition"] != act["identity_partition"] for row in live):
        return "cross_partition"
    repos = [r["frontmatter"].get("repo") or "" for r in live]
    if not partition or any(not repo for repo in repos):
        return "partition_unknown"
    if any(repo != partition for repo in repos):
        return "cross_partition"
    for r in recorded:
        row = current.get(r["source_id"])
        if row is None or row["fp"] != r["fingerprint"]:
            return "stale"
        if row["frontmatter"].get("status") != r["status"]:
            return "stale"
    if len({r["frontmatter"].get("status") for r in live}) != 1:
        return "status_mixed"
    return None


def representative(sources: list[asyncpg.Record]) -> asyncpg.Record:
    """The newest source by ``created_at``, then ``id``."""
    return max(sources, key=lambda r: (r["created_at"], r["id"]))


async def apply(
    dsn: str,
    act_id: int,
    *,
    _after_merged_item: Callable[[asyncpg.Connection], Awaitable[None]] | None = None,
) -> int:
    """Write the merged item (ids only) and the event ``applied`` in one transaction.
    Returns the merged item id."""
    gate_scope()
    gate_identity()
    return await _apply(dsn, act_id, _after_merged_item)


async def _apply(
    dsn: str,
    act_id: int,
    _after_merged_item: Callable[[asyncpg.Connection], Awaitable[None]] | None,
) -> int:
    require_identity(record=False)  # the store backstop (F0.4); gate_identity refused first
    con = await connect(dsn)
    refusal: str | None = None
    merged_id = 0
    try:
        async with consolidation_transaction(con):
            act = await _act(con, act_id)
            gate_partition(act["partition"])
            await _lock(con, act["partition"])
            state = await last_kind(con, act_id)
            if state == "applied":
                raise Refusal("already_applied")
            if state != "approved":
                raise Refusal("not_approved")
            recorded = await con.fetch(
                "SELECT * FROM consolidation.act_source WHERE act_id = $1 ORDER BY source_id",
                act_id)
            ids = [r["source_id"] for r in recorded]
            rows = await con.fetch(
                f"SELECT id, frontmatter, created_at, identity_partition, {FP_SQL} AS fp"  # noqa: S608
                " FROM public.decisions WHERE id = ANY($1)", ids)
            current = {r["id"]: r for r in rows}
            refusal = _refusal_code(act, recorded, current)
            if refusal is None and await con.fetchval(
                "SELECT 1 FROM consolidation.act_source s WHERE s.source_id = ANY($1)"  # noqa: S608
                f" AND s.act_id <> $2 AND {_LAST_KIND.format(act='s.act_id')} = 'applied'"
                " LIMIT 1", ids, act_id):
                refusal = "source_already_consolidated"
            if refusal is not None:
                await _event(con, act_id, f"refused:{refusal}", "apply")
            else:
                merged_id = await con.fetchval(
                    "INSERT INTO consolidation.merged_item (act_id, partition, representative_id)"
                    " VALUES ($1, $2, $3) RETURNING id",
                    act_id, act["partition"], representative(rows)["id"])
                if _after_merged_item is not None:
                    await _after_merged_item(con)
                await _event(con, act_id, "applied", "apply")
    finally:
        await con.close()
    if refusal is not None:
        raise Refusal(refusal)
    return merged_id


async def undo(dsn: str, act_id: int, by: str) -> None:
    """Write the event ``undone``. Nothing is erased."""
    if not by.strip():
        raise Refusal("name_missing")
    gate_scope()
    gate_identity()
    con = await connect(dsn)
    try:
        async with consolidation_transaction(con):
            act = await _act(con, act_id)
            gate_partition(act["partition"])
            await _lock(con, act["partition"])
            state = await last_kind(con, act_id)
            if state == "undone":
                raise Refusal("already_undone")
            if state != "applied":
                raise Refusal("not_applied")
            await _event(con, act_id, "undone", by.strip())
    finally:
        await con.close()
