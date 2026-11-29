"""Real bind mounts in a private namespace (F0.4b criterion 29).

Run by the CI job `mount-containment-native`, which allows the namespace; the
full-suite job deselects exactly these three tests. They never skip: a machine
that refuses the namespace fails them. No host mount is touched: the child's
mounts disappear with it.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from tests._restricted_tree import (
    REASON_TREE,
    WRITE_TOOLS,
    Tree,
    init_repo,
    make_tree,
    pull_signal_commit,
)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_CHILD = Path(__file__).with_name("mount_child.py")
_CLI = ("note", "session note", "adr add")


def _run(
    tree: Tree, *, cwd: Path, root: Path, binds: list[tuple[Path, Path]]
) -> dict[str, Any]:
    opening = tree.O / "opening"
    opening.mkdir(exist_ok=True)
    plan = {
        "parent_namespace": os.readlink("/proc/self/ns/mnt"),
        "binds": [[str(source), str(target)] for source, target in binds],
        "cwd": str(cwd), "root": str(root), "opening": str(opening),
        "vault": str(tree.O.parent / "vault"),
    }
    plan_file = tree.O.parent / "plan.json"
    plan_file.write_text(json.dumps(plan), encoding="utf-8")
    # S603/S607: argv list, no shell; every argument comes from this test
    # https://docs.astral.sh/ruff/rules/subprocess-without-shell-equals-true/
    done = subprocess.run(  # noqa: S603
        ["unshare", "--user", "--map-root-user", "--mount", "--propagation", "private",  # noqa: S607
         sys.executable, str(_CHILD), str(plan_file)],
        capture_output=True, text=True, timeout=300,
        env={
            **os.environ,
            "PYTHONPATH": os.pathsep.join(
                p for p in (str(_REPO_ROOT), os.environ.get("PYTHONPATH", "")) if p
            ),
        },
    )
    if done.returncode != 0:
        raise RuntimeError(f"setup failed (exit {done.returncode}): {done.stderr[-3000:]}")
    return json.loads(done.stdout.splitlines()[-1])


def _captured(found: dict[str, Any], reason: str) -> dict[str, Any]:
    """Every surface that did not refuse as unclear, with what it did instead."""
    wrong = {}
    line = f"[axon] git hook: restricted tree check unclear, skipped ({reason})\n"
    for event in ("commit", "post-merge"):
        if found[event] != {"exit": 0, "err": line, "writes": [], "drafts": 0}:
            wrong[event] = found[event]
    for name in _CLI:
        line = f"restricted tree: axon {name} refused (location unclear: {reason}); nothing saved\n"
        if found[name] != {"exit": 1, "err": line, "writes": [], "prompts": 0}:
            wrong[name] = found[name]
    denied = {"reason": REASON_TREE, "restricted": "unproven", "writes": []}
    for tool in WRITE_TOOLS:
        if found[f"mcp {tool}"] != denied:
            wrong[f"mcp {tool}"] = found[f"mcp {tool}"]
    if found["is_restricted"] is not True:
        wrong["is_restricted"] = found["is_restricted"]
    for shape in ("claude", "codex"):
        seen = found[f"transcript {shape}"]
        if (seen["restricted"], seen["skipped"], seen["writes"]) != (True, "restricted cwd", []):
            wrong[f"transcript {shape}"] = seen
    if found["files"] or found["refusals"]:
        wrong["files"] = found["files"]
    return wrong


_COUNTS = {
    "git_commit": {"unclear": 1}, "git_post_merge": {"unclear": 1},
    "cli_note": {"unclear": 1}, "cli_session_note": {"unclear": 1},
    "cli_adr_add": {"unclear": 1}, "mcp_write": {"unclear": len(WRITE_TOOLS)},
}


def _tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Tree:
    tree = make_tree(tmp_path, monkeypatch)
    pull_signal_commit(init_repo(tree.T / "repo"))
    return tree


def test_bind_alias_denies_each_surface(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    tree = _tree(tmp_path, monkeypatch)
    alias = tree.O / "alias"
    alias.mkdir()

    found = _run(tree, cwd=alias, root=tree.T, binds=[(tree.T / "repo", alias)])

    assert _captured(found, "mount_separate") == {}
    assert [found[f"transcript {s}"]["opening"] for s in ("claude", "codex")] == [False, False]
    assert found["counts"] == _COUNTS


def test_nested_alias_and_reverse_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    nested, reverse = tmp_path / "nested", tmp_path / "reverse"
    nested.mkdir()
    reverse.mkdir()

    # a repository outside with the tree bound below it
    tree = _tree(nested, monkeypatch)
    parent = tree.O / "parent"
    pull_signal_commit(init_repo(parent))
    (parent / ".git" / "info" / "exclude").write_text("alias\n", encoding="utf-8")
    (parent / "alias").mkdir()
    below = _run(tree, cwd=parent, root=tree.T, binds=[(tree.T / "repo", parent / "alias")])
    below_captured = _captured(below, "mount_below")

    # the configured root is itself a bind of the directory the work runs in
    tree = _tree(reverse, monkeypatch)
    root_alias = tree.O / "root"
    root_alias.mkdir()
    (tree.O / "opening").mkdir()
    for path in (Path(os.environ["AXON_ENGINE"]) / "data").glob("privacy-skips.json"):
        path.unlink()
    turned = _run(tree, cwd=tree.T / "repo", root=root_alias, binds=[(tree.T, root_alias)])
    # its opening directory contains the bind's mount point's parent only by name
    turned_captured = _captured(turned, "mount_separate")

    assert (below_captured, turned_captured) == ({}, {})
    assert below["counts"] == _COUNTS
    assert turned["counts"] == _COUNTS


def test_disjoint_same_mount_control(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    tree = _tree(tmp_path, monkeypatch)
    repo = tree.O / "repo"
    pull_signal_commit(init_repo(repo))
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "alias").mkdir(parents=True)

    found = _run(
        tree, cwd=repo, root=tree.T, binds=[(tree.T / "repo", elsewhere / "alias")]
    )

    for event in ("commit", "post-merge"):
        assert (found[event]["writes"], found[event]["drafts"]) == (["add_decision"], 1), found
    for name, write in zip(_CLI, ("save_note", "save_note", "save_adr"), strict=True):
        assert (found[name]["exit"], found[name]["writes"]) == (0, [write]), found[name]
    for tool in WRITE_TOOLS:
        assert found[f"mcp {tool}"]["reason"] is None, found[f"mcp {tool}"]
    assert found["mcp axon_capture"]["writes"] == ["add_decision"]
    assert found["is_restricted"] is False
    for shape in ("claude", "codex"):
        seen = found[f"transcript {shape}"]
        assert (seen["restricted"], seen["skipped"]) == (False, None), seen
        assert seen["writes"] == ["ingest_batch"], seen
    assert found["counts"] == {} and found["refusals"] is False
