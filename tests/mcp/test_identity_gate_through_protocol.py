"""The identity and work gates through `call_tool` (F0.4 criteria 11, 18-20)."""

from __future__ import annotations

import json

import pytest

from axon.config.runtime import load_runtime_config
from axon.mcp import server
from axon.policy.core import PolicyDenied, PolicyRegistry, ReasonCode

_WORK_CTX = "Contexto de trabalho requer ctx='work' explícito."
_NOT_CONFIGURED = (
    "work_projects not configured: ADRs need ctx='work' until it is declared "
    "(axon bootstrap --identity)."
)


class _Store:
    """Every read the tools under test make, with nothing behind it."""

    async def init(self):
        return None

    async def close(self):
        return None

    async def get_adrs(self, project, limit=10):
        return []

    async def get_session_memories(self, project, limit=3):
        return []

    async def get_notes(self, project, limit=10):
        return []

    async def find_decisions_by_repo(self, repo, limit=20):
        return []

    async def search(self, *_a, **_kw):
        return []


async def _call(name: str, args: dict) -> str:
    result = await server.mcp.call_tool(name, args)
    return result.content[0].text


async def _denied(name: str, args: dict) -> PolicyDenied:
    from mcp.server.mcpserver.exceptions import ToolError

    with pytest.raises(ToolError) as raised:
        await server.mcp.call_tool(name, args)
    assert isinstance(raised.value.__cause__, PolicyDenied), raised.value.__cause__
    return raised.value.__cause__


_WRITE_TOOLS = {
    "save_adr": {
        "project": "p", "title": "t", "context": "c", "decision": "d", "rationale": "r"
    },
    "axon_session_start": {"repo": "p"},
    "axon_session_end": {"session_id": "s"},
    "axon_capture_event": {"event_type": "manual_note", "payload": {"repo": "p"}},
    "axon_record_outcome": {"summary": "s", "outcome": "o", "repo": "p"},
    "axon_record_lesson": {
        "kind": "agent-error", "triggers": ["t"], "mistake": "m", "tell": "t",
        "fix": "f", "source": "s",
    },
    "axon_capture": {"summary": "s", "repo": "p"},
    "axon_handoff": {"to_agent": "codex", "repo": "p"},
}


def _record() -> dict:
    path = load_runtime_config().data_root / "spool-refusals.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("tool", sorted(_WRITE_TOOLS))
async def test_write_tools_denied_read_tools_work_write(no_identity, monkeypatch, tool):
    def untouched(*_a, **_kw):
        raise AssertionError("a denied tool reached a store")

    for factory in ("_get_session_store", "_get_outcome_store", "_get_lesson_store"):
        monkeypatch.setattr(server, factory, untouched)

    denied = await _denied(tool, _WRITE_TOOLS[tool])

    assert denied.decision.reason_code is ReasonCode.DENY_IDENTITY_MISSING
    assert denied.decision.metadata["identity_code"] == "identity_missing"
    assert str(denied) == (
        f"capture refused: no identity declaration at {no_identity} (identity_missing). "
        "Run: axon bootstrap --identity"
    )
    assert _record()["count"] == 1
    assert _record()["count_by_code"] == {"identity_missing": 1}


_RECALLED = "recalled context sentinel"

_READ_TOOLS = {
    "get_session_memory": ({"project": "p"}, "Nenhuma memória de sessão"),
    "axon_search_lessons": ({"query": "q"}, "no lessons matching"),
    "axon_search_conversations": ({"query": "q"}, "no conversation matching"),
    "axon_get_context": ({"repo": "p"}, _RECALLED),
    "axon_search": ({"query": "q", "repo": "p"}, "no decisions matching"),
    "axon_validation_stats": ({"repo": "p"}, "no decisions for p."),
    "axon_health": ({}, "# AXON health"),
}


@pytest.mark.parametrize("tool", sorted(_READ_TOOLS))
async def test_write_tools_denied_read_tools_work_read(no_identity, monkeypatch, tool):
    class _Activity:
        def __init__(self, *_a, **_kw):
            pass

        async def ensure_schema(self):
            return None

        async def close(self):
            return None

    async def no_hits(*_a, **_kw):
        return []

    async def context(*_a, **_kw):
        return _RECALLED

    async def no_stats(**_kw):
        return None

    async def no_probe():
        return None

    monkeypatch.setattr(server, "_get_session_store", lambda: _Store())
    monkeypatch.setattr(server, "_get_lesson_store", lambda: _Store())
    monkeypatch.setattr(server, "recall_context", context)
    monkeypatch.setattr(server, "_probe_postgres", no_probe)
    monkeypatch.setattr("axon.store.pg_activity_repository.PostgresActivityRepository", _Activity)
    monkeypatch.setattr("axon.activity.conversations.search_conversations", no_hits)
    monkeypatch.setattr("axon.validation.aggregate.pass_rate", no_stats)
    args, expected = _READ_TOOLS[tool]

    text = await _call(tool, args)

    assert expected in text
    assert not (load_runtime_config().data_root / "spool-refusals.json").exists()


async def test_get_adrs_needs_ctx_work_when_unconfigured(no_identity, monkeypatch):
    monkeypatch.setattr(server, "_get_session_store", lambda: _Store())

    assert await _call("get_adrs", {"project": "projx"}) == _NOT_CONFIGURED
    assert await _call("get_adrs", {"project": "projx", "ctx": "work"}) == (
        "Nenhum ADR para projeto 'projx'."
    )

    no_identity.write_text("not = [toml", encoding="utf-8")
    assert await _call("get_adrs", {"project": "projx"}) == _NOT_CONFIGURED
    monkeypatch.setenv("AXON_WORK_PROJECTS", "projx")
    assert await _call("get_adrs", {"project": "projx"}) == _WORK_CTX


async def test_get_adrs_ignores_the_restricted_root_gate(_identity_declared, monkeypatch):
    monkeypatch.setattr(server, "_get_session_store", lambda: _Store())
    monkeypatch.setenv("AXON_RESTRICTED_ROOT", "not/absolute")

    assert await _call("get_adrs", {"project": "p"}) == "Nenhum ADR para projeto 'p'."


async def test_work_projects_from_file(_identity_declared, monkeypatch):
    _identity_declared.write_text(
        _identity_declared.read_text(encoding="utf-8").replace(
            "work_projects = []", 'work_projects = ["ProjX"]'
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(server, "_get_session_store", lambda: _Store())

    assert await _call("get_adrs", {"project": "projx"}) == _WORK_CTX
    assert "Nenhum ADR" in await _call("get_adrs", {"project": "other"})


@pytest.mark.parametrize("declared", [True, False])
async def test_ctx_work_denial_comes_first(_identity_declared, declared):
    if not declared:
        _identity_declared.unlink()

    decision = PolicyRegistry().decide_tool_action(risk="write", ctx="work")

    assert decision.reason_code is ReasonCode.DENY_RESTRICTED_TOOL_WRITE
    assert not (load_runtime_config().data_root / "spool-refusals.json").exists()
