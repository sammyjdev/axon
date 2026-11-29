"""One rule for "under the restricted tree" (F0.4b criterion 1)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from axon import identity
from axon.activity import importer
from tests._restricted_tree import Tree, init_repo, make_tree, verdict, worktree


@pytest.fixture
def tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Tree:
    tree = make_tree(tmp_path, monkeypatch)
    repo = init_repo(tree.T / "repo")
    (repo / "sub").mkdir()
    wt = worktree(repo, tree.O / "wt")
    (wt / "src").mkdir()
    (wt / "src" / "main.py").write_text("x", encoding="utf-8")
    init_repo(tree.O / "repo")
    (tree.O / "plain").mkdir()
    return tree


def _raise(error: Exception) -> Any:
    def call(*_a: Any, **_kw: Any) -> Any:
        raise error

    return call


# (location, base, expected); <T> and <O> stand for the two directories
_PLAIN = {
    "repo in T": ("<T>/repo/sub", None, "IN"),
    "T itself": ("<T>", None, "IN"),
    "worktree outside of a repo in T": ("<O>/wt", None, "IN"),
    "file in that worktree": ("<O>/wt/src/main.py", None, "IN"),
    "missing below that worktree": ("<O>/wt/missing/sub", None, "IN"),
    "relative with a base": ("wt", "<O>", "IN"),
    "repo outside": ("<O>/repo", None, "OUT"),
    "plain folder outside": ("<O>/plain", None, "OUT"),
    "missing folder outside": ("<O>/missing", None, "OUT"),
    # `/` has mounts below it, so nothing shows the missing part was not one
    "missing folder under the root directory": ("/nonexistent/proj", None, "UNCLEAR"),
}
_SPECIAL = (
    "worktree as ~/wt", "no git on PATH", "git times out", "git refuses", "inherited GIT_DIR",
    "root none", "root none with an override", "gates raise", "base and no cwd",
    "base through a symlink loop", "broken .git link", "below a broken .git link",
    "broken .git link removed", "dotted path through a link",
)


@pytest.mark.parametrize("case", [*_PLAIN, *_SPECIAL])
def test_rule(case: str, tree: Tree, monkeypatch: pytest.MonkeyPatch, _identity_declared: Path):
    base: str | None = None
    if case in _PLAIN:
        location, base, expected = _PLAIN[case]
    elif case == "worktree as ~/wt":
        monkeypatch.setenv("HOME", str(tree.O))
        location, expected = "~/wt", "IN"
    elif case == "no git on PATH":
        monkeypatch.setenv("PATH", str(tree.O / "plain"))
        location, expected = "<O>/plain", "UNCLEAR"
    elif case == "git times out":
        timeout = subprocess.TimeoutExpired("git", 5)
        monkeypatch.setattr(subprocess, "run", _raise(timeout))
        location, expected = "<O>/plain", "UNCLEAR"
    elif case == "git refuses":
        refused = subprocess.CompletedProcess([], 128, "", "fatal: detected dubious ownership")
        monkeypatch.setattr(subprocess, "run", lambda *_a, **_kw: refused)
        location, expected = "<O>/plain", "UNCLEAR"
    elif case == "inherited GIT_DIR":
        monkeypatch.setenv("GIT_DIR", str(tree.T / "repo" / ".git"))
        monkeypatch.setenv("GIT_WORK_TREE", ".")
        location, expected = "<O>/repo", "OUT"
    elif case == "root none":
        monkeypatch.setenv("AXON_RESTRICTED_ROOT", "none")
        monkeypatch.setattr(subprocess, "run", _raise(AssertionError("git was called")))
        location, expected = "<T>/repo", "OUT"
    elif case == "root none with an override":
        monkeypatch.delenv("AXON_RESTRICTED_ROOT")
        monkeypatch.setattr(importer, "RESTRICTED_ROOT", tree.T)
        location, expected = "<T>/repo", "IN"
    elif case == "gates raise":
        monkeypatch.setattr(identity, "resolve_gates", _raise(RuntimeError("no gates")))
        location, expected = "<O>/plain", "UNCLEAR"
    elif case == "base and no cwd":
        monkeypatch.setattr(os, "getcwd", _raise(FileNotFoundError("gone")))
        location, base, expected = "wt", "<O>", "IN"
    elif case == "base through a symlink loop":
        loop = tree.O / "loop"
        loop.mkdir()
        (loop / "a").symlink_to(loop / "b")
        (loop / "b").symlink_to(loop / "a")
        location, base, expected = "wt", "<O>/loop/a", "UNCLEAR"
    elif case == "dotted path through a link":
        # the kernel reads O/deep/../repo as T/repo, whatever the text suggests
        (tree.T / "deep").mkdir()
        (tree.O / "deep").symlink_to(tree.T / "deep")
        location, expected = "<O>/deep/../repo", "IN"
    else:
        broken = tree.O / "broken"
        (broken / "sub").mkdir(parents=True)
        (broken / ".git").write_text(f"gitdir: {tree.O}/gone/.git/worktrees/x\n", encoding="utf-8")
        location, expected = "<O>/broken", "UNCLEAR"
        if case == "below a broken .git link":
            location = "<O>/broken/sub"
        elif case == "broken .git link removed":
            (broken / ".git").unlink()
            expected = "OUT"

    found = identity.workspace_verdict(
        tree.format(location), base=None if base is None else tree.format(base)
    )
    restricted = identity.workspace_is_restricted(
        tree.format(location), base=None if base is None else tree.format(base)
    )

    assert found is verdict(expected)
    assert restricted is (expected != "OUT")


_REDIRECTING = (
    "GIT_DIR", "GIT_WORK_TREE", "GIT_CONFIG_COUNT", "GIT_CONFIG_KEY_0", "GIT_CONFIG_VALUE_0",
)


def test_clean_git_env(monkeypatch):
    from axon.store.pending import clean_git_env

    for name in _REDIRECTING:
        monkeypatch.setenv(name, "x")
    monkeypatch.setenv("GIT_AUTHOR_NAME", "kept")

    env = clean_git_env()

    assert not set(_REDIRECTING) & env.keys()
    assert (env["GIT_AUTHOR_NAME"], env["LC_ALL"]) == ("kept", "C")


def test_both_git_callers_use_the_clean_env(tmp_path, monkeypatch):
    from axon import identity
    from axon.store import pending

    seen = []

    def run(command, **kwargs):
        seen.append(kwargs["env"])
        return subprocess.CompletedProcess(command, 0, "answer\n", "")

    monkeypatch.setattr(pending, "clean_git_env", lambda: {"MARK": "1"})
    monkeypatch.setattr(subprocess, "run", run)

    pending._run_git(tmp_path, "rev-parse", "--git-dir")
    identity._git_location(str(tmp_path), "--show-toplevel")

    assert seen == [{"MARK": "1"}] * 2
