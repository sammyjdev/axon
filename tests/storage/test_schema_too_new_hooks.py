"""The capture hooks on a store newer than the code (F1.1a [r4 40], amendment A5).

The session hooks spool and exit 0; the git hook captures no decision and exits 0.
Neither changes the database.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.pg

pytest.importorskip("testcontainers.postgres")
from typer.testing import CliRunner  # noqa: E402

from axon.__main__ import app  # noqa: E402
from tests._restricted_tree import git, init_repo, signal_commit  # noqa: E402
from tests._store_helpers import default_store, execute, fetch, fresh_database  # noqa: E402


async def _open() -> None:
    async with default_store():
        pass


def _everything(dsn: str) -> dict[str, list[str]]:
    """Every row of every table."""

    async def read() -> dict[str, list[str]]:
        tables = await fetch(
            dsn, "SELECT table_name FROM information_schema.tables"
            " WHERE table_schema='public' ORDER BY table_name"
        )
        return {
            name: [
                row["line"]
                # S608: the names come from information_schema, in a database of this test
                for row in await fetch(
                    dsn, f'SELECT t::text AS line FROM "{name}" t ORDER BY 1'  # noqa: S608
                )
            ]
            for name in (table["table_name"] for table in tables)
        }

    return asyncio.run(read())


@pytest.fixture
def newer(monkeypatch: pytest.MonkeyPatch):
    """The DSN of a database migrated by a newer AXON."""
    with fresh_database() as dsn:
        monkeypatch.setenv("AXON_PG_URL", dsn)
        asyncio.run(_open())
        asyncio.run(
            execute(
                dsn, "INSERT INTO schema_version (version, applied_at)"
                " VALUES ('0999_from_the_future', now())"
            )
        )
        yield dsn


@pytest.fixture
def data_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "data"
    monkeypatch.setenv("AXON_DATA_ROOT", str(root))
    return root


def _transcript(path: Path, *entries: dict) -> Path:
    path.write_text("".join(json.dumps(entry) + "\n" for entry in entries), encoding="utf-8")
    return path


def _turn(role: str, text: str, **extra: object) -> dict:
    return {"type": role, "message": {"role": role, "content": text}, **extra}


@pytest.mark.parametrize("command", ["session-save", "session-hook", "compact-hook"])
def test_session_hooks_spool_and_change_nothing(
    command: str, newer: str, data_root: Path, tmp_path: Path
):
    repo = init_repo(tmp_path / "repo")
    if command == "compact-hook":
        transcript = _transcript(
            tmp_path / "t.jsonl", _turn("user", "a made-up summary", isCompactSummary=True)
        )
    else:
        transcript = _transcript(
            tmp_path / "t.jsonl", _turn("user", "a made-up ask"),
            _turn("assistant", "a made-up answer"),
        )
    if command == "session-save":
        argv, payload = [command, "--cwd", str(repo), "--transcript", str(transcript)], None
    else:
        argv = [command]
        payload = json.dumps(
            {"session_id": "abc", "transcript_path": str(transcript), "cwd": str(repo)}
        )
    before = _everything(newer)

    result = CliRunner().invoke(app, argv, input=payload)

    assert result.exit_code == 0, (result.output, result.exception)
    spooled = sorted((data_root / "pending").glob("*.json"))
    assert len(spooled) == 1, result.stderr
    assert _everything(newer) == before


def test_the_git_hook_captures_nothing(
    newer: str, data_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    repo = init_repo(tmp_path / "repo")
    signal_commit(repo)
    commit = git(repo, "rev-parse", "HEAD").strip()
    before = _everything(newer)

    # as git runs it
    # S603: argv list, no shell; every argument is a constant of this file
    # https://docs.astral.sh/ruff/rules/subprocess-without-shell-equals-true/
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "axon.hooks.git_event", "commit"],
        cwd=repo, env={**os.environ}, capture_output=True, text=True, timeout=60,
    )

    assert done.returncode == 0, done.stderr
    assert done.stdout == ""
    assert [line for line in done.stderr.splitlines() if line.startswith("[axon]")] == []
    assert (data_root / "lesson-draft" / f"{commit}.md").is_file()
    assert _everything(newer) == before
