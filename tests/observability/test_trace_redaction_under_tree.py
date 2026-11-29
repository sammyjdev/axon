"""A denied write leaves no client path in its trace (F0.4b criterion 21)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from axon.mcp import server
from axon.observability.traced_tool import _sha8
from tests._restricted_tree import (
    call_tool,
    is_tree_denial,
    make_tree,
    record_mcp_stores,
    set_session_root,
    skip_counts,
)


@pytest.mark.parametrize("case", ["repo in the tree", "session in the tree", "agent path"])
async def test_denied_call_has_no_path(case, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    tree = make_tree(tmp_path, monkeypatch)
    record_mcp_stores(monkeypatch)
    session = tree.T if case == "session in the tree" else tree.O
    set_session_root(monkeypatch, session)
    args = {"summary": "s", "repo": f"{tree.T}/repo"}
    if case == "session in the tree":
        args["repo"] = "client-x"
    elif case == "agent path":
        args["agent"] = f"{tree.T}/agent"

    outcome = await call_tool("axon_capture", args)

    assert is_tree_denial(outcome, "tree"), outcome
    text = server._TRACE_STORE.records_file.read_text(encoding="utf-8")
    assert str(tree.T) not in text
    assert str(session) not in text
    (invoke, *_) = server._TRACE_STORE.load_all()
    assert "repo" not in invoke.payload
    assert invoke.payload["repo_len"] == len(args["repo"])
    assert invoke.payload["repo_sha8"] == _sha8(args["repo"])


async def test_denied_call_has_no_path_in_project(tmp_path, monkeypatch):
    tree = make_tree(tmp_path, monkeypatch)
    record_mcp_stores(monkeypatch)
    set_session_root(monkeypatch, tree.T)

    await call_tool(
        "save_adr",
        {"project": "client-x", "title": "t", "context": "c", "decision": "d", "rationale": "r"},
    )

    (invoke, *_) = server._TRACE_STORE.load_all()
    assert "client-x" not in json.dumps(invoke.payload)
    assert invoke.payload["project_len"] == len("client-x")


async def test_allowed_call_unchanged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    tree = make_tree(tmp_path, monkeypatch)
    recorder = record_mcp_stores(monkeypatch)
    set_session_root(monkeypatch, tree.O)

    await call_tool("axon_capture", {"summary": "s", "repo": str(tree.O), "agent": "codex"})

    assert recorder.writes == ["add_decision"]
    (invoke, *_) = server._TRACE_STORE.load_all()
    assert invoke.payload == {
        "risk": "write", "summary_len": 1, "summary_sha8": _sha8("s"), "repo": str(tree.O),
        "files": None, "symbols": None, "agent": "codex",
    }


async def test_lone_surrogate_repo_is_refused_and_counted(tmp_path, monkeypatch):
    tree = make_tree(tmp_path, monkeypatch)
    recorder = record_mcp_stores(monkeypatch)
    set_session_root(monkeypatch, tree.O)

    outcome = await call_tool("axon_capture", {"summary": "s", "repo": "/x/\udcff"})

    assert is_tree_denial(outcome, "unproven"), outcome
    assert recorder.writes == []
    assert skip_counts() == {"mcp_write": {"unclear": 1}}

