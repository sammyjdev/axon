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
    monkeypatch.setattr("axon.store.session_store.SessionStore", forbidden("SessionStore"))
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


_NEEDS_SH = pytest.mark.skipif(shutil.which("sh") is None, reason="needs a POSIX shell")
_MESSAGE = ("-m", "arch: a made-up choice", "-m", "Lesson: a made-up lesson")


def _mono(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Tree, Path]:
    """The repository `O/mono` holding T = `mono/client`; hooks not installed yet."""
    tree = make_tree(tmp_path, monkeypatch)
    repo = init_repo(tree.O / "mono")
    monkeypatch.setenv("AXON_RESTRICTED_ROOT", str(repo / "client"))
    # a capture that got through must not need a database to be seen
    monkeypatch.setenv("AXON_PG_URL", "postgresql://x:x@127.0.0.1:1/none")
    (repo / "client" / "x").mkdir(parents=True)
    (repo / "other").mkdir()
    return tree, repo


def _run(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """git as a person runs it, its hooks' stderr kept."""
    # S603: argv list, no shell; every argument comes from this test
    # https://docs.astral.sh/ruff/rules/subprocess-without-shell-equals-true/
    done = subprocess.run(  # noqa: S603
        ["git", *args], cwd=cwd, capture_output=True, text=True, timeout=60  # noqa: S607
    )
    assert done.returncode == 0, done.stderr
    return done


def _change(repo: Path, name: str) -> None:
    (repo / name).write_text(f"{name}\n", encoding="utf-8")
    git(repo, "add", name)


def _assert_one_skip(
    done: subprocess.CompletedProcess[str], event: str, *folders: Path, count: int = 1
) -> None:
    assert done.stderr.splitlines().count(_SKIPPED.strip()) == 1, done.stderr
    assert skip_counts() == {event: {"skipped": count}}
    assert lesson_drafts() == []
    for folder in folders:
        assert not (folder / ".axon" / "context.md").exists()


@_NEEDS_SH
@pytest.mark.parametrize("event", ["commit", "post-merge"])
def test_commit_from_restricted_subfolder_is_skipped(event, tmp_path, monkeypatch):
    _, repo = _mono(tmp_path, monkeypatch)
    if event == "commit":
        command = ("commit", "-q", "--allow-empty", *_MESSAGE)
    else:
        git(repo, "checkout", "-q", "-b", "side")
        git(repo, "commit", "-q", "--allow-empty", *_MESSAGE)
        git(repo, "checkout", "-q", "main")
        command = ("merge", "-q", "--ff-only", "side")
    install_hooks(repo, partition="personal")

    done = _run(repo / "client" / "x", *command)

    _assert_one_skip(done, f"git_{event.replace('-', '_')}", repo)


def _clone(repo: Path, path: Path) -> Path:
    git(repo.parent, "clone", "-q", str(repo), str(path))
    git(path, "config", "user.name", "t")
    git(path, "config", "user.email", "t@example.invalid")
    git(path, "config", "commit.gpgsign", "false")
    return path


@_NEEDS_SH
@pytest.mark.parametrize(
    "case",
    ["pull", "pull-rebase", "bang-alias", "commit-root", "commit-other",
     "worktree-elsewhere", "tree-in-worktree", "git-dir-from-elsewhere"],
)
def test_repository_holding_tree_is_skipped(case, tmp_path, monkeypatch):
    tree, repo = _mono(tmp_path, monkeypatch)
    inside = repo / "client" / "x"
    event, folders = "git_commit", [repo]
    commit = ("commit", "-q", "--allow-empty", *_MESSAGE)

    if case == "pull":
        clone = _clone(repo, tree.O / "clone")
        git(clone, *commit)
        install_hooks(repo, partition="personal")
        done = _run(inside, "pull", "-q", "--ff-only", str(clone), "main")
        event = "git_post_merge"
    elif case == "pull-rebase":
        clone = _clone(repo, tree.O / "clone")
        _change(clone, "upstream.txt")
        git(clone, "commit", "-q", "-m", "chore: upstream")
        _change(repo, "local.txt")
        git(repo, "commit", "-q", *_MESSAGE)
        install_hooks(repo, partition="personal")
        done = _run(inside, "pull", "-q", "--rebase", str(clone), "main")
    elif case == "bang-alias":
        git(repo, "config", "alias.ci", "!git commit")
        install_hooks(repo, partition="personal")
        done = _run(inside, "ci", "-q", "--allow-empty", *_MESSAGE)
    elif case in ("commit-root", "commit-other"):
        install_hooks(repo, partition="personal")
        done = _run(repo if case == "commit-root" else repo / "other", *commit)
    elif case == "worktree-elsewhere":
        wt = worktree(repo, tree.O / "wt")
        install_hooks(repo, partition="personal")
        done = _run(wt, *commit)
        folders.append(wt)
    elif case == "tree-in-worktree":
        repo = init_repo(tree.O / "mono2")
        wt = worktree(repo, tree.O / "wt2")
        (wt / "client").mkdir()
        monkeypatch.setenv("AXON_RESTRICTED_ROOT", str(wt / "client"))
        install_hooks(repo, partition="personal")
        done = _run(repo, *commit)
        folders = [repo, wt]
    else:
        elsewhere = tree.O / "elsewhere"
        elsewhere.mkdir()
        install_hooks(repo, partition="personal")
        done = _run(elsewhere, f"--git-dir={repo / '.git'}", "--work-tree=.", *commit)
        folders.append(elsewhere)

    _assert_one_skip(done, event, *folders)


@_NEEDS_SH
def test_later_rebase_of_skipped_commit_is_skipped(tmp_path, monkeypatch):
    _, repo = _mono(tmp_path, monkeypatch)
    install_hooks(repo, partition="personal")
    _change(repo, "local.txt")
    first = _run(repo / "client" / "x", "commit", "-q", *_MESSAGE)
    _assert_one_skip(first, "git_commit", repo)

    done = _run(repo, "rebase", "-q", "--force-rebase", "HEAD~1")

    _assert_one_skip(done, "git_commit", repo, count=2)


@_NEEDS_SH
@pytest.mark.parametrize("case", ["listing-fails", "separate-unset", "separate-set"])
def test_unproven_worktrees_are_skipped(case, tmp_path, monkeypatch, capsys):
    tree, repo = _mono(tmp_path, monkeypatch)
    if case != "separate-set":
        monkeypatch.setenv("AXON_RESTRICTED_ROOT", str(tree.T))

    if case == "listing-fails":
        signal_commit(repo)
        real = subprocess.run

        def listing_fails(argv: Any, *args: Any, **kwargs: Any) -> Any:
            if "worktree" in argv and "list" in argv:
                return subprocess.CompletedProcess(argv, 128, "", "fatal: made up")
            return real(argv, *args, **kwargs)

        monkeypatch.setattr(subprocess, "run", listing_fails)
        monkeypatch.chdir(repo)
        assert git_event.main(["commit"]) == 0
        err = capsys.readouterr().err
    else:
        install_hooks(repo, partition="personal")
        # the hooks move with the git directory; `repo/.git` becomes a link to it
        git(repo, "init", "-q", f"--separate-git-dir={tree.O / 'sep.git'}")
        if case == "separate-set":
            git(repo, "config", "core.worktree", str(repo))
        wt = worktree(repo, tree.O / "wt")
        err = _run(wt, "commit", "-q", "--allow-empty", *_MESSAGE).stderr

    lines = [line for line in err.splitlines() if line.startswith("[axon]")]
    assert len(lines) == 1, err
    if case == "separate-set":
        assert lines == [_SKIPPED.strip()]
        assert skip_counts() == {"git_commit": {"skipped": 1}}
    else:
        assert lines[0].startswith(_UNCLEAR), err
        assert skip_counts() == {"git_commit": {"unclear": 1}}
    assert lesson_drafts() == []
    assert not (repo / ".axon" / "context.md").exists()


@_NEEDS_SH
def test_other_repository_is_captured(tmp_path, monkeypatch):
    tree, repo = _mono(tmp_path, monkeypatch)
    solo = init_repo(tree.O / "solo")
    install_hooks(solo, partition="personal")
    install_hooks(repo, partition="personal")
    _change(solo, "solo.txt")

    done = _run(solo, "commit", "-q", *_MESSAGE)

    assert "restricted tree" not in done.stderr
    assert skip_counts() == {}
    assert len(lesson_drafts()) == 1

    # with no restricted root, the repository that held T is captured, and not asked
    monkeypatch.setenv("AXON_RESTRICTED_ROOT", "none")
    _change(repo, "mono.txt")
    done = _run(repo, "commit", "-q", *_MESSAGE)
    assert "restricted tree" not in done.stderr
    assert len(lesson_drafts()) == 2

    asked: list[list[str]] = []
    real = subprocess.run

    def record(argv: Any, *args: Any, **kwargs: Any) -> Any:
        asked.append(list(argv))
        return real(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", record)
    monkeypatch.chdir(repo)
    assert git_event.main(["commit"]) == 0
    assert asked, "setup: the hook asks git for the commit"
    assert not [argv for argv in asked if "worktree" in argv]
    assert skip_counts() == {}
