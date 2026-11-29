"""`axon note` and `axon adr add` refuse under the restricted tree (F0.4b criteria 8-10)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from axon.__main__ import app
from tests._restricted_tree import (
    Recorder,
    Tree,
    forbidden,
    init_repo,
    make_tree,
    refusals_bytes,
    skip_counts,
    skips_path,
    worktree,
)

runner = CliRunner()
_NOTE = {"note": ["note", "made up"], "session note": ["session", "note", "made up"]}
_ADR = ["adr", "add", "--project", "p", "--title", "t"]
_COMMANDS = {**_NOTE, "adr add": _ADR}


@pytest.fixture
def tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Tree:
    return make_tree(tmp_path, monkeypatch)


@pytest.fixture
def no_store(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("axon.store.session_store.SessionStore", forbidden("SessionStore"))


def _event(name: str) -> str:
    return "cli_" + name.replace(" ", "_")


@pytest.mark.parametrize("where", ["in the tree", "worktree outside"])
@pytest.mark.parametrize("name", sorted(_NOTE))
def test_note_refused_under_tree(name, where, tree, monkeypatch, no_store):
    repo = init_repo(tree.T / "repo")
    cwd = repo if where == "in the tree" else worktree(repo, tree.O / "wt")
    monkeypatch.chdir(cwd)

    result = runner.invoke(app, _NOTE[name])

    assert result.exit_code == 1, result.output
    assert result.stderr == f"restricted tree: axon {name} refused in {cwd}; nothing saved\n"
    # `session note` runs the `session` callback first, which prints its own line
    session = "Nenhuma sess\u00e3o ativa. Use: axon session --ctx <contexto>\n"
    assert result.stdout == ("" if name == "note" else session)
    assert refusals_bytes() is None
    assert skip_counts() == {_event(name): {"refused": 1}}


@pytest.mark.parametrize("extra", [[], ["--ctx", "work"]])
def test_adr_add_refused_before_prompts(extra, tree, monkeypatch, no_store):
    monkeypatch.setattr("typer.prompt", forbidden("a prompt"))
    monkeypatch.setattr("typer.confirm", forbidden("a confirmation"))
    cwd = tree.T / "x"
    cwd.mkdir()
    monkeypatch.chdir(cwd)

    result = runner.invoke(app, [*_ADR, *extra])

    assert result.exit_code == 1, result.exception or result.output
    assert result.stderr == f"restricted tree: axon adr add refused in {cwd}; nothing saved\n"
    assert skip_counts() == {"cli_adr_add": {"refused": 1}}


@pytest.mark.parametrize("name", sorted(_COMMANDS))
@pytest.mark.parametrize(
    "case", ["no identity", "git times out", "check raises", "no cwd", "outside", "client name"]
)
def test_order_unclear_and_outside(case, name, tree, monkeypatch, _identity_declared):
    monkeypatch.setattr("typer.prompt", lambda *_a, **_kw: "typed by a person")
    saved: list[str] = []

    class Store(Recorder):
        async def save_note(self, _note: Any) -> int:
            saved.append("note")
            return 1

        async def save_adr(self, _adr: Any) -> None:
            saved.append("adr")

    monkeypatch.setattr("axon.store.session_store.SessionStore", Store)
    args = list(_COMMANDS[name])

    if case == "no identity":
        _identity_declared.unlink()
        monkeypatch.chdir(tree.T)
        result = runner.invoke(app, args)
        assert result.exit_code == 1
        assert result.stderr.startswith("capture refused: ")
        assert "restricted tree" not in result.stderr
        assert refusals_bytes() is not None
        assert not skips_path().exists()
    elif case in ("outside", "client name"):
        if case == "client name" and name == "adr add":
            args[args.index("p")] = "client"
        result = runner.invoke(app, args)
        assert result.exit_code == 0, result.exception or result.output
        assert saved == ["adr" if name == "adr add" else "note"]
        assert not skips_path().exists()
        # the same command in the tree is the red half of this case
        monkeypatch.chdir(tree.T)
        assert runner.invoke(app, args).exit_code == 1
        assert len(saved) == 1
    else:
        if case == "git times out":
            def timeout(*_a: Any, **_kw: Any) -> Any:
                raise subprocess.TimeoutExpired("git", 5)

            monkeypatch.setattr(subprocess, "run", timeout)
        elif case == "check raises":
            monkeypatch.setattr("axon.identity.workspace_verdict", forbidden("x"))
        else:
            def gone() -> str:
                raise FileNotFoundError("gone")

            monkeypatch.setattr("axon.cli.pb.os.getcwd", gone)
        result = runner.invoke(app, args)
        assert result.exit_code == 1, result.output
        assert result.stderr.startswith(
            f"restricted tree: axon {name} refused (location unclear: "
        )
        assert result.stderr.endswith("); nothing saved\n") and result.stderr.count("\n") == 1
        assert saved == []
        assert skip_counts() == {_event(name): {"unclear": 1}}
        assert str(tree.O) not in result.stderr
