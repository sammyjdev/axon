"""Where the tree stands in the MCP policy order (F0.4b criterion 14)."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from axon.observability.trace_store import TraceStore
from axon.observability.traced_tool import traced_tool
from axon.policy.core import PolicyDenied, PolicyRegistry
from tests._restricted_tree import (
    make_tree,
    refusals_bytes,
    set_session_root,
    skip_counts,
    skips_path,
    verdict,
)

_TREE = "DENY_RESTRICTED_TREE_WRITE"
# session root, ctx, reason, metadata["restricted"], counts of the traced call
_CASES: dict[str, tuple[str, str | None, str, str | None, dict]] = {
    "ctx work": ("T", "work", "DENY_RESTRICTED_TOOL_WRITE", None, {}),
    "no identity": ("T", None, "DENY_IDENTITY_MISSING", None, {}),
    "tree before consent": ("T", None, _TREE, "tree", {"mcp_write": {"denied": 1}}),
    "no cwd": ("O", None, _TREE, "unproven", {"mcp_write": {"unclear": 1}}),
    "binding fails": ("T", None, _TREE, "tree", {"mcp_write": {"denied": 1}}),
    "outside reaches consent": ("O", None, "DENY_DESTRUCTIVE_NO_CONSENT", None, {}),
}


@pytest.mark.parametrize("case", _CASES)
async def test_policy_order(
    case: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    _identity_declared: Path,
):
    session, ctx, reason, restricted, counts = _CASES[case]
    tree = make_tree(tmp_path, monkeypatch)
    monkeypatch.delenv("AXON_ALLOW_DESTRUCTIVE", raising=False)
    set_session_root(monkeypatch, tree.T if session == "T" else tree.O)
    store = TraceStore(runtime=SimpleNamespace(data_root=tmp_path / "data"))

    @traced_tool(risk="destructive", name="stub", store=store)
    async def stub(ctx: str | None = None) -> str:
        return "ran"

    kwargs: dict[str, Any] = {} if ctx is None else {"ctx": ctx}
    if case == "no identity":
        _identity_declared.unlink()
    elif case == "binding fails":
        kwargs["unexpected"] = 1

    with monkeypatch.context() as patch, caplog.at_level(
        logging.INFO, logger="axon.observability.compliance"
    ):
        if case == "no cwd":
            def gone() -> str:
                raise FileNotFoundError("gone")

            patch.setattr(os, "getcwd", gone)
        with pytest.raises(PolicyDenied) as denied:
            await stub(**kwargs)

    decision = denied.value.decision
    assert decision.reason_code.value == reason
    assert decision.metadata.get("restricted") == restricted
    if restricted:
        assert decision.metadata == {"risk": "destructive", "restricted": restricted}
    assert any(reason in record.message for record in caplog.records)
    assert store.load_all()[-1].payload["reason_code"] == reason
    assert skip_counts() == counts
    if case == "no identity":
        recorded = refusals_bytes()
        assert recorded is not None and json.loads(recorded)["count"] == 1
    else:
        assert refusals_bytes() is None


@pytest.mark.parametrize("risk", ["write", "destructive"])
@pytest.mark.parametrize("name,restricted", [("IN", "tree"), ("UNCLEAR", "unproven")])
def test_policy_order_of_a_direct_decision(risk, name, restricted):
    decision = PolicyRegistry().decide_tool_action(risk=risk, ctx=None, tree=verdict(name))

    assert not decision.allowed
    assert decision.reason_code.value == _TREE
    assert decision.metadata == {"risk": risk, "restricted": restricted}
    assert PolicyRegistry().decide_tool_action(
        risk=risk, ctx="work", tree=verdict(name)
    ).reason_code.value == "DENY_RESTRICTED_TOOL_WRITE"
    assert PolicyRegistry().decide_tool_action(risk="read", tree=verdict(name)).allowed
    assert not skips_path().exists()


def test_policy_order_without_a_tree_allows_a_write():
    decision = PolicyRegistry().decide_tool_action(risk="write", ctx=None)

    assert decision.allowed
    assert PolicyRegistry().decide_tool_action(risk="write", tree=verdict("OUT")).allowed
