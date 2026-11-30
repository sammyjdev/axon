"""A store newer than the code is refused before any read or write (F1.1a [r4 40])."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.pg

pytest.importorskip("testcontainers.postgres")
from typer.testing import CliRunner  # noqa: E402

from axon.__main__ import app  # noqa: E402
from axon.store.pg_migrations import PG_MIGRATIONS_DIR  # noqa: E402
from tests._store_helpers import default_store, execute, fetch, fresh_database  # noqa: E402

_NEWEST = max(path.stem for path in Path(PG_MIGRATIONS_DIR).glob("*.sql"))[:4]
_LINE = f"store schema 0999 is newer than this AXON ({_NEWEST}); upgrade axon-context-mcp"


async def _open() -> None:
    async with default_store():
        pass


def _everything(dsn: str) -> tuple:
    async def read() -> tuple:
        versions = await fetch(dsn, "SELECT version FROM schema_version ORDER BY version")
        tables = await fetch(
            dsn, "SELECT table_name FROM information_schema.tables"
            " WHERE table_schema='public' ORDER BY table_name"
        )
        notes = await fetch(dsn, "SELECT * FROM session_note ORDER BY id")
        return versions, tables, notes

    return asyncio.run(read())


@pytest.mark.parametrize("backend", ["pg"])
@pytest.mark.parametrize("pending", [False, True], ids=["all applied", "0008 not applied"])
def test_schema_too_new(
    backend: str, pending: bool, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    with fresh_database() as dsn:
        monkeypatch.setenv("AXON_PG_URL", dsn)
        monkeypatch.chdir(tmp_path)
        asyncio.run(_open())
        asyncio.run(
            execute(
                dsn, "INSERT INTO schema_version (version, applied_at)"
                " VALUES ('0999_from_the_future', now())"
            )
        )
        if pending:
            # an unapplied file of this AXON must not be applied over a newer store
            asyncio.run(execute(dsn, "DELETE FROM schema_version WHERE version LIKE '0008%'"))
        before = _everything(dsn)

        refused: BaseException | None = None
        try:
            asyncio.run(_open())
        except Exception as exc:  # noqa: BLE001 - judged by its name below
            refused = exc
        assert type(refused).__name__ == "StoreSchemaTooNew"
        assert (refused.store_version, refused.code_version) == ("0999", _NEWEST)
        assert str(refused) == _LINE

        for argv in (
            ["note", "made up"], ["status", "--repo", "p"], ["session", "duplicates"],
            ["adr", "list", "--project", "p"], ["pending", "drain"], ["activity", "collect"],
            ["activity", "search", "q"], ["why", "HEAD"],
        ):
            result = CliRunner().invoke(app, argv)
            assert result.exit_code == 2, (argv, result.output, result.exception)
            assert result.stderr.splitlines()[-1] == _LINE, argv

        assert _everything(dsn) == before


@pytest.mark.parametrize("server", [["serve"], ["serve-http", "--port", "0"]], ids=" ".join)
def test_a_server_refuses_to_start(
    server: list[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    with fresh_database() as dsn:
        monkeypatch.setenv("AXON_PG_URL", dsn)
        asyncio.run(_open())
        asyncio.run(
            execute(
                dsn, "INSERT INTO schema_version (version, applied_at)"
                " VALUES ('0999_from_the_future', now())"
            )
        )
        # S603: argv list, no shell; every argument comes from this test
        # https://docs.astral.sh/ruff/rules/subprocess-without-shell-equals-true/
        done = subprocess.run(  # noqa: S603
            [sys.executable, "-m", "axon", *server],
            env={**os.environ, "PYTHONUNBUFFERED": "1"}, cwd=tmp_path,
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60,
        )

        assert done.returncode == 2, done.stderr
        assert done.stderr.splitlines()[-1] == _LINE
