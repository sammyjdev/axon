"""A manual `session save` honours the restricted tree (F0.4 criterion 37)."""

from __future__ import annotations

import pytest
from typer.testing import CliRunner

from axon.__main__ import app

from ._helpers import make_repo, record, spy, transcript

runner = CliRunner()


@pytest.fixture
def restricted(monkeypatch, tmp_path):
    root = tmp_path / "employer"
    root.mkdir()
    monkeypatch.setenv("AXON_RESTRICTED_ROOT", str(root))
    return root


@pytest.mark.parametrize("command", [["session", "save"], ["session-save"]])
@pytest.mark.parametrize("through", ["--transcript", "CLAUDE_TRANSCRIPT_PATH"])
def test_restricted_transcript_is_skipped(restricted, monkeypatch, tmp_path, command, through):
    inside = make_repo(restricted / "repo", monkeypatch)
    cwd = make_repo(tmp_path / "mine", monkeypatch)
    path = transcript(tmp_path / "t.jsonl", inside)
    calls: list[str] = []
    spy(
        monkeypatch, calls,
        "axon.cli.pb._save_session_memory_with_spool", "axon.store.pending.write_pending",
    )
    args = [*command, "--cwd", str(cwd)]
    if through == "--transcript":
        args += ["--transcript", str(path)]
    else:
        monkeypatch.setenv("CLAUDE_TRANSCRIPT_PATH", str(path))

    result = runner.invoke(app, args)

    assert result.exit_code == 0, result.output
    assert result.stderr == "[axon] session-save: restricted session, skipped\n"
    assert calls == []
    assert record() is None


def test_check_error_fails_closed(restricted, monkeypatch, tmp_path):
    def unreadable(*_a):
        raise OSError("boom")

    monkeypatch.setattr("axon.activity.importer.transcript_is_restricted", unreadable)
    calls: list[str] = []
    spy(monkeypatch, calls, "axon.cli.pb._save_session_memory_with_spool")
    cwd = make_repo(tmp_path / "mine", monkeypatch)
    path = transcript(tmp_path / "t.jsonl", cwd)

    result = runner.invoke(
        app, ["session", "save", "--cwd", str(cwd), "--transcript", str(path)]
    )

    assert result.exit_code == 0, result.output
    assert result.stderr == "[axon] session-save: unreadable transcript, skipped (boom)\n"
    assert calls == []


def test_unrestricted_transcript_is_saved(restricted, monkeypatch, tmp_path):
    saved: list = []

    async def save(mem, **_kw):
        saved.append(mem)

    monkeypatch.setattr("axon.cli.pb._save_session_memory_with_spool", save)
    cwd = make_repo(tmp_path / "mine", monkeypatch)
    path = transcript(tmp_path / "t.jsonl", cwd)

    result = runner.invoke(
        app, ["session", "save", "--cwd", str(cwd), "--transcript", str(path)]
    )

    assert result.exit_code == 0, result.output
    assert [m.project for m in saved] == ["mine"]
