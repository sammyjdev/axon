"""Without identity the hooks capture nothing and never fail (F0.4 criteria 8, 9)."""

from __future__ import annotations

import pytest
from typer.testing import CliRunner

from axon.__main__ import app
from axon.hooks import git_event, session_end

from ._helpers import git, make_repo, payload, record, spy, transcript

runner = CliRunner()


@pytest.mark.parametrize(
    "command,compact", [("session-hook", False), ("compact-hook", True)]
)
def test_hooks_refuse_and_exit_0(no_identity, monkeypatch, tmp_path, command, compact):
    repo = make_repo(tmp_path / "repo", monkeypatch)
    path = transcript(tmp_path / "t.jsonl", repo, compact=compact)
    calls: list[str] = []
    spy(
        monkeypatch,
        calls,
        "axon.store.session_store.SessionStore",
        "axon.store.pending.write_pending",
        "axon.cli.pb._save_compact_summary",
    )
    monkeypatch.setattr(
        session_end, "STEPS", [("step", lambda *_a: calls.append("step"))]
    )

    result = runner.invoke(app, [command], input=payload(path, repo))

    assert result.exit_code == 0, result.output
    (line,) = result.stderr.splitlines()
    assert line.startswith("[axon] capture refused:")
    assert line.endswith("Run: axon bootstrap --identity")
    assert result.stdout == ""
    assert calls == []
    assert record()["count_by_code"] == {"identity_missing": 1}
    assert record()["last_dir"] == str(repo)


def test_git_event_refuses_and_exits_0(no_identity, monkeypatch, tmp_path, capsys):
    repo = make_repo(tmp_path / "repo", monkeypatch)
    (repo / "f.txt").write_text("x", encoding="utf-8")
    git(repo, "add", "f.txt")
    git(repo, "commit", "-q", "-m", "arch: a made-up choice\n\nLesson: a made-up lesson")
    monkeypatch.chdir(repo)
    calls: list[str] = []
    spy(
        monkeypatch,
        calls,
        "axon.hooks.git_event._default_store",
        "axon.hooks.git_event._write_lesson_draft",
        "axon.store.pending.write_pending",
    )

    assert git_event.main(["commit"]) == 0

    (line,) = capsys.readouterr().err.splitlines()
    assert line.startswith("[axon] capture refused:")
    assert line.endswith("Run: axon bootstrap --identity")
    assert calls == []
    assert not (repo / ".axon").exists()
    assert record()["count_by_code"] == {"identity_missing": 1}
    assert record()["last_dir"] == str(git_event._repo_root())
