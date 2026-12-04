"""Containment on lexical and physical keys, and its unclear cases (F0.4b criteria 18, 24)."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from axon import identity
from axon.activity import importer
from axon.cli.pb import app
from axon.hooks import git_event
from tests._restricted_tree import (
    Mount,
    SyntheticMounts,
    Tree,
    call_tool,
    forbid_mcp_stores,
    forbidden,
    init_repo,
    is_tree_denial,
    make_tree,
    set_session_root,
    skip_counts,
    verdict,
)

_AS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0


@pytest.fixture
def tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Tree:
    return make_tree(tmp_path, monkeypatch)


def _loop(tree: Tree) -> Path:
    loop = tree.O / "loop"
    loop.mkdir()
    (loop / "a").symlink_to(loop / "b")
    (loop / "b").symlink_to(loop / "a")
    return loop / "a"


# name: (path, expected); the root is T unless the case sets another
_ALIASES = {
    "in the tree": ("<T>/x", "IN"),
    "the tree": ("<T>", "IN"),
    "link inside pointing out": ("<T>/link", "IN"),
    "link outside pointing in": ("<O>/link/y", "IN"),
    "dots inside": ("<T>/../client/repo", "IN"),
    "dots into the tree": ("<O>/../client/x", "IN"),
    "dots through a link": ("<O>/link/../y", "IN"),
    "doubled leading slash": ("/<T>/x", "IN"),
    "sibling with a longer name": ("<T>-other/x", "OUT"),
    "missing below the tree": ("<T>/missing/x", "IN"),
    "missing outside": ("<O>/missing/x", "OUT"),
    "below a file outside": ("<O>/file/x", "OUT"),
    "case variant of the tree": ("<CASE>/repo", "UNCLEAR"),
    "empty": ("", "OUT"),
}


@pytest.mark.parametrize("name", _ALIASES)
def test_posix_aliases(name: str, tree: Tree):
    path, expected = _ALIASES[name]
    (tree.O / "x").mkdir()
    (tree.T / "x").mkdir()
    (tree.T / "link").symlink_to(tree.O / "x")
    (tree.O / "link").symlink_to(tree.T / "x")
    (tree.O / "file").write_text("x", encoding="utf-8")
    Path(f"{tree.T}-other").mkdir()
    variant = tree.T.with_name("CLIENT")
    (variant / "repo").mkdir(parents=True)

    location = tree.format(path).replace("<CASE>", str(variant))

    if expected != "OUT":
        assert importer.is_restricted(location) is True
    assert identity.containment(location) is verdict(expected)
    if location:
        assert importer.is_restricted(location) is (expected != "OUT")


@pytest.mark.parametrize("root", ["{tmp}/employer", "~/employer"])
def test_posix_aliases_of_a_missing_root(root: str, tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("AXON_RESTRICTED_ROOT", root.format(tmp=tmp_path))

    assert identity.containment(tmp_path / "employer" / "x") is verdict("IN")
    assert identity.containment(tmp_path / "other") is verdict("OUT")


_UNCLEAR = [
    "a path", "a root", "b nul path", "b nul root", "b surrogate path", "b surrogate root",
    "c locked", "c dangling", "d commonpath", "e relative without cwd",
    "f mount evidence", "g filesystem", "h user path", "h user root",
]


@pytest.mark.parametrize("case", _UNCLEAR)
def test_unclear_cases(case: str, tree: Tree, monkeypatch: pytest.MonkeyPatch):
    location: str = str(tree.O / "x")
    if case == "a path":
        location = str(_loop(tree))
    elif case == "a root":
        monkeypatch.setattr(importer, "RESTRICTED_ROOT", _loop(tree))
    elif case == "b nul path":
        location = f"{tree.O}/x\x00"
    elif case == "b nul root":
        monkeypatch.setattr(importer, "RESTRICTED_ROOT", f"{tree.T}/x\x00")
    elif case == "b surrogate path":
        location = f"{tree.O}/x\ud800"
    elif case == "b surrogate root":
        monkeypatch.setattr(importer, "RESTRICTED_ROOT", f"{tree.T}/x\ud800")
    elif case == "c locked":
        if _AS_ROOT:
            pytest.skip("root reads a directory of mode 000")
        locked = tree.O / "locked"
        (locked / "x").mkdir(parents=True)
        locked.chmod(0)
        location = str(locked / "x")
    elif case == "c dangling":
        (tree.O / "dangling").symlink_to(tree.T / "missing")
        location = str(tree.O / "dangling")
    elif case == "d commonpath":
        def mixed(*_a: Any) -> str:
            raise ValueError("cannot mix")

        monkeypatch.setattr(identity.posixpath, "commonpath", mixed)
    elif case == "e relative without cwd":
        def gone() -> str:
            raise FileNotFoundError("gone")

        monkeypatch.setattr(os, "getcwd", gone)
        location = "x"
    elif case == "f mount evidence":
        SyntheticMounts(monkeypatch, Mount(str(tree.O), 30))
    elif case == "g filesystem":
        SyntheticMounts(monkeypatch, fstype="vfat")
    elif case == "h user path":
        location = "~no_such_user_f04b/x"
    else:
        monkeypatch.setenv("AXON_RESTRICTED_ROOT", "~no_such_user_f04b/tree")

    try:
        found = identity.containment(location)
        workspace = identity.workspace_verdict(location)
        restricted = importer.is_restricted(location)
    finally:
        if case == "c locked":
            (tree.O / "locked").chmod(0o700)

    assert found is verdict("UNCLEAR")
    assert workspace is verdict("UNCLEAR")
    assert restricted is True


@pytest.mark.parametrize("surface", ["mcp", "git hook", "importer", "activity import"])
def test_unclear_refuses_on_each_surface(
    surface: str, tree: Tree, monkeypatch: pytest.MonkeyPatch, capsys
):
    loop = _loop(tree)
    repo = init_repo(tree.O / "repo")
    monkeypatch.chdir(repo)
    if surface == "mcp":
        forbid_mcp_stores(monkeypatch)
        set_session_root(monkeypatch, repo)

        outcome = asyncio.run(call_tool("axon_capture", {"summary": "s", "repo": str(loop)}))

        assert is_tree_denial(outcome, "unproven"), outcome
        assert skip_counts() == {"mcp_write": {"unclear": 1}}
    elif surface == "git hook":
        monkeypatch.setattr(git_event, "_default_store", forbidden("the store"))
        monkeypatch.setenv("GIT_DIR", str(loop))

        assert git_event.main(["commit"]) == 0

        err = capsys.readouterr().err
        assert err.startswith("[axon] git hook: restricted tree check unclear, skipped (")
        assert err.endswith(")\n") and err.count("\n") == 1
        assert skip_counts() == {"git_commit": {"unclear": 1}}
    elif surface == "importer":
        assert importer.is_restricted(str(loop)) is True
        assert identity.workspace_verdict(loop) is verdict("UNCLEAR")
    else:
        _import_without_a_workspace(tree, monkeypatch)


def _import_without_a_workspace(tree: Tree, monkeypatch: pytest.MonkeyPatch) -> None:
    class Repository:
        def __init__(self, **_kw: Any) -> None: ...

        async def ensure_schema(self) -> None: ...

        async def get_session(self, _session_id: str) -> None: ...

        async def close(self) -> None: ...

    class Service:
        def __init__(self, _repo: Any) -> None: ...

        async def import_events(self, lines: list[str]) -> Any:
            assert lines == [], "an event of an unclear workspace was imported"
            return type("R", (), {"stored": 0, "warnings": []})()

    monkeypatch.setattr("axon.store.pg_activity_repository.PostgresActivityRepository", Repository)
    monkeypatch.setattr("axon.activity.service.ActivityService", Service)
    event = {
        "event_id": "e", "schema_version": 1, "harness": "claude-code", "source_id": "s",
        "session_id": "s", "occurred_at": "2026-09-15T00:00:00+00:00",
        "ingested_at": "2026-09-15T00:00:01+00:00", "kind": "message",
        "content": {"text": "hello"}, "coverage": "complete-observable", "redactions": [],
    }
    export = tree.O / "events.jsonl"
    export.write_text(json.dumps(event) + "\n", encoding="utf-8")

    result = CliRunner().invoke(
        app,
        ["activity", "import", "--harness", "claude-code", "--path", str(export),
         "--workspace", "~nosuchuser_f04b/x"],
    )

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["skipped"] == {"restricted cwd": 1}
