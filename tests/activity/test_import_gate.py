"""`axon activity import` applies the restricted-tree gate per session.

An imported file carries events, not transcripts, so the gate works from the
session's workspace: the one the export recorded, the one already stored, or
one the operator declares. With AXON_RESTRICTED_ROOT set, a session whose
workspace nobody knows is skipped rather than assumed safe.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from axon.activity import importer
from axon.activity.export import event_to_jsonl_line, jsonl_line_to_event
from axon.activity.models import ActivityEvent
from axon.activity.service import IngestResult
from axon.cli.pb import app


@pytest.fixture
def restricted(monkeypatch, tmp_path: Path) -> Path:
    root = tmp_path / "employer"
    root.mkdir()
    monkeypatch.setattr(importer, "RESTRICTED_ROOT", root)
    monkeypatch.setenv("AXON_RESTRICTED_ROOT", str(root))
    return root


def _reason(tmp_path: Path, *, workspaces=(), declared=None, path=None):
    return importer.import_skip_reason(
        path=path or tmp_path / "export.jsonl", workspaces=workspaces, declared=declared
    )


def test_a_session_recorded_under_the_restricted_tree_is_skipped(restricted, tmp_path):
    assert _reason(tmp_path, workspaces=[str(restricted / "repo")]) == "restricted cwd"


def test_a_session_outside_the_restricted_tree_is_imported(restricted, tmp_path):
    assert _reason(tmp_path, workspaces=[str(tmp_path / "personal")]) is None


def test_a_file_stored_under_the_restricted_tree_is_skipped(restricted, tmp_path):
    path = restricted / "export.jsonl"
    assert _reason(tmp_path, workspaces=[str(tmp_path / "personal")], path=path) == (
        "restricted cwd"
    )


def test_any_known_workspace_under_the_tree_skips_the_session(restricted, tmp_path):
    workspaces = [str(tmp_path / "personal"), str(restricted / "repo")]
    assert _reason(tmp_path, workspaces=workspaces) == "restricted cwd"


def test_with_the_gate_set_a_session_of_unknown_workspace_is_skipped(restricted, tmp_path):
    assert _reason(tmp_path, workspaces=[None]) == "unknown workspace"


def test_a_declared_workspace_outside_the_tree_lets_an_unknown_session_in(restricted, tmp_path):
    assert _reason(tmp_path, declared=str(tmp_path / "personal")) is None


def test_a_declared_workspace_inside_the_tree_is_skipped(restricted, tmp_path):
    assert _reason(tmp_path, declared=str(restricted / "repo")) == "restricted cwd"


def test_a_declared_workspace_does_not_override_a_recorded_one(restricted, tmp_path):
    reason = _reason(
        tmp_path, workspaces=[str(restricted / "repo")], declared=str(tmp_path / "personal")
    )
    assert reason == "restricted cwd"


def test_without_the_gate_set_a_session_of_unknown_workspace_is_imported(
    monkeypatch, tmp_path
):
    monkeypatch.delenv("AXON_RESTRICTED_ROOT", raising=False)
    assert _reason(tmp_path) is None


def _unresolvable(case: str, root: Path) -> str:
    """A cwd under `root` that `Path.resolve` may refuse to resolve."""
    if case == "nul":
        return f"{root}/x\x00"
    if case == "surrogate":
        return f"{root}/x\ud800"
    loop = root / "loop"
    try:
        loop.symlink_to(loop)
    except OSError:
        pytest.skip("this machine cannot create symlinks")
    return str(loop)


UNRESOLVABLE = ["loop", "nul", "surrogate"]


@pytest.mark.parametrize("line", ["first", "later"])
@pytest.mark.parametrize("case", UNRESOLVABLE)
async def test_an_unresolvable_cwd_skips_the_transcript(case, line, restricted, tmp_path):
    bad = _unresolvable(case, restricted)
    outside = str(tmp_path / "personal")
    first = bad if line == "first" else outside
    lines = [{"type": "session_meta", "payload": {"id": "cx-u", "cwd": first}}]
    if line == "later":
        lines.append({"type": "turn_context", "payload": {"cwd": bad}})
    path = tmp_path / "r.jsonl"
    path.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")

    result = await importer.import_transcript(path, None, dry_run=True)

    assert result.skipped == "restricted cwd"
    # the check behind the SessionEnd, compact and session-save gates
    assert importer.transcript_is_restricted(path, outside) is True


@pytest.mark.parametrize("case", UNRESOLVABLE)
def test_an_unresolvable_recorded_workspace_is_skipped(case, restricted, tmp_path):
    workspaces = [_unresolvable(case, restricted)]
    assert _reason(tmp_path, workspaces=workspaces) == "restricted cwd"


def test_a_declared_workspace_of_an_unknown_user_is_skipped(restricted, monkeypatch, tmp_path):
    # Windows guesses a sibling home for `~other` unless USERNAME differs from it
    monkeypatch.setenv("USERNAME", "someone-else")
    assert _reason(tmp_path, declared="~no_such_user_f04/x") == "restricted cwd"


def _declare_root(identity: Path, value: str) -> None:
    identity.write_text(
        identity.read_text(encoding="utf-8").replace('"none"', f"'{value}'"),
        encoding="utf-8",
    )


def test_unknown_workspace_skipped_with_file_gate(_identity_declared, monkeypatch, tmp_path):
    monkeypatch.setattr(importer, "RESTRICTED_ROOT", None)
    (tmp_path / "employer").mkdir()
    _declare_root(_identity_declared, (tmp_path / "employer").as_posix())

    assert _reason(tmp_path, workspaces=[None]) == "unknown workspace"


@pytest.mark.parametrize("source", ["file", "variable"])
def test_declared_none_imports(source, monkeypatch, tmp_path):
    """`"none"` lets `activity import` store a session of unknown workspace.

    The identity file every test gets already declares `"none"` (`file`);
    `variable` declares it through AXON_RESTRICTED_ROOT as well.
    """
    if source == "variable":
        monkeypatch.setenv("AXON_RESTRICTED_ROOT", "none")
    received: list[ActivityEvent] = []

    class Repository:
        def __init__(self, dsn: str) -> None:
            pass

        async def ensure_schema(self) -> None:
            pass

        async def get_session(self, session_id: str) -> None:
            return None

        async def close(self) -> None:
            pass

    class Service:
        def __init__(self, repo: Repository) -> None:
            pass

        async def import_events(self, lines: list[str]) -> IngestResult:
            received.extend(jsonl_line_to_event(line) for line in lines)
            return IngestResult(spooled=0, stored=len(received), warnings=[])

    monkeypatch.setattr("axon.store.pg_activity_repository.PostgresActivityRepository", Repository)
    monkeypatch.setattr("axon.activity.service.ActivityService", Service)
    event = ActivityEvent(
        event_id="e1",
        harness="claude-code",
        source_id="src-1",
        session_id="s1",
        occurred_at="2026-10-01T10:00:00Z",
        ingested_at="2026-10-01T10:00:00Z",
        kind="user_message",
        content={"text": "hello"},
        coverage="full",
        redactions=[],
    )
    export = tmp_path / "export.jsonl"
    export.write_text(event_to_jsonl_line(event), encoding="utf-8")

    result = CliRunner().invoke(
        app, ["activity", "import", "--harness", "claude-code", "--path", str(export)]
    )

    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    assert report["skipped"] == {}
    assert received == [event]
    assert report["imported"] == 1
