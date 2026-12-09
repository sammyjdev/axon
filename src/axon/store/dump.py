"""`axon db dump` and `axon db verify-restore` (Fase 4, crit 20-21, door 6).

The dump is one REPEATABLE READ transaction kept open until `pg_dump` ends: the snapshot is
exported, the manifest is computed in it, and `pg_dump -Fc --snapshot=<id>` reads the same
data. The manifest holds, per table of `public`, `consolidation` and `provenance`, the row
count and the md5 of the primary keys in order, and per item table the rows per partition.
No text of an item leaves the database: only counts and hashes.

Files are `axon-<UTC>.dump` and `axon-<UTC>.manifest.json`; the manifest is written last,
so a pair is complete when it exists. The 7 newest complete pairs are kept; an older pair is
deleted only after the new one is complete. A failed `pg_dump` deletes its partial file and
keeps every old pair.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import asyncpg

from axon.store import pg_migrations

SCHEMAS = ("public", "consolidation", "provenance")
KEEP = 7
RESTORE_DATABASE = "axon_restore_test"
PARTITION_COLUMN = "identity_partition"
MEMORY_PREFIX = "openbot-"


class DumpFailed(Exception):
    """`pg_dump` failed, or could not run: the partial file is gone, old pairs are kept."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class RestoreRefused(Exception):
    def __init__(self, exit_code: int, message: str) -> None:
        super().__init__(message)
        self.exit_code = exit_code


def _ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


async def _tables(con: asyncpg.Connection) -> list[tuple[str, str]]:
    rows = await con.fetch(
        "SELECT n.nspname, c.relname FROM pg_class c"
        " JOIN pg_namespace n ON n.oid = c.relnamespace"
        " WHERE c.relkind IN ('r', 'p') AND n.nspname = ANY($1::text[])"
        " ORDER BY n.nspname, c.relname", list(SCHEMAS))
    return [(r["nspname"], r["relname"]) for r in rows]


async def _key_columns(con: asyncpg.Connection, qualified: str) -> list[str]:
    rows = await con.fetch(
        "SELECT a.attname FROM pg_index i"
        " JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)"
        " WHERE i.indrelid = $1::regclass AND i.indisprimary"
        " ORDER BY array_position(i.indkey::int2[], a.attnum)", qualified)
    return [r["attname"] for r in rows]


async def _has_partition(con: asyncpg.Connection, schema: str, table: str) -> bool:
    return bool(await con.fetchval(
        "SELECT count(*) FROM information_schema.columns"
        " WHERE table_schema = $1 AND table_name = $2 AND column_name = $3",
        schema, table, PARTITION_COLUMN))


async def compute_manifest(con: asyncpg.Connection) -> dict[str, Any]:
    """Counts and key hashes of every table, and rows per partition of the item tables."""
    tables: dict[str, dict[str, Any]] = {}
    partitions: dict[str, dict[str, int]] = {}
    for schema, table in await _tables(con):
        name = f"{schema}.{table}"
        qualified = f"{_ident(schema)}.{_ident(table)}"
        keys = await _key_columns(con, qualified)
        if keys:
            row = "ROW(" + ", ".join(_ident(k) for k in keys) + ")::text"
            order = ", ".join(_ident(k) for k in keys)
        else:
            row, order = "t::text", "t::text"
        counted = await con.fetchrow(
            f"SELECT count(*) AS n,"  # noqa: S608 - names from the catalog, quoted
            f" md5(coalesce(string_agg({row}, E'\\n' ORDER BY {order}), '')) AS h"
            f" FROM {qualified} t")
        tables[name] = {"rows": counted["n"], "md5": counted["h"]}
        if await _has_partition(con, schema, table):
            rows = await con.fetch(
                f"SELECT coalesce({PARTITION_COLUMN}, '(none)') AS p, count(*) AS n"  # noqa: S608
                f" FROM {qualified} GROUP BY 1 ORDER BY 1")
            partitions[name] = {r["p"]: r["n"] for r in rows}
    return {"tables": tables, "partitions": partitions}


def _stamp(now: datetime) -> str:
    return now.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _libpq(dsn: str) -> tuple[str, dict[str, str]]:
    """The DSN without its password, and the environment that carries it: a password
    never goes on a command line."""
    parts = urlsplit(dsn)
    env: dict[str, str] = {}
    netloc = parts.netloc
    if parts.password is not None:
        env["PGPASSWORD"] = parts.password
        host = netloc.rsplit("@", 1)[1]
        user = parts.username or ""
        netloc = f"{user}@{host}" if user else host
    query = [(k, v) for k, v in parse_qsl(parts.query) if k != "password"]
    for key, value in parse_qsl(parts.query):
        if key == "password":
            env["PGPASSWORD"] = value
    return urlunsplit((parts.scheme, netloc, parts.path, urlencode(query), "")), env


def with_database(dsn: str, name: str) -> str:
    """`dsn` pointed at the database `name`."""
    parts = urlsplit(dsn)
    query = parse_qsl(parts.query)
    if any(k == "dbname" for k, _ in query):
        query = [(k, name if k == "dbname" else v) for k, v in query]
        return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))
    return urlunsplit((parts.scheme, parts.netloc, f"/{name}", parts.query, ""))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def pairs(out: Path) -> list[str]:
    """The stamps of the complete pairs in `out`, newest first."""
    stamps = []
    for manifest in out.glob("axon-*.manifest.json"):
        stamp = manifest.name[len("axon-"):-len(".manifest.json")]
        if (out / f"axon-{stamp}.dump").is_file():
            stamps.append(stamp)
    return sorted(stamps, reverse=True)


def rotate(out: Path, keep: int = KEEP) -> list[str]:
    """Delete the complete pairs past the `keep` newest; the stamps deleted."""
    gone = pairs(out)[keep:]
    for stamp in gone:
        (out / f"axon-{stamp}.manifest.json").unlink(missing_ok=True)
        (out / f"axon-{stamp}.dump").unlink(missing_ok=True)
    return gone


async def _r11(con: asyncpg.Connection) -> dict[str, Any] | None:
    """The R11 counts of the `openbot-*` projects of this process's partition, read in the
    dump's snapshot; None when the process has no partition."""
    from axon.provenance import ScopeRefused, read_partition
    from axon.store.memory import Memory, r11_counts

    try:
        partition = read_partition()
    except ScopeRefused:
        return None
    if await con.fetchval("SELECT to_regclass('public.decisions')") is None:
        return {}
    rows = await con.fetch(
        "SELECT frontmatter->>'repo' AS repo, id, body, frontmatter->>'summary' AS summary,"
        " created_at, origin_agent FROM decisions"
        " WHERE identity_partition = $1 AND starts_with(frontmatter->>'repo', $2)"
        " ORDER BY 1, created_at, id", partition, MEMORY_PREFIX)
    by_project: dict[str, list[Memory]] = {}
    for r in rows:
        by_project.setdefault(r["repo"], []).append(Memory(
            r["id"], r["body"] or r["summary"] or "", r["created_at"], r["origin_agent"]))
    return {p: r11_counts(p, partition, ms) for p, ms in by_project.items()}


@dataclass
class DumpResult:
    stamp: str
    dump: Path
    manifest: Path
    sha256: str
    tables: int
    deleted: list[str]
    report: Path | None


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


async def dump(dsn: str, out: Path, *, reports: Path | None, now: datetime | None = None,
               pg_dump: str | None = None) -> DumpResult:
    """Snapshot, manifest, `pg_dump -Fc`, daily report, rotation (crit 20)."""
    binary = pg_dump or shutil.which("pg_dump")
    if binary is None:
        raise DumpFailed("pg_dump_missing")
    out.mkdir(parents=True, exist_ok=True)
    when = now or datetime.now(UTC)
    stamp = _stamp(when)
    final = out / f"axon-{stamp}.dump"
    partial = out / f"axon-{stamp}.dump.partial"
    manifest_path = out / f"axon-{stamp}.manifest.json"
    target, env = _libpq(dsn)
    con = await pg_migrations.owner_connect(dsn)
    try:
        async with con.transaction(isolation="repeatable_read", readonly=True):
            snapshot = await con.fetchval("SELECT pg_export_snapshot()")
            manifest = await compute_manifest(con)
            r11 = await _r11(con)
            process = await asyncio.create_subprocess_exec(
                binary, "-Fc", f"--snapshot={snapshot}", "-f", str(partial), "-d", target,
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
                env={**os.environ, **env})
            code = await process.wait()
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    finally:
        await con.close()
    if code != 0 or not partial.is_file():
        partial.unlink(missing_ok=True)
        raise DumpFailed(f"pg_dump_failed exit {code}")
    os.replace(partial, final)
    sha = _sha256(final)
    _write_json(manifest_path, {
        "format": 1, "created_at": when.astimezone(UTC).isoformat(), "dump": final.name,
        "sha256": sha, **manifest,
    })
    deleted = rotate(out)
    report = None
    if reports is not None:
        reports.mkdir(parents=True, exist_ok=True)
        report = reports / f"daily-{when.astimezone(UTC).date().isoformat()}.json"
        _write_json(report, {
            "date": when.astimezone(UTC).date().isoformat(), "dump": final.name,
            "sha256": sha, "partitions": manifest["partitions"], "r11": r11,
        })
    return DumpResult(stamp, final, manifest_path, sha, len(manifest["tables"]), deleted,
                      report)


def compare(expected: dict[str, Any], found: dict[str, Any]) -> list[str]:
    """The tables whose count, key hash or partition counts differ, by name."""
    names = sorted(set(expected["tables"]) | set(found["tables"]))
    differ = []
    for name in names:
        if (expected["tables"].get(name) != found["tables"].get(name)
                or expected.get("partitions", {}).get(name)
                != found.get("partitions", {}).get(name)):
            differ.append(name)
    return differ


async def verify_restore(dsn: str, manifest: Path, database: str) -> tuple[int, list[str]]:
    """(tables, differing tables) of the restored `database` against `manifest` (crit 21).
    Any name other than `axon_restore_test` is refused before connecting."""
    if database != RESTORE_DATABASE:
        raise RestoreRefused(3, f"database_mismatch: only {RESTORE_DATABASE} is checked")
    try:
        expected = json.loads(manifest.read_text(encoding="utf-8"))
        expected["tables"]  # noqa: B018 - the shape is checked here
    except (OSError, ValueError, KeyError, TypeError):
        raise RestoreRefused(2, "manifest_unreadable") from None
    con = await pg_migrations.owner_connect(with_database(dsn, database))
    try:
        found = await compute_manifest(con)
    finally:
        await con.close()
    return len(expected["tables"]), compare(expected, found)
