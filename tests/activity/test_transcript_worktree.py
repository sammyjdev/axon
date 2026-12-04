"""A worktree of a repository in the tree is in the tree (F0.4b criterion 32)."""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from axon.__main__ import app
from axon.activity import importer
from tests._restricted_tree import (
    ActivityRecorder,
    Tree,
    git,
    init_repo,
    make_tree,
    not_restricted,
    transcript_surfaces,
    transcript_text,
    worktree,
)
from tests.identity._helpers import _importable

runner = CliRunner()


@pytest.fixture
def tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Tree:
    tree = make_tree(tmp_path, monkeypatch)
    wt = worktree(init_repo(tree.T / "repo"), tree.O / "wt")
    (wt / "src").mkdir()
    init_repo(tree.O / "plain")
    return tree


@pytest.mark.parametrize("shape", ["claude", "codex"])
@pytest.mark.parametrize("where", ["first_line", "later_line", "caller_cwd"])
def test_worktree_on_each_transcript_surface(where, shape, tree, monkeypatch):
    plain, wt = tree.O / "plain", tree.O / "wt"
    assert importer.is_restricted(str(plain)) is False, "the other folder alone is outside"
    opening = str(wt if where == "first_line" else plain)
    later = [str(wt / "src")] if where == "later_line" else []
    path = tree.O / "t.jsonl"
    path.write_text(transcript_text(shape, opening, *later), encoding="utf-8")

    found = transcript_surfaces(path, wt if where == "caller_cwd" else plain, monkeypatch)
    if where == "caller_cwd":
        # these two take no caller-given cwd: the lines alone decide there
        del found["import_transcript"], found["backfill"]

    assert not_restricted(found) == {}


def _agent(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []
    _importable(monkeypatch, "axon.activity.agy_runner.run_agy")

    def reached(name: str) -> Any:
        def call(*_a: Any, **_kw: Any) -> Any:
            calls.append(name)
            raise AssertionError(f"reached {name}")

        return call

    monkeypatch.setattr("axon.activity.agy_runner.run_agy", reached("agent"))
    monkeypatch.setattr(
        "axon.store.pg_activity_repository.PostgresActivityRepository", reached("store")
    )
    return calls


@pytest.mark.parametrize("through", ["option", "cwd"])
def test_activity_run_refuses_worktree(through, tree, monkeypatch):
    calls = _agent(monkeypatch)
    plain, wt = tree.O / "plain", tree.O / "wt"
    args = ["activity", "run", "--harness", "agy"]

    def run(where: Path) -> Any:
        if through == "option":
            return runner.invoke(app, [*args, "--workspace", str(where), "hi"])
        monkeypatch.chdir(where)
        return runner.invoke(app, [*args, "hi"])

    run(plain)
    assert calls == ["agent"], "the other folder alone is outside"
    calls.clear()

    result = run(wt)

    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == {"skipped": "restricted cwd"}
    assert calls == []


@pytest.mark.parametrize("through", ["recorded", "stored", "declared"])
def test_activity_import_skips_worktree(through, tree, monkeypatch):
    plain, wt = str(tree.O / "plain"), str(tree.O / "wt")
    stored: dict[str, str] = {}
    imported: list[str] = []

    class Repository(ActivityRecorder):
        async def get_session(self, _session_id: str) -> dict[str, str] | None:
            return stored or None

    class Service:
        def __init__(self, _repo: Any) -> None: ...

        async def import_events(self, lines: list[str]) -> Any:
            imported.extend(lines)
            return type("R", (), {"stored": len(lines), "warnings": []})()

    monkeypatch.setattr(
        "axon.store.pg_activity_repository.PostgresActivityRepository", lambda **_kw: Repository()
    )
    monkeypatch.setattr("axon.activity.service.ActivityService", Service)
    event = {
        "event_id": "e", "schema_version": 1, "harness": "claude-code", "source_id": "s",
        "session_id": "s", "occurred_at": "2026-09-15T00:00:00+00:00",
        "ingested_at": "2026-09-15T00:00:01+00:00", "kind": "message",
        "content": {"text": "hello"}, "coverage": "complete-observable", "redactions": [],
    }

    def run(workspace: str) -> dict[str, Any]:
        line: dict[str, Any] = event
        args = ["activity", "import", "--harness", "claude-code"]
        stored.clear()
        if through == "recorded":
            line = {"schema_version": 1, "event": event, "workspace": workspace}
        elif through == "stored":
            stored["workspace"] = workspace
        else:
            args += ["--workspace", workspace]
        export = tree.O / "events.jsonl"
        export.write_text(json.dumps(line) + "\n", encoding="utf-8")
        result = runner.invoke(app, [*args, "--path", str(export)])
        assert result.exit_code == 0, result.exception or result.output
        return json.loads(result.stdout)

    assert run(plain)["skipped"] == {}, "the other folder alone is outside"
    imported.clear()

    assert run(wt)["skipped"] == {"restricted cwd": 1}
    assert imported == []


def _transcript(tree: Tree, cwd: Path) -> Path:
    path = tree.O / "t.jsonl"
    path.write_text(transcript_text("codex", str(cwd)), encoding="utf-8")
    return path


def test_git_failure_is_restricted(tree, monkeypatch):
    plain = tree.O / "plain"
    path = _transcript(tree, plain)
    assert importer.transcript_is_restricted(path, str(plain)) is False
    real = subprocess.run

    def run(args: Any, *a: Any, **kw: Any) -> Any:
        if "--git-common-dir" in args or "--show-toplevel" in args:
            raise subprocess.TimeoutExpired("git", 5)
        return real(args, *a, **kw)

    monkeypatch.setattr(subprocess, "run", run)

    assert importer.transcript_is_restricted(path, str(plain)) is True
    result = asyncio.run(importer.import_transcript(path, ActivityRecorder()))
    assert result.skipped == "restricted cwd"


def test_broken_git_link_is_restricted(tree):
    wt = tree.O / "wt"
    shutil.rmtree(tree.T / "repo" / ".git" / "worktrees" / "wt")
    path = _transcript(tree, wt)

    assert importer.is_restricted(str(tree.O / "plain")) is False
    assert importer.transcript_is_restricted(path, None) is True
    result = asyncio.run(importer.import_transcript(path, ActivityRecorder()))
    assert result.skipped == "restricted cwd"
    # without its `.git` file it is a plain folder, which 3a of the plan accepts
    (wt / ".git").unlink()
    assert importer.transcript_is_restricted(path, None) is False


def test_outside_worktree_stays_allowed(tree, monkeypatch):
    other = worktree(init_repo(tree.O / "repo2"), tree.O / "wt2")
    assert git(other, "rev-parse", "--git-common-dir").endswith("repo2/.git")
    path = _transcript(tree, other)
    repo = ActivityRecorder()

    result = asyncio.run(importer.import_transcript(path, repo))

    assert (result.skipped, repo.writes) == (None, ["ingest_batch"])
    assert importer.transcript_is_restricted(path, str(other)) is False
