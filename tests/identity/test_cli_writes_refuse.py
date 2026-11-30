"""Every CLI write command refuses before it touches anything (F0.4 criteria 10, 30)."""

from __future__ import annotations

import types
from pathlib import Path

import pytest
from typer.testing import CliRunner

from axon import identity
from axon.__main__ import app
from axon.cli import pb

from ._helpers import make_repo, record, spy, tree

runner = CliRunner()

#: name -> (argv, extra stdin)
_COMMANDS: dict[str, tuple[list[str], str]] = {
    "session-save": (["session-save", "--cwd", "{repo}"], ""),
    "note": (["note", "made up"], ""),
    "session note": (["session", "note", "made up"], ""),
    "adr add": (["adr", "add", "--project", "p", "--title", "t"], "a\nb\nc\n"),
    "adr sync": (["adr", "sync"], ""),
    "export": (["export", "adr", "--repo", "p"], ""),
    "seed-lessons": (["seed-lessons", "--corpus", "{file}"], ""),
    "activity run": (["activity", "run", "--harness", "agy", "made up"], ""),
    "activity import": (["activity", "import", "--harness", "codex", "--path", "{file}"], ""),
    "activity backfill": (
        ["activity", "backfill", "--claude-dir", "{dir}", "--codex-dir", "{dir}"],
        "",
    ),
    "activity link-commits": (["activity", "link-commits", "--all"], ""),
    "pending drain": (["pending", "drain"], ""),
    "rekey-repo --apply": (["rekey-repo", "{repo}", "--apply", "--all"], ""),
}

_COLLABORATORS = (
    "axon.store.session_store.SessionStore",
    "axon.store.pg_activity_repository.PostgresActivityRepository",
    "axon.activity.agy_runner.run_agy",
    "axon.activity.importer.import_transcript",
    "axon.activity.importer.is_restricted",
    "axon.activity.commit_links.link_commits",
    "axon.activity.commit_links.link_all_commits",
    "axon.obsidian.discovery.discover_vault",
    "axon.obsidian.exporter.export_adr",
    "axon.store.pending.write_pending",
    "axon.lessons.seed.seed_corpus",
    "axon.mcp.server._get_lesson_store",
    "typer.prompt",
)


@pytest.fixture
def world(monkeypatch, tmp_path):
    repo = make_repo(tmp_path / "repo", monkeypatch)
    vault = tmp_path / "vault"
    vault.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    file = work / "made-up.jsonl"
    file.write_text("{}\n", encoding="utf-8")
    monkeypatch.chdir(repo)
    monkeypatch.setenv("AXON_VAULT", str(vault))
    monkeypatch.setattr(
        pb, "_RUNTIME", types.SimpleNamespace(
            vault_root=vault,
            engine_root=tmp_path / "engine",
            db_path=tmp_path / "axon.db",
            pg_url="unused",
        )
    )
    return types.SimpleNamespace(repo=repo, vault=vault, dir=work, file=file)


def _argv(command: str, world) -> tuple[list[str], str]:
    argv, stdin = _COMMANDS[command]
    values = {"repo": world.repo, "file": world.file, "dir": world.dir}
    return [part.format(**values) for part in argv], stdin


def _snapshot(world) -> dict:
    from axon.config.data_root import data_root

    roots: list[Path] = [world.vault, world.repo / ".axon", data_root()]
    return {k: v for k, v in tree(*roots).items() if "spool-refusals" not in k}


@pytest.mark.parametrize("command", sorted(_COMMANDS))
def test_cli_write_refuses(no_identity, monkeypatch, world, command):
    calls: list[str] = []
    spy(monkeypatch, calls, *_COLLABORATORS)
    before = _snapshot(world)
    argv, stdin = _argv(command, world)

    result = runner.invoke(app, argv, input=stdin)

    assert result.exit_code == 1, result.output
    assert result.stderr == (
        f"capture refused: no identity declaration at {no_identity} (identity_missing). "
        "Run: axon bootstrap --identity\n"
    )
    # the `session` group prints its own line before any subcommand, as before
    group_line = command == "session note" and "axon session --ctx" in result.stdout
    assert result.stdout == "" or group_line
    assert calls == []
    assert _snapshot(world) == before
    assert record()["count"] == 1


@pytest.mark.parametrize("command", sorted(_COMMANDS))
def test_refusal_comes_before_any_collaborator(monkeypatch, world, command):
    def refuse(**_kw):
        raise identity.IdentityMissingError("identity_missing", "stubbed")

    monkeypatch.setattr(identity, "require_identity", refuse)
    calls: list[str] = []
    spy(monkeypatch, calls, *_COLLABORATORS)
    argv, stdin = _argv(command, world)

    result = runner.invoke(app, argv, input=stdin)

    assert result.exit_code == 1, result.output
    assert result.stderr == (
        "capture refused: stubbed (identity_missing). Run: axon bootstrap --identity\n"
    )
    assert calls == []


class _Store:
    def __init__(self, *_a, **_kw):
        pass

    async def init(self):
        return None

    async def close(self):
        return None

    async def all_decisions(self):
        return []


class _Activity:
    def __init__(self, *_a, **_kw):
        pass

    async def ensure_schema(self):
        return None

    async def get_cursor(self, **_kw):
        return None

    async def close(self):
        return None


@pytest.mark.parametrize(
    "argv,exit_code",
    [
        (["activity", "backfill", "--dry-run", "--claude-dir", "{dir}", "--codex-dir", "{dir}"], 0),
        (["rekey-repo", "{repo}"], 0),
        (["activity", "collect"], 0),
        (["session", "--ctx", "work"], 0),
        (["activity", "backfill", "--claude-dir", "{dir}", "--codex-dir", "{dir}"], 1),
        (["rekey-repo", "{repo}", "--apply", "--all"], 1),
        (["export", "adr"], 1),
    ],
)
def test_flag_dependent_commands(no_identity, monkeypatch, world, argv, exit_code):
    class _Service:
        def __init__(self, _repo):
            pass

        async def health(self):
            return types.SimpleNamespace(
                pending_count=0, pending_bytes=0, stored_bytes=0, latest_error=None,
                compatibility_warnings=[],
            )

    monkeypatch.setattr("axon.store.session_store.SessionStore", _Store)
    monkeypatch.setattr("axon.store.pg_activity_repository.PostgresActivityRepository", _Activity)
    monkeypatch.setattr("axon.activity.service.ActivityService", _Service)
    (world.dir.parent / "engine").mkdir()
    values = {"repo": world.repo, "dir": world.dir}

    # `session --ctx work` asks for confirmation, as before
    result = runner.invoke(app, [part.format(**values) for part in argv], input="y\n")

    assert result.exit_code == exit_code, result.output
    assert ("capture refused:" in result.stderr) is (exit_code == 1)
