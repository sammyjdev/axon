"""Which location the MCP server trusts for writes: Q1=A (F0.4b criterion 20)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from axon.mcp import server
from tests._restricted_tree import (
    Tree,
    call_tool,
    init_repo,
    is_tree_denial,
    load_session_root,
    make_tree,
    record_mcp_stores,
    skip_counts,
    skips_path,
    worktree,
)

_ARGS = {"summary": "s", "repo": "p"}

# AXON_SESSION_ROOT, CLAUDE_PROJECT_DIR, expected ("allow" or the denial's metadata)
_CASES = {
    "no variable": (None, None, "unproven"),
    "claude project outside": (None, "<O>/repo", "allow"),
    "explicit wins": ("<O>/repo", "<T>/repo", "allow"),
    "explicit is stripped": ("  <O>/repo  ", "<T>/repo", "allow"),
    "blank explicit falls back": ("   ", "<T>/repo", "tree"),
    "relative": ("rel/dir", None, "unproven"),
    "missing directory": ("<O>/missing", None, "unproven"),
    "a file": ("<O>/file", None, "unproven"),
    "in the tree": (None, "<T>/repo", "tree"),
    "contains the tree": (None, "<HOME>", "tree"),
    "worktree of a repo in the tree": (None, "<O>/wt", "tree"),
    "broken link": ("<O>/broken", None, "unproven"),
}


@pytest.fixture
def tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Tree:
    tree = make_tree(tmp_path, monkeypatch)
    worktree(init_repo(tree.T / "repo"), tree.O / "wt")
    init_repo(tree.O / "repo")
    (tree.O / "file").write_text("x", encoding="utf-8")
    (tree.O / "broken").mkdir()
    (tree.O / "broken" / ".git").write_text(f"gitdir: {tree.O}/gone\n", encoding="utf-8")
    return tree


async def _assert_outcome(expected: str, recorder: Any) -> None:
    outcome = await call_tool("axon_capture", _ARGS)
    if expected == "allow":
        assert recorder.writes == ["add_decision"], outcome
        assert not skips_path().exists()
    else:
        assert is_tree_denial(outcome, expected), outcome
        assert recorder.writes == []
        counted = "denied" if expected == "tree" else "unclear"
        assert skip_counts() == {"mcp_write": {counted: 1}}


@pytest.mark.parametrize("case", _CASES)
async def test_session_root_rule(case: str, tree: Tree, monkeypatch: pytest.MonkeyPatch):
    explicit, claude, expected = _CASES[case]
    for name, value in (("AXON_SESSION_ROOT", explicit), ("CLAUDE_PROJECT_DIR", claude)):
        if value is not None:
            monkeypatch.setenv(name, tree.format(value).replace("<HOME>", str(tree.O.parent)))
    recorder = record_mcp_stores(monkeypatch)
    server.load_session_root()

    await _assert_outcome(expected, recorder)


@pytest.mark.parametrize("tool_cwd", ["in the tree", "contains the tree"])
async def test_session_root_rule_judges_the_cwd_too(tool_cwd, tree, monkeypatch):
    monkeypatch.setenv("AXON_SESSION_ROOT", str(tree.O / "repo"))
    recorder = record_mcp_stores(monkeypatch)
    load_session_root()
    monkeypatch.chdir(tree.T if tool_cwd == "in the tree" else tree.T.parent)

    await _assert_outcome("tree", recorder)


async def test_session_root_rule_reads_the_environment_once(tree, monkeypatch):
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tree.T / "repo"))
    recorder = record_mcp_stores(monkeypatch)
    load_session_root()
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tree.O / "repo"))

    await _assert_outcome("tree", recorder)


async def test_session_root_rule_needs_the_server_start(tree, monkeypatch):
    monkeypatch.setenv("AXON_SESSION_ROOT", str(tree.O / "repo"))

    await _assert_outcome("unproven", record_mcp_stores(monkeypatch))


def test_session_root_rule_is_loaded_by_the_server_start(tree, monkeypatch):
    started: list[str] = []
    monkeypatch.setattr(server, "load_session_root", lambda: started.append("load"),
                        raising=False)
    monkeypatch.setattr(server.mcp, "run", lambda: started.append("run"))

    server.main()

    assert started == ["load", "run"]


async def test_session_root_rule_needs_none_without_a_tree(tree, monkeypatch):
    monkeypatch.setenv("AXON_RESTRICTED_ROOT", "none")
    recorder = record_mcp_stores(monkeypatch)

    await _assert_outcome("allow", recorder)


@pytest.mark.parametrize("turn", ["first", "second"])
async def test_state_does_not_leak(turn: str, tree: Tree, monkeypatch: pytest.MonkeyPatch):
    recorder = record_mcp_stores(monkeypatch)
    if turn == "first":
        monkeypatch.setenv("AXON_SESSION_ROOT", str(tree.T / "repo"))
        server.load_session_root()
        await _assert_outcome("tree", recorder)
    else:
        await _assert_outcome("unproven", recorder)
