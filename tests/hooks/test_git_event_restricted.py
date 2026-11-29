"""Git hooks skip under the restricted tree (F0.4b criteria 2-6)."""

from __future__ import annotations

import asyncio
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from axon.hooks import git_event
from axon.hooks.git_installer import install_hooks
from tests._restricted_tree import (
    Recorder,
    Tree,
    forbidden,
    git,
    init_repo,
    lesson_drafts,
    make_tree,
    pull_signal_commit,
    refusals_bytes,
    signal_commit,
    skip_counts,
    skips_path,
    worktree,
)

_SKIPPED = "[axon] git hook: restricted tree, skipped\n"
_UNCLEAR = "[axon] git hook: restricted tree check unclear, skipped ("


@pytest.fixture
def tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Tree:
    return make_tree(tmp_path, monkeypatch)


@pytest.fixture
def no_store(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(git_event, "SessionStore", forbidden("SessionStore"))
    monkeypatch.setattr(git_event, "_default_store", forbidden("the store"))


def _assert_skipped(capsys, event: str, *repos: Path) -> None:
    assert lesson_drafts() == []
    assert capsys.readouterr().err == _SKIPPED
    assert skip_counts() == {event: {"skipped": 1}}
    assert refusals_bytes() is None
    for repo in repos:
        assert not (repo / ".axon" / "context.md").exists()


def test_commit_under_tree_is_skipped(tree, monkeypatch, no_store, capsys):
    repo = init_repo(tree.T / "repo")
    signal_commit(repo)
    monkeypatch.chdir(repo)

    assert git_event.main(["commit"]) == 0

    _assert_skipped(capsys, "git_commit", repo)


def test_post_merge_under_tree_is_skipped(tree, monkeypatch, no_store, capsys):
    repo = init_repo(tree.T / "repo")
    pull_signal_commit(repo)
    monkeypatch.chdir(repo)

    assert git_event.main(["post-merge"]) == 0

    _assert_skipped(capsys, "git_post_merge", repo)


@pytest.mark.parametrize("event", ["commit", "post-merge"])
def test_worktree_outside_tree_of_restricted_repo_is_skipped(
    event, tree, monkeypatch, no_store, capsys
):
    repo = init_repo(tree.T / "repo")
    signal_commit(repo)
    wt = worktree(repo, tree.O / "wt")
    monkeypatch.chdir(wt)

    assert git_event.main([event]) == 0

    _assert_skipped(capsys, f"git_{event.replace('-', '_')}", repo, wt)


@pytest.mark.parametrize("variable", ["GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE"])
def test_inherited_git_dir_under_tree_is_skipped(variable, tree, monkeypatch, no_store, capsys):
    repo = init_repo(tree.T / "repo")
    signal_commit(repo)
    outside = init_repo(tree.O / "repo")
    signal_commit(outside)
    monkeypatch.chdir(outside)
    value = repo if variable == "GIT_WORK_TREE" else repo / ".git"
    if variable == "GIT_COMMON_DIR":
        # relative, so it must be resolved against the cwd
        monkeypatch.setenv(variable, "../../client/repo/.git")
    else:
        monkeypatch.setenv(variable, str(value))

    assert git_event.main(["commit"]) == 0

    _assert_skipped(capsys, "git_commit", repo, outside)


@pytest.mark.parametrize(
    "case",
    ["no identity", "unknown event", "handler called directly", "scan called directly",
     "check raises", "check unclear", "store fails outside", "not a repository"],
)
def test_order_shared_check_and_fail_closed(
    case, tree, monkeypatch, capsys, _identity_declared
):
    repo = init_repo(tree.T / "repo")
    signal_commit(repo)
    outside = init_repo(tree.O / "repo")
    signal_commit(outside)
    monkeypatch.chdir(repo)
    monkeypatch.setattr(git_event, "_default_store", forbidden("the store"))

    if case == "no identity":
        _identity_declared.unlink()
        assert git_event.main(["commit"]) == 0
        err = capsys.readouterr().err
        assert err.startswith("[axon] capture refused: ") and err.count("\n") == 1
        assert err.endswith("(identity_missing). Run: axon bootstrap --identity\n")
        assert not skips_path().exists()
        # and with one, the hook gets as far as the skip line
        _identity_declared.write_text(
            'version = 1\nstore = "default"\ndeclared_at = "2026-01-01T00:00:00Z"\n\n'
            '[gates]\nrestricted_root = "none"\nwork_projects = []\n',
            encoding="utf-8",
        )
        assert git_event.main(["commit"]) == 0
        assert capsys.readouterr().err == _SKIPPED
    elif case == "unknown event":
        assert git_event.main(["push"]) == 0
        assert capsys.readouterr().err == ""
        assert not skips_path().exists()
    elif case == "handler called directly":
        monkeypatch.chdir(outside)
        assert asyncio.run(git_event.on_commit(cwd=repo)) is None
        _assert_skipped(capsys, "git_commit", repo)
    elif case == "scan called directly":
        pull_signal_commit(repo)
        monkeypatch.chdir(outside)
        assert asyncio.run(git_event._scan_pulled_range(cwd=repo)) is None
        _assert_skipped(capsys, "git_post_merge", repo)
    elif case in ("check raises", "check unclear"):
        monkeypatch.chdir(outside)

        def verdict(*_a: Any, **_kw: Any) -> Any:
            if case == "check raises":
                raise RuntimeError("x")
            from axon.identity import Containment

            return Containment.UNCLEAR

        monkeypatch.setattr(git_event, "workspace_verdict", verdict)
        assert git_event.main(["commit"]) == 0
        err = capsys.readouterr().err
        assert err.startswith(_UNCLEAR) and err.count("\n") == 1
        assert skip_counts() == {"git_commit": {"unclear": 1}}
        assert lesson_drafts() == []
    elif case == "store fails outside":
        monkeypatch.chdir(outside)
        assert git_event.main(["commit"]) == 0
        assert capsys.readouterr().err == ""
        assert len(lesson_drafts()) == 1, "setup: the capture must reach the store"
        _assert_a_fresh_hook_prints_nothing(outside, monkeypatch)
    else:
        plain = tree.O / "plain"
        plain.mkdir()
        _assert_a_fresh_hook_prints_nothing(plain, monkeypatch)
        monkeypatch.chdir(repo)
        assert git_event.main(["commit"]) == 0
        assert capsys.readouterr().err == _SKIPPED


def _assert_a_fresh_hook_prints_nothing(cwd: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """As git runs it: own process, no handler from the test runner, store down."""
    import subprocess
    import sys

    monkeypatch.setenv("AXON_PG_URL", "postgresql://x:x@127.0.0.1:1/none")
    for event in ("commit", "post-merge"):
        # S603: argv list, no shell; the interpreter running these tests
        # https://docs.astral.sh/ruff/rules/subprocess-without-shell-equals-true/
        done = subprocess.run(  # noqa: S603
            [sys.executable, "-m", "axon.hooks.git_event", event],
            cwd=cwd, capture_output=True, text=True, timeout=60,
        )
        assert (done.returncode, done.stderr) == (0, ""), event


@pytest.mark.parametrize("event", ["commit", "post-merge"])
def test_outside_tree_is_captured(event, tree, monkeypatch, capsys):
    repo = init_repo(tree.O / "repo")
    store = Recorder()
    if event == "commit":
        signal_commit(repo)
        assert asyncio.run(git_event.on_commit(store=store, cwd=repo)) == "dec-001"
    else:
        pull_signal_commit(repo)
        asyncio.run(git_event.on_post_merge(store=store, cwd=repo))

    assert store.writes == ["add_decision"]
    assert len(lesson_drafts()) == 1
    assert capsys.readouterr().err == ""
    assert not skips_path().exists()


def _run_git_from(event: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, folder: str):
    """A real `git commit` or `git merge` run from `mono/<folder>`; T is `mono/client`."""
    tree = make_tree(tmp_path, monkeypatch)
    repo = init_repo(tree.O / "mono")
    monkeypatch.setenv("AXON_RESTRICTED_ROOT", str(repo / "client"))
    # a capture that got through must not need a database to be seen
    monkeypatch.setenv("AXON_PG_URL", "postgresql://x:x@127.0.0.1:1/none")
    (repo / "client" / "x").mkdir(parents=True)
    (repo / "other").mkdir()
    message = ["-m", "arch: a made-up choice", "-m", "Lesson: a made-up lesson"]
    if event == "commit":
        command = ["git", "commit", "-q", "--allow-empty", *message]
    else:
        git(repo, "checkout", "-q", "-b", "side")
        git(repo, "commit", "-q", "--allow-empty", *message)
        git(repo, "checkout", "-q", "main")
        command = ["git", "merge", "-q", "--ff-only", "side"]
    install_hooks(repo)

    # S603: argv list, no shell; every argument comes from this test
    # https://docs.astral.sh/ruff/rules/subprocess-without-shell-equals-true/
    done = subprocess.run(  # noqa: S603
        command, cwd=repo / folder, capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stderr
    return repo, done


@pytest.mark.skipif(shutil.which("sh") is None, reason="needs a POSIX shell")
@pytest.mark.parametrize("event", ["commit", "post-merge"])
def test_commit_from_restricted_subfolder_is_skipped(event, tmp_path, monkeypatch):
    repo, done = _run_git_from(event, tmp_path, monkeypatch, "client/x")

    assert done.stderr.splitlines().count(_SKIPPED.strip()) == 1, done.stderr
    assert skip_counts() == {f"git_{event.replace('-', '_')}": {"skipped": 1}}
    assert lesson_drafts() == []
    assert not (repo / ".axon" / "context.md").exists()


@pytest.mark.skipif(shutil.which("sh") is None, reason="needs a POSIX shell")
@pytest.mark.parametrize("folder", [".", "other"])
def test_commit_outside_restricted_subfolder_is_captured(folder, tmp_path, monkeypatch):
    _, done = _run_git_from("commit", tmp_path, monkeypatch, folder)

    assert "restricted tree" not in done.stderr
    assert skip_counts() == {}
    assert len(lesson_drafts()) == 1
