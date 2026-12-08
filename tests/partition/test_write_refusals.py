"""Without a partition or a declared origin, no write surface stores anything
(Fase 3, S1 crit 4, 5, 6, 9). Every refusal comes before any store is reached."""

from __future__ import annotations

import importlib
import json

import pytest
from typer.testing import CliRunner

from axon import provenance
from axon.__main__ import app
from axon.hooks import git_event, session_end
from axon.mcp import server
from tests.identity import test_cli_writes_refuse as _cli
from tests.identity._helpers import git, make_repo, payload, record, spy, transcript
from tests.identity.test_cli_writes_refuse import _COLLABORATORS, _COMMANDS, _argv, _snapshot
from tests.mcp.test_identity_gate_through_protocol import _WRITE_TOOLS

runner = CliRunner()
#: the repo, vault and files of the CLI refusal tests (F0.4), as a fixture of this module
world = _cli.world

#: (variable, value, code): every way a process lacks its scope.
_MISSING = [
    ("AXON_PARTITION", None, "partition_missing"),
    ("AXON_PARTITION", "", "partition_missing"),
    ("AXON_PARTITION", "Client", "partition_unknown"),
    ("AXON_PARTITION", "cliente", "partition_unknown"),
    ("AXON_PARTITION", "work", "partition_unknown"),
    ("AXON_AGENT", None, "origin_missing"),
    ("AXON_AGENT", "", "origin_missing"),
    ("AXON_AGENT", "unknown", "origin_missing"),
    ("AXON_AGENT", "Not An Agent", "origin_missing"),
]
_IDS = [f"{name}={value!r}" for name, value, _ in _MISSING]


def _unset(monkeypatch, name: str, value: str | None) -> None:
    if value is None:
        monkeypatch.delenv(name, raising=False)
    else:
        monkeypatch.setenv(name, value)
    provenance.reset_for_tests()


def _warnings() -> list[dict]:
    from axon.store.pending import _warnings_log

    log = _warnings_log()
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("tool", sorted(_WRITE_TOOLS))
@pytest.mark.parametrize(("name", "value", "code"), _MISSING, ids=_IDS)
async def test_mcp_write_tools_refuse(monkeypatch, tool, name, value, code):
    from mcp.server.mcpserver.exceptions import ToolError

    traced_tool = importlib.import_module("axon.observability.traced_tool")

    def untouched(*_a, **_kw):
        raise AssertionError("a refused tool reached a store")

    async def no_failure_row(**_kw):
        raise AssertionError("a refusal wrote a failure_record")

    for factory in ("_get_session_store", "_get_outcome_store", "_get_lesson_store"):
        monkeypatch.setattr(server, factory, untouched)
    monkeypatch.setattr(traced_tool, "_record_tool_failure", no_failure_row)
    _unset(monkeypatch, name, value)

    with pytest.raises(ToolError) as raised:
        await server.mcp.call_tool(tool, _WRITE_TOOLS[tool])

    refusal = raised.value.__cause__
    assert isinstance(refusal, provenance.ScopeRefused), refusal
    assert refusal.code == code


@pytest.mark.parametrize("command", sorted(_COMMANDS))
@pytest.mark.parametrize(("name", "value", "code"), _MISSING[::2], ids=_IDS[::2])
def test_cli_write_commands_refuse_with_exit_2(monkeypatch, world, command, name, value, code):
    calls: list[str] = []
    spy(monkeypatch, calls, *_COLLABORATORS)
    before = _snapshot(world)
    argv, stdin = _argv(command, world)
    _unset(monkeypatch, name, value)

    result = runner.invoke(app, argv, input=stdin)

    assert result.exit_code == 2, result.output
    assert result.stderr.startswith(f"axon: refused ({code})"), result.stderr
    assert calls == []
    assert _snapshot(world) == before


@pytest.mark.parametrize("command", ["propose", "approve", "apply", "undo"])
@pytest.mark.parametrize(("name", "value", "code"), _MISSING[::2], ids=_IDS[::2])
def test_consolidate_refuses(monkeypatch, command, name, value, code):
    from axon.consolidation import consolidate

    def untouched(*_a, **_kw):
        raise AssertionError("a refused consolidation connected")

    monkeypatch.setattr(consolidate, "connect", untouched)
    argv = {
        "propose": ["--partition", "p"],
        "approve": ["--act", "1", "--by", "someone"],
        "apply": ["--act", "1"],
        "undo": ["--act", "1", "--by", "someone"],
    }[command]
    _unset(monkeypatch, name, value)

    result = runner.invoke(app, ["consolidate", command, *argv])

    assert result.exit_code == 2, result.output
    assert f"refused: {code}" in result.output


@pytest.mark.parametrize(
    "command,compact", [("session-hook", False), ("compact-hook", True)]
)
@pytest.mark.parametrize(("name", "value", "code"), _MISSING[::2], ids=_IDS[::2])
def test_session_hooks_refuse_visibly_and_exit_0(
    monkeypatch, tmp_path, command, compact, name, value, code
):
    repo = make_repo(tmp_path / "repo", monkeypatch)
    path = transcript(tmp_path / "t.jsonl", repo, compact=compact)
    calls: list[str] = []
    spy(
        monkeypatch,
        calls,
        "axon.store.session_store.SessionStore",
        "axon.store.pending.write_pending",
        "axon.cli.pb._save_compact_summary",
    )
    monkeypatch.setattr(session_end, "STEPS", [("step", lambda *_a: calls.append("step"))])
    _unset(monkeypatch, name, value)

    result = runner.invoke(app, [command], input=payload(path, repo))

    assert result.exit_code == 0, result.output
    assert result.stderr.splitlines() == [f"axon: capture refused ({code})"]
    assert calls == []
    assert record()["count_by_code"] == {code: 1}
    assert [w["reason"] for w in _warnings()] == [code]
    _doctor_shows(code)


@pytest.mark.parametrize(("name", "value", "code"), _MISSING[::2], ids=_IDS[::2])
def test_git_hook_refuses_visibly_and_exits_0(monkeypatch, tmp_path, capsys, name, value, code):
    repo = make_repo(tmp_path / "repo", monkeypatch)
    (repo / "f.txt").write_text("x", encoding="utf-8")
    git(repo, "add", "f.txt")
    git(repo, "commit", "-q", "-m", "arch: a made-up choice\n\nLesson: a made-up lesson")
    monkeypatch.chdir(repo)
    calls: list[str] = []
    spy(
        monkeypatch,
        calls,
        "axon.hooks.git_event._default_store",
        "axon.hooks.git_event._write_lesson_draft",
        "axon.store.pending.write_pending",
    )
    _unset(monkeypatch, name, value)

    assert git_event.main(["commit"]) == 0

    assert capsys.readouterr().err.splitlines() == [f"axon: capture refused ({code})"]
    assert calls == []
    assert not (repo / ".axon").exists()
    assert record()["count_by_code"] == {code: 1}
    assert [w["reason"] for w in _warnings()] == [code]
    _doctor_shows(code)


def _doctor_shows(code: str) -> None:
    from axon.doctor.checks.capture import check_spool_refusals

    check = check_spool_refusals()
    assert f"{code} 1" in check.detail
    assert check.status.name == "WARN"


# -- pending drain (crit 9) ------------------------------------------------------------


def _spool(data_root, body: dict, name: str = "p-1.json"):
    pending = data_root / "pending"
    pending.mkdir(parents=True, exist_ok=True)
    path = pending / name
    path.write_text(json.dumps(body), encoding="utf-8")
    return path


def _memory(**scope_changes) -> dict:
    body = {
        "kind": "session_memory", "project": "p", "summary": "a made-up summary",
        "raw_turns": 1, "created_at": "2026-01-01T00:00:00+00:00",
    }
    if scope_changes.pop("no_scope", False):
        return body
    scope = provenance.scope_payload(provenance.require_scope())
    return {**body, "scope": {**scope, **scope_changes}}


@pytest.mark.parametrize(
    "body_kw,code",
    [
        ({"no_scope": True}, "origin_missing"),
        ({"agent": None}, "origin_missing"),
        ({"agent": "unknown"}, "origin_missing"),
        ({"session": None}, "origin_missing"),
        ({"partition": "employer"}, "partition_mismatch"),
        ({"partition": "client"}, "partition_mismatch"),
    ],
)
async def test_drain_quarantines_a_payload_without_its_scope(
    tmp_path, monkeypatch, body_kw, code
):
    from axon.store.session_store import SessionStore

    data_root = tmp_path / ".axon"
    monkeypatch.setenv("AXON_DATA_ROOT", str(data_root))
    spooled = _spool(data_root, _memory(**body_kw))
    content = spooled.read_bytes()

    class _Repo:
        async def save_session_memory(self, _mem):
            raise AssertionError("a refused payload reached the store")

    store = SessionStore("unused")
    store._session_repo = _Repo()

    result = await store.drain_pending()

    assert (result.processed, result.quarantined, result.retried) == (0, 1, 0)
    (moved,) = (data_root / "pending-quarantine").iterdir()
    assert moved.read_bytes() == content  # moved, not deleted or changed
    (entry,) = [
        json.loads(line)
        for line in (data_root / "quarantine.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert f"({code})" in entry["reason"]


async def test_drain_stores_a_payload_under_its_own_origin(tmp_path, monkeypatch):
    from axon.store.session_store import SessionStore

    data_root = tmp_path / ".axon"
    monkeypatch.setenv("AXON_DATA_ROOT", str(data_root))
    spooled_by = provenance.require_scope()
    _spool(data_root, _memory())
    provenance.reset_for_tests()  # the drain is another process, of the same partition
    seen: list[provenance.Scope] = []

    class _Repo:
        async def save_session_memory(self, _mem):
            seen.append(provenance.require_scope())
            return 1

    store = SessionStore("unused")
    store._session_repo = _Repo()

    result = await store.drain_pending()

    assert result.processed == 1
    assert seen == [spooled_by]
    assert provenance.require_scope().session != spooled_by.session


def test_drain_without_a_scope_moves_nothing(tmp_path, monkeypatch, world):
    data_root = tmp_path / ".axon"
    monkeypatch.setenv("AXON_DATA_ROOT", str(data_root))
    spooled = _spool(data_root, _memory())
    _unset(monkeypatch, "AXON_PARTITION", None)

    result = runner.invoke(app, ["pending", "drain"])

    assert result.exit_code == 2, result.output
    assert spooled.exists()
    assert not (data_root / "pending-quarantine").exists()


# -- a work project from another partition (crit 6) -------------------------------------


def test_hooks_install_refuses_a_partition_other_than_employer_on_a_work_repo(
    monkeypatch, tmp_path
):
    repo = make_repo(tmp_path / "workp", monkeypatch)
    monkeypatch.chdir(repo)
    monkeypatch.setenv("AXON_WORK_PROJECTS", "workp")
    monkeypatch.setattr("axon.core.repo_identity.repo_identity", lambda *_a, **_kw: "workp")
    hooks = sorted(p.name for p in (repo / ".git" / "hooks").iterdir())

    for partition, code in (("personal", 2), ("client", 2), ("employer", 0)):
        result = runner.invoke(app, ["hooks", "install", "--partition", partition])
        assert result.exit_code == code, result.output
        assert ("partition_mismatch" in result.output) is (code == 2)
    assert sorted(p.name for p in (repo / ".git" / "hooks").iterdir()) == hooks
