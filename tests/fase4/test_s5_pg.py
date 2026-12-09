"""Fase 4, S5 on Postgres (crit 20, 21, 23, 24, 25): import, export, R11, and the dump
restored as the migrate role and checked against its manifest. Runs in CI."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.pg

import asyncpg  # noqa: E402

from axon import provenance  # noqa: E402
from axon.openbot.rules import sha8  # noqa: E402
from tests._store_helpers import execute, fetch, fresh_database, value  # noqa: E402
from tests.fase4._roles import invoke, roles_database  # noqa: E402

CANARY = "frase canario sete tres alfa nove"


def _as(monkeypatch, *, agent: str | None = None, partition: str | None = None) -> None:
    if agent is not None:
        monkeypatch.setenv("AXON_AGENT", agent)
    if partition is not None:
        monkeypatch.setenv("AXON_PARTITION", partition)
    provenance.reset_for_tests()


@pytest.fixture
def dsn(monkeypatch):
    with fresh_database() as url:
        monkeypatch.setenv("AXON_PG_URL", url)
        yield url


def _jsonl(path: Path, items: list[dict]) -> Path:
    path.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items),
                    encoding="utf-8")
    return path


ITEMS = [
    {"id": "m-1", "text": f"Prefere digest às 09:00 {CANARY}", "created_at": None},
    {"id": "m-2", "text": "Status 2026-12-07: piloto", "created_at": "2026-12-02T10:00:00Z"},
    {"id": "m-3", "text": "Responder em pt-BR", "created_at": "2026-12-01T10:00:00.123Z"},
]


def _import(path: Path, *extra: str):
    return invoke(["import", "openbot-memories", "--agent", "nora", *extra, str(path)],
                  {"AXON_AGENT": "import-openbot"})


# --- import (crit 23) -------------------------------------------------------------------


def test_import_stores_each_memory_once_with_its_origin(dsn, tmp_path, monkeypatch):
    _as(monkeypatch, agent="import-openbot")
    file = _jsonl(tmp_path / "m.jsonl", ITEMS)
    first = _import(file)
    assert first.exit_code == 0, first.output
    assert "imported 3, skipped 0, refused 0" in first.stdout
    assert f"imported m-1 {sha8(ITEMS[0]['text'])} as dec-" in first.stdout
    assert CANARY not in first.output
    rows = asyncio.run(fetch(
        dsn, "SELECT body, frontmatter->>'repo' AS repo, frontmatter->>'status' AS status,"
        " origin_agent, identity_partition, source_session, created_at FROM decisions"
        " ORDER BY source_session"))
    assert [r["source_session"] for r in rows] == [
        "openbot-memory:m-1", "openbot-memory:m-2", "openbot-memory:m-3"]
    assert {(r["repo"], r["status"], r["origin_agent"], r["identity_partition"])
            for r in rows} == {("openbot-nora", "active", "import-openbot", "personal")}
    assert [r["body"] for r in rows] == [i["text"] for i in ITEMS]
    assert rows[1]["created_at"].isoformat() == "2026-12-02T10:00:00+00:00"

    _as(monkeypatch, agent="import-openbot")
    again = _import(file)
    assert again.exit_code == 0 and "imported 0, skipped 3, refused 0" in again.stdout
    assert asyncio.run(value(dsn, "SELECT count(*) FROM decisions")) == 3


def test_an_excluded_id_is_left_out(dsn, tmp_path, monkeypatch):
    _as(monkeypatch, agent="import-openbot")
    result = _import(_jsonl(tmp_path / "m.jsonl", ITEMS), "--exclude-id", "m-1")
    assert result.exit_code == 0 and "imported 2, skipped 1, refused 0" in result.stdout
    assert asyncio.run(value(
        dsn, "SELECT count(*) FROM decisions WHERE source_session = 'openbot-memory:m-1'")) == 0


def test_the_check_writes_nothing(dsn, tmp_path, monkeypatch):
    _as(monkeypatch, agent="import-openbot")
    result = _import(_jsonl(tmp_path / "m.jsonl", ITEMS), "--check")
    assert result.exit_code == 0 and CANARY in result.stdout
    count = asyncio.run(value(dsn, "SELECT to_regclass('decisions')"))
    assert count is None or asyncio.run(value(dsn, "SELECT count(*) FROM decisions")) == 0


# --- export, the way back (crit 24, 17) -------------------------------------------------


def _remember(text: str) -> str:
    from axon.store import open_store
    from axon.store.memory import project_of

    async def run() -> str:
        async with open_store("default") as store:
            return (await store.memory.remember(project_of("nora"), text))[1]

    return asyncio.run(run())


def test_export_writes_the_agents_own_memories_to_a_new_private_file(dsn, tmp_path,
                                                                     monkeypatch):
    _as(monkeypatch, agent="import-openbot")
    assert _import(_jsonl(tmp_path / "m.jsonl", ITEMS)).exit_code == 0
    _as(monkeypatch, agent="nora")
    first = _remember(f"Nova preferência {CANARY}")
    second = _remember("Outra memória da piloto")
    gone = _remember("Esta será esquecida")
    from axon.store import open_store
    from axon.store.memory import project_of

    async def forget() -> None:
        async with open_store("default") as store:
            await store.memory.forget(project_of("nora"), gone)

    asyncio.run(forget())
    target = tmp_path / "back.jsonl"
    result = invoke(["export", "openbot-memories", "--agent", "nora", "--origin", "nora",
                     "--since", "2026-01-01", "--out", str(target)], {"AXON_AGENT": "nora"})
    assert result.exit_code == 0, result.output
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    lines = [json.loads(x) for x in target.read_text(encoding="utf-8").splitlines()]
    assert [x["id"] for x in lines] == [first, second]
    assert lines[0]["text"] == f"Nova preferência {CANARY}"
    assert CANARY not in result.output
    assert result.stdout.endswith("exported 2\n")

    again = invoke(["export", "openbot-memories", "--agent", "nora", "--origin", "nora",
                    "--since", "2026-01-01", "--out", str(target)], {"AXON_AGENT": "nora"})
    assert again.exit_code == 3


# --- R11 (crit 25) ----------------------------------------------------------------------


def test_r11_counts_only_numbers_of_the_partition(dsn, monkeypatch):
    _as(monkeypatch, agent="nora")
    for text in ("Status 2026-12-08: digest atrasado", "Sammy prefere o digest em pt-BR",
                 "Digest às 09:00"):
        _remember(text)
    result = invoke(["pilot", "r11", "--project", "openbot-nora"], {"AXON_AGENT": "nora"})
    assert result.exit_code == 0, result.output
    counts = json.loads(result.stdout)
    assert (counts["decisions"], counts["dated_status"]) == (3, 1)
    assert counts["by_origin"] == {"nora": {"decisions": 3, "dated_status": 1}}
    assert sum(d["decisions"] for d in counts["by_day"].values()) == 3
    assert "digest" not in result.stdout.lower()

    _as(monkeypatch, partition="employer")
    other = invoke(["pilot", "r11", "--project", "openbot-nora"],
                   {"AXON_AGENT": "nora", "AXON_PARTITION": "employer"})
    assert json.loads(other.stdout)["decisions"] == 0


# --- dump and restore (crit 20, 21) -----------------------------------------------------


# The server is Postgres 16; a newer client writes settings 16 refuses
# (`SET transaction_timeout`), as on the runner, whose default client is newer. The VPS has 16.
PG16_BIN = Path("/usr/lib/postgresql/16/bin")


def _tool(name: str) -> str:
    found = str(PG16_BIN / name) if (PG16_BIN / name).is_file() else shutil.which(name)
    assert found, f"{name} is needed on the runner"
    return found


def _restore(pg_restore: str, role: str, target: str, env: dict, dump: Path):
    """pg_restore into `target` as `role`. With a client newer than 16 (the runner has no 16
    client), its script goes through psql without `SET transaction_timeout`, which 16 lacks;
    the VPS restores with its 16 client directly (restore-proof.sh)."""
    environ = {**os.environ, **env}
    if pg_restore.startswith(str(PG16_BIN)):
        return subprocess.run(  # noqa: S603 - fixed arguments
            [pg_restore, "--exit-on-error", f"--role={role}", "-d", target, str(dump)],
            env=environ, capture_output=True, text=True, check=False)
    script = subprocess.run(  # noqa: S603 - fixed arguments
        [pg_restore, f"--role={role}", "-f", "-", str(dump)], env=environ,
        capture_output=True, text=True, check=True).stdout
    script = "\n".join(line for line in script.splitlines()
                       if not line.startswith("SET transaction_timeout"))
    return subprocess.run(  # noqa: S603 - fixed arguments
        [_tool("psql"), "-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", target], input=script,
        env=environ, capture_output=True, text=True, check=False)


async def _seed(db, monkeypatch) -> None:
    """Three partitions, legacy rows and one adoption row."""
    from tests.fase4.test_s1_roles import _legacy_rows

    await _legacy_rows(db.admin, "pessoal", 2)
    await _legacy_rows_other(db.admin)
    con = await asyncpg.connect(db.admin)
    try:
        await con.fetchval("SELECT provenance.adopt_legacy('personal', 'pessoal', false,"
                           " gen_random_uuid(), 'u', 't')")
    finally:
        await con.close()


async def _legacy_rows_other(dsn: str) -> None:
    con = await asyncpg.connect(dsn)
    try:
        await con.execute("ALTER TABLE public.decisions DISABLE TRIGGER provenance_guard")
        try:
            await con.execute(
                "INSERT INTO decisions (id, frontmatter, body, created_at)"
                " VALUES ('dec-950', jsonb_build_object('repo', 'outro'), 'legacy', now())")
        finally:
            await con.execute(
                "ALTER TABLE public.decisions ENABLE ALWAYS TRIGGER provenance_guard")
    finally:
        await con.close()


def _remember_as(db, monkeypatch, partition: str, text: str) -> None:
    monkeypatch.setenv("AXON_PG_URL", db.app)
    monkeypatch.setenv("AXON_MIGRATE_ON_OPEN", "0")
    _as(monkeypatch, agent="nora", partition=partition)
    _remember(text)


def test_a_dump_restored_as_the_migrate_role_matches_its_manifest(tmp_path, monkeypatch):
    pg_restore = _tool("pg_restore")
    _tool("pg_dump")
    if PG16_BIN.is_dir():
        monkeypatch.setenv("PATH", f"{PG16_BIN}{os.pathsep}{os.environ['PATH']}")
    with roles_database() as db:
        assert invoke(["db", "migrate"], db.env()).exit_code == 0
        asyncio.run(_seed(db, monkeypatch))
        for partition in ("personal", "employer", "client"):
            _remember_as(db, monkeypatch, partition, f"memória de {partition}")
        _as(monkeypatch, agent="nora", partition="personal")

        out, engine = tmp_path / "backups", tmp_path / "engine"
        dumped = invoke(["db", "dump", "--out", str(out)], {
            "AXON_PG_URL": db.app, "AXON_MIGRATE_ON_OPEN": "0", "AXON_ENGINE": str(engine),
            "AXON_OWNER_ROLE": "", "AXON_APP_ROLE": ""})
        assert dumped.exit_code == 0, dumped.output
        [manifest_path] = list(out.glob("axon-*.manifest.json"))
        [dump_path] = list(out.glob("axon-*.dump"))
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert manifest["dump"] == dump_path.name
        assert manifest["tables"]["public.decisions"]["rows"] == 6
        assert manifest["partitions"]["public.decisions"] == {
            "(none)": 1, "client": 1, "employer": 1, "personal": 3}
        assert manifest["tables"]["provenance.adoption"]["rows"] == 1
        [report] = list((engine / "reports").glob("daily-*.json"))
        daily = json.loads(report.read_text(encoding="utf-8"))
        assert daily["r11"]["openbot-nora"]["decisions"] == 1
        assert "memória" not in report.read_text(encoding="utf-8")

        admin_server = db.admin.rsplit("/", 1)[0]
        asyncio.run(execute(admin_server + "/postgres",
                            f"CREATE DATABASE axon_restore_test OWNER {db.owner_role}"))
        try:
            from axon.store.dump import _libpq, with_database

            target, env = _libpq(with_database(db.migrate, "axon_restore_test"))
            done = _restore(pg_restore, db.owner_role, target, env, dump_path)
            assert done.returncode == 0, done.stderr[-2000:]
            restored = with_database(db.admin, "axon_restore_test")
            owners = asyncio.run(fetch(
                restored, "SELECT DISTINCT r.rolname FROM pg_class c"
                " JOIN pg_namespace n ON n.oid = c.relnamespace"
                " JOIN pg_roles r ON r.oid = c.relowner"
                " WHERE n.nspname IN ('public', 'consolidation', 'provenance')"))
            assert [o["rolname"] for o in owners] == [db.owner_role]

            check = ["db", "verify-restore", "--manifest", str(manifest_path),
                     "--database", "axon_restore_test"]
            matched = invoke(check, db.env())
            assert matched.exit_code == 0, matched.output
            assert f"RESTORE MATCH {len(manifest['tables'])} tables" in matched.stdout

            # dec-950 is a legacy row, kept read-only by an ENABLE ALWAYS trigger; the admin
            # turns the triggers off on this throwaway copy to damage it on purpose.
            asyncio.run(execute(restored, "ALTER TABLE decisions DISABLE TRIGGER ALL;"
                                " DELETE FROM decisions WHERE id = 'dec-950'"))
            differs = invoke(check, db.env())
            assert differs.exit_code == 1
            assert differs.stdout.splitlines() == ["DIFFERS public.decisions"]
        finally:
            asyncio.run(execute(admin_server + "/postgres",
                                "DROP DATABASE IF EXISTS axon_restore_test WITH (FORCE)"))


def test_a_failed_pg_dump_leaves_no_partial_and_keeps_the_old_pairs(dsn, tmp_path):
    from datetime import UTC, datetime

    from axon.store import dump as dumping

    out = tmp_path / "backups"
    out.mkdir()
    (out / "axon-20261201T233000Z.dump").write_bytes(b"old")
    (out / "axon-20261201T233000Z.manifest.json").write_text("{}", encoding="utf-8")
    with pytest.raises(dumping.DumpFailed):
        asyncio.run(dumping.dump(dsn, out, reports=None, now=datetime(2026, 12, 9, tzinfo=UTC),
                                 pg_dump=shutil.which("false") or "/bin/false"))
    assert sorted(p.name for p in out.iterdir()) == [
        "axon-20261201T233000Z.dump", "axon-20261201T233000Z.manifest.json"]
