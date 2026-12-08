"""The consolidated view of a partition. No reader of AXON uses it yet (plan: Out of scope).

A merged item holds no text: its summary is the representative's, read from
``public.decisions`` now. An applied act whose source was rewritten, moved to another
partition or deleted after the apply has drifted: it covers nothing, its item is not
shown, and its sources appear as themselves.
"""

from __future__ import annotations

from typing import Any

from axon.consolidation.consolidate import (
    FP_SQL,
    connect,
    gate_identity,
    gate_partition,
    gate_scope,
    set_hash,
)
from axon.consolidation.db import consolidation_transaction
from axon.provenance import read_partition

_APPLIED = (
    "(SELECT kind FROM consolidation.act_event e WHERE e.act_id = a.id"
    " ORDER BY e.id DESC LIMIT 1) = 'applied'"
)


def _union(values: list[list[Any]]) -> list[Any]:
    return sorted({str(v) for vs in values for v in (vs or [])})


async def _state(dsn: str, partition: str) -> tuple[list, list, list[int]]:
    """(the partition's decisions, its applied acts' source rows, drifted act ids).

    Only the process's identity partition is read (Fase 3): its decisions, and its acts.
    An act written before 0013 has no identity partition, so it counts as not applied
    here, and its sources show one by one under the read rule."""
    gate_scope()
    gate_identity()
    gate_partition(partition)
    identity = read_partition()
    con = await connect(dsn)
    try:
        async with consolidation_transaction(con, readonly=True):
            rows = await con.fetch(
                f"SELECT id, frontmatter, created_at, {FP_SQL} AS fp"  # noqa: S608
                " FROM public.decisions WHERE frontmatter->>'repo' = $1"
                " AND identity_partition = $2 ORDER BY id",
                partition, identity)
            sources = await con.fetch(
                "SELECT s.act_id, s.source_id, s.fingerprint, s.ts, s.git_hash,"  # noqa: S608
                " m.id AS merged_id, m.representative_id,"
                " (d.id IS NOT NULL AND d.frontmatter->>'repo' = a.partition"
                "  AND d.identity_partition = a.identity_partition"
                "  AND consolidation.fingerprint(d.frontmatter, d.body, d.vault_path,"
                "  d.created_at) = s.fingerprint) AS same"
                " FROM consolidation.act a"
                " JOIN consolidation.act_source s ON s.act_id = a.id"
                " JOIN consolidation.merged_item m ON m.act_id = a.id"
                " LEFT JOIN public.decisions d ON d.id = s.source_id"
                f" WHERE a.partition = $1 AND a.identity_partition = $2 AND {_APPLIED}"
                " ORDER BY s.act_id, s.ts, s.source_id", partition, identity)
    finally:
        await con.close()
    drifted = sorted({r["act_id"] for r in sources if not r["same"]})
    return rows, [r for r in sources if r["act_id"] not in drifted], drifted


async def view(dsn: str, partition: str) -> list[dict[str, Any]]:
    """The decisions of the partition that no applied act covers, plus one item per
    applied, not drifted act."""
    rows, sources, _ = await _state(dsn, partition)
    by_id = {r["id"]: r for r in rows}
    covered = {r["source_id"] for r in sources}
    items: list[dict[str, Any]] = [
        {"kind": "decision", "id": r["id"], "fingerprint": r["fp"], "partition": partition,
         "summary": r["frontmatter"]["summary"], "status": r["frontmatter"].get("status")}
        for r in rows if r["id"] not in covered
    ]
    acts: dict[int, list] = {}
    for r in sources:
        acts.setdefault(r["act_id"], []).append(r)
    for act_id, members in acts.items():
        ids = [m["source_id"] for m in members]
        fms = [by_id[i]["frontmatter"] for i in ids]
        representative = by_id[members[0]["representative_id"]]["frontmatter"]
        items.append({
            "kind": "merged",
            "id": f"mrg-{members[0]['merged_id']}",
            "act": act_id,
            "fingerprint": set_hash([(m["source_id"], m["fingerprint"]) for m in members]),
            "partition": partition,
            "summary": representative["summary"],
            "files": _union([fm.get("files") for fm in fms]),
            "symbols": _union([fm.get("symbols") for fm in fms]),
            "tags": _union([fm.get("tags") for fm in fms]),
            "linked_decisions": [
                d for d in _union([fm.get("linked_decisions") for fm in fms]) if d not in ids
            ],
            "status": fms[0].get("status"),
            "consolidated_from": [
                {"id": m["source_id"], "fingerprint": m["fingerprint"],
                 "timestamp": m["ts"].isoformat(), "git_hash": m["git_hash"]}
                for m in members
            ],
        })
    return items


async def drifted(dsn: str, partition: str) -> list[int]:
    """Applied acts of the partition whose sources changed, moved or went after the apply."""
    return (await _state(dsn, partition))[2]
