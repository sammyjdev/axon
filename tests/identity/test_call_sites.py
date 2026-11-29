"""Where the hooks ask for the identity (F0.4 criterion 29)."""

from __future__ import annotations

import pytest
from typer.testing import CliRunner

from axon.__main__ import app
from axon.hooks import git_event

from ._helpers import git, make_repo, payload, record, spy

runner = CliRunner()


@pytest.mark.parametrize(
    "case",
    ["skip variable", "session save outside git", "compact without transcript",
     "session without transcript", "lesson trailer only"],
)
def test_call_sites(no_identity, monkeypatch, tmp_path, capsys, case):
    plain = tmp_path / "plain"
    plain.mkdir()
    missing = tmp_path / "missing.jsonl"

    if case == "skip variable":
        monkeypatch.setenv("AXON_SESSION_HOOK_SKIP", "1")
        result = runner.invoke(app, ["session-hook"], input=payload(missing, plain))
        assert result.exit_code == 0
        assert result.stderr == "[axon] session-hook: AXON_SESSION_HOOK_SKIP set, skip.\n"
        assert record() is None
    elif case == "session save outside git":
        result = runner.invoke(app, ["session", "save", "--cwd", str(plain)])
        assert result.exit_code == 1, result.output
        assert result.stderr.startswith("capture refused:")
        assert "repositorio git" not in result.stderr
    elif case == "compact without transcript":
        result = runner.invoke(app, ["compact-hook"], input=payload(missing, plain))
        assert result.exit_code == 0
        assert result.stderr.startswith("[axon] capture refused:")
        assert "compact-hook:" not in result.stderr
    elif case == "session without transcript":
        result = runner.invoke(app, ["session-hook"], input=payload(missing, plain))
        assert result.exit_code == 0
        assert result.stderr.startswith("[axon] capture refused:")
    else:
        repo = make_repo(tmp_path / "repo", monkeypatch)
        git(repo, "commit", "-q", "--allow-empty", "-m", "chore: x\n\nLesson: made up")
        monkeypatch.chdir(repo)
        calls: list[str] = []
        spy(monkeypatch, calls, "axon.adr.lesson_pool.write_draft")
        assert git_event.main(["commit"]) == 0
        assert capsys.readouterr().err.startswith("[axon] capture refused:")
        assert calls == []
