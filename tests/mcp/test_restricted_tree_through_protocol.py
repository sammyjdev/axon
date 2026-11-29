"""MCP write tools are denied under the restricted tree (F0.4b criteria 11-13, 15)."""

from __future__ import annotations

import ast
import inspect
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from axon.identity import Containment
from axon.mcp import server
from axon.observability.trace_store import TraceStore
from axon.observability.traced_tool import mcp_write_verdict, traced_tool
from axon.policy.core import PolicyDenied, PolicyRegistry
from tests._restricted_tree import (
    READ_TOOLS,
    REASON_TREE,
    WRITE_TOOLS,
    Tree,
    call_tool,
    forbid_mcp_stores,
    init_repo,
    is_tree_denial,
    make_tree,
    patch_write_verdict,
    record_mcp_stores,
    refusals_bytes,
    set_session_root,
    skip_counts,
    skips_path,
    verdict,
    worktree,
)


@pytest.fixture
def tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Tree:
    tree = make_tree(tmp_path, monkeypatch)
    worktree(init_repo(tree.T / "repo"), tree.O / "wt")
    return tree


@pytest.mark.parametrize("location", ["<T>/repo", "<O>/wt"])
@pytest.mark.parametrize("tool", sorted(WRITE_TOOLS))
async def test_write_tools_denied_under_tree(tool, location, tree, monkeypatch):
    forbid_mcp_stores(monkeypatch)
    set_session_root(monkeypatch, tree.format(location))

    outcome = await call_tool(tool, WRITE_TOOLS[tool])

    assert is_tree_denial(outcome, "tree"), outcome
    error = server._TRACE_STORE.load_all()[-1]
    assert (error.stage, error.payload["reason_code"]) == ("error", REASON_TREE)
    assert refusals_bytes() is None
    assert skip_counts() == {"mcp_write": {"denied": 1}}
    assert not list(tree.O.rglob("context.md")) and not list(tree.O.rglob("handoffs"))


_REPO_TOOLS = (
    "axon_session_start", "axon_record_outcome", "axon_capture", "axon_handoff",
    "axon_capture_event",
)
_REPOS = {
    "plain": "<T>/repo",
    "padded": "  <T>/repo  ",
    "relative and padded": " ../client/repo ",
    "worktree": "<O>/wt",
    "missing below the worktree": "<O>/wt/missing",
    "the cwd, padded": " . ",
    "a Path": "<T>/repo",
    "bare name": "client-x",
}


@pytest.mark.parametrize("case", _REPOS)
@pytest.mark.parametrize("tool", _REPO_TOOLS)
async def test_path_like_repo_under_tree_denied(tool, case, tree, monkeypatch):
    recorder = record_mcp_stores(monkeypatch)
    set_session_root(monkeypatch, tree.O)
    repo: Any = tree.format(_REPOS[case])
    if case == "the cwd, padded":
        monkeypatch.chdir(tree.T / "repo")
    if case == "a Path":
        repo = Path(repo)
    args = dict(WRITE_TOOLS[tool])
    args.pop("activity_session_id", None)
    if tool == "axon_capture_event":
        args["payload"] = {"repo": repo}
    else:
        args["repo"] = repo

    if case == "a Path":
        # the protocol carries no Path; a direct caller of the tool can pass one
        with pytest.raises(PolicyDenied) as denied:
            await getattr(server, tool)(**args)
        outcome: Any = denied.value
    else:
        outcome = await call_tool(tool, args)

    if case == "bare name":
        assert not isinstance(outcome, PolicyDenied), outcome
        assert not skips_path().exists()
        # and the same call with the tree's path is denied
        args["payload" if "payload" in args else "repo"] = (
            {"repo": str(tree.T)} if "payload" in args else str(tree.T)
        )
        outcome = await call_tool(tool, args)
    else:
        assert recorder.writes == []
    assert is_tree_denial(outcome, "tree"), outcome
    assert skip_counts() == {"mcp_write": {"denied": 1}}


@pytest.mark.parametrize("tool", sorted(READ_TOOLS))
async def test_read_tools_work_under_tree(tool, tree, monkeypatch):
    monkeypatch.chdir(tree.T)
    set_session_root(monkeypatch, tree.T)
    record_mcp_stores(monkeypatch)
    judged: list[str] = []

    def decide(self, **_kw):
        judged.append("policy")
        raise AssertionError("a read tool reached the policy")

    async def nothing(*_a: Any, **_kw: Any) -> list:
        return []

    async def no_stats(**_kw: Any) -> None:
        return None

    async def no_probe() -> None:
        return None

    monkeypatch.setattr(PolicyRegistry, "decide_tool_action", decide)
    patch_write_verdict(monkeypatch, lambda _bound: judged.append("verdict"))
    monkeypatch.setattr(server, "_probe_postgres", no_probe)
    monkeypatch.setattr("axon.activity.conversations.search_conversations", nothing)
    monkeypatch.setattr("axon.validation.aggregate.pass_rate", no_stats)

    result = await call_tool(tool, READ_TOOLS[tool])

    assert not isinstance(result, PolicyDenied)
    assert result.content[0].text
    assert judged == []
    assert not skips_path().exists()


def _risk_of_tools() -> dict[str, str]:
    """Every `@mcp.tool()` function of server.py and the risk of its `traced_tool`."""
    found = {}
    tree = ast.parse(Path(server.__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        decorators = {ast.unparse(d.func): d for d in node.decorator_list
                      if isinstance(d, ast.Call)}
        if "mcp.tool" in decorators:
            wrapped = decorators.get("traced_tool")
            keywords = {k.arg: ast.literal_eval(k.value) for k in wrapped.keywords} if (
                wrapped) else {}
            found[node.name] = keywords.get("risk", "unwrapped")
    return found


@pytest.mark.parametrize("risk", ["write", "destructive"])
async def test_every_write_tool_passes_the_verdict(risk, tree, tmp_path, monkeypatch):
    assert _risk_of_tools() == {
        **dict.fromkeys(WRITE_TOOLS, "write"), **dict.fromkeys(READ_TOOLS, "read")
    }
    order: list[Any] = []
    decide = PolicyRegistry.decide_tool_action

    def spy(self, **kwargs):
        order.append(("policy", kwargs.get("tree")))
        return decide(self, **kwargs)

    monkeypatch.setattr(PolicyRegistry, "decide_tool_action", spy)

    def judge(_bound: Any) -> Any:
        order.append("verdict")
        return verdict("IN")

    patch_write_verdict(monkeypatch, judge)
    store = TraceStore(runtime=SimpleNamespace(data_root=tmp_path / "data"))
    append = store.append

    def recorded(record):
        order.append(record.stage)
        append(record)

    monkeypatch.setattr(store, "append", recorded)

    @traced_tool(risk=risk, name="stub", store=store)
    async def stub() -> str:
        return "ran"

    with pytest.raises(PolicyDenied):
        await stub()

    assert order == ["verdict", "invoke", ("policy", verdict("IN")), "policy", "error"]
    assert json.loads(skips_path().read_text(encoding="utf-8"))["last_outcome"] == "denied"


def test_gate_and_tool_share_the_repo_reading(tree, monkeypatch):
    set_session_root(monkeypatch, tree.O)
    assert [server._repo_place(v) for v in (None, "", "  ", " client-x ")] == [None] * 4
    assert server._repo_place(" ../x ") == "../x"
    assert server._repo_place(tree.O) == tree.O

    monkeypatch.setattr(server, "_repo_place", lambda repo: str(tree.T))

    bound = inspect.signature(lambda repo: None).bind("client-x")
    assert mcp_write_verdict(bound) is Containment.IN
    assert server._resolve_repo("client-x") == tree.T.name
