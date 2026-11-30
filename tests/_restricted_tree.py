"""Shared stand-ins for the restricted-tree tests (F0.4b). No real content in any fixture.

Nothing here names a symbol F0.4b adds without tolerating its absence, so a test
can fail on what the code does rather than on a missing import.
"""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from axon.config.runtime import load_runtime_config

REASON_TREE = "DENY_RESTRICTED_TREE_WRITE"


def git(repo: Path | str, *args: str) -> str:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("GIT_") or k.startswith("GIT_CONFIG_")
    }
    # S603: argv list, no shell, and every argument comes from these tests.
    # https://docs.astral.sh/ruff/rules/subprocess-without-shell-equals-true/
    # S607: git is looked up on PATH because its location differs per machine.
    # https://docs.astral.sh/ruff/rules/start-process-with-partial-path/
    done = subprocess.run(  # noqa: S603
        ["git", "-C", str(repo), *args],  # noqa: S607
        capture_output=True,
        text=True,
        env=env,
    )
    assert done.returncode == 0, f"git {args}: {done.stderr}"
    return done.stdout.strip()


def init_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.name", "t")
    git(path, "config", "user.email", "t@example.invalid")
    git(path, "config", "commit.gpgsign", "false")
    git(path, "commit", "-q", "--allow-empty", "-m", "chore: seed")
    return path


def worktree(repo: Path, path: Path) -> Path:
    git(repo, "worktree", "add", "-q", "-b", f"wt-{path.name}", str(path))
    return path


def signal_commit(repo: Path) -> None:
    git(repo, "commit", "-q", "--allow-empty", "-m", "arch: a made-up choice",
        "-m", "Lesson: a made-up lesson")


def pull_signal_commit(repo: Path) -> None:
    """Leave `repo` as a merge that brought one `decision:` commit leaves it."""
    git(repo, "checkout", "-q", "-b", "side")
    git(repo, "commit", "-q", "--allow-empty", "-m", "decision: a made-up choice",
        "-m", "Lesson: a made-up lesson")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--ff-only", "side")
    git(repo, "update-ref", "ORIG_HEAD", "main~1")


@dataclass(frozen=True)
class Tree:
    """`T` is the configured restricted root; `O` is outside it, and the cwd."""

    T: Path
    O: Path  # noqa: E741 - the plan's own name for the outside directory

    def format(self, text: str) -> str:
        return text.replace("<T>", str(self.T)).replace("<O>", str(self.O))


def make_tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Tree:
    for name in list(os.environ):
        if name.startswith("GIT_") and not name.startswith("GIT_CONFIG_"):
            monkeypatch.delenv(name)
    monkeypatch.delenv("AXON_SESSION_ROOT", raising=False)
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    tree = Tree(tmp_path / "client", tmp_path / "outside")
    tree.T.mkdir()
    tree.O.mkdir()
    monkeypatch.setenv("AXON_RESTRICTED_ROOT", str(tree.T))
    monkeypatch.chdir(tree.O)
    return tree


def data_root() -> Path:
    return load_runtime_config().data_root


def skips_path() -> Path:
    return data_root() / "privacy-skips.json"


def skip_counts() -> dict[str, dict[str, int]]:
    path = skips_path()
    return json.loads(path.read_text(encoding="utf-8"))["counts"] if path.exists() else {}


def refusals_bytes() -> bytes | None:
    path = data_root() / "spool-refusals.json"
    return path.read_bytes() if path.exists() else None


def lesson_drafts() -> list[str]:
    from axon.adr.lesson_pool import _draft_dir

    return sorted(p.name for p in _draft_dir().glob("*")) if _draft_dir().exists() else []


class Recorder:
    """An in-memory stand-in for every store: records the writes, answers the reads."""

    _ANSWERS: dict[str, Any] = {
        "next_decision_id": "dec-001",
        "find_decision_by_git_hash": None,
        "find_decisions_by_repo": [],
        "get_session_memories": [],
        "get_notes": [],
        "get_adrs": [],
        "search": [],
        "get_by_source": None,
        "end_session": "p",
        "save_note": 1,
        "insert": 1,
    }
    _READS = ("init", "close", "ensure_schema", "next_decision_id", "find_", "get_", "search")

    def __init__(self, *_a: Any, **_kw: Any) -> None:
        self.writes: list[str] = []

    def __getattr__(self, name: str) -> Callable[..., Any]:
        if name.startswith("__"):
            raise AttributeError(name)

        async def call(*args: Any, **_kw: Any) -> Any:
            if not name.startswith(self._READS):
                self.writes.append(name)
            if name == "add_decision":
                return args[0]
            return self._ANSWERS.get(name)

        return call


def forbidden(what: str) -> Callable[..., Any]:
    def reached(*_a: Any, **_kw: Any) -> Any:
        raise AssertionError(f"reached {what}")

    return reached


#: The 8 tools with risk `write`, with arguments that reach their stores.
WRITE_TOOLS: dict[str, dict[str, Any]] = {
    "save_adr": {
        "project": "p", "title": "t", "context": "c", "decision": "d", "rationale": "r"
    },
    "axon_session_start": {"repo": "p", "activity_session_id": "a"},
    "axon_session_end": {"session_id": "s", "summary": "x"},
    "axon_capture_event": {"event_type": "manual_note", "payload": {"repo": "p"}},
    "axon_record_outcome": {"summary": "s", "outcome": "o", "repo": "p"},
    "axon_record_lesson": {
        "kind": "agent-error", "triggers": ["t"], "mistake": "m", "tell": "t",
        "fix": "f", "source": "s",
    },
    "axon_capture": {"summary": "s", "repo": "p"},
    "axon_handoff": {"to_agent": "codex", "repo": "p"},
}

READ_TOOLS: dict[str, dict[str, Any]] = {
    "get_session_memory": {"project": "p"},
    "get_adrs": {"project": "p"},
    "axon_search_lessons": {"query": "q"},
    "axon_search_conversations": {"query": "q"},
    "axon_get_context": {"repo": "p"},
    "axon_search": {"query": "q", "repo": "p"},
    "axon_validation_stats": {"repo": "p"},
    "axon_health": {},
}


def forbid_mcp_stores(monkeypatch: pytest.MonkeyPatch) -> None:
    from axon.mcp import server

    for name in (
        "_get_session_store", "_get_outcome_store", "_get_lesson_store",
        "update_context_file", "discover_vault", "recall_context",
    ):
        monkeypatch.setattr(server, name, forbidden(name))
    monkeypatch.setattr(
        "axon.store.pg_activity_repository.PostgresActivityRepository", forbidden("activity repository")
    )


def record_mcp_stores(monkeypatch: pytest.MonkeyPatch, vault: Path | None = None) -> Recorder:
    from axon.mcp import server

    recorder = Recorder()

    async def recalled(*_a: Any, **_kw: Any) -> str:
        return "recalled"

    async def context_file(*_a: Any, **_kw: Any) -> None:
        recorder.writes.append("update_context_file")

    for name in ("_get_session_store", "_get_outcome_store", "_get_lesson_store"):
        monkeypatch.setattr(server, name, lambda: recorder)
    monkeypatch.setattr(server, "recall_context", recalled)
    monkeypatch.setattr(server, "update_context_file", context_file)
    monkeypatch.setattr(server, "discover_vault", lambda: vault)
    monkeypatch.setattr(
        "axon.store.pg_activity_repository.PostgresActivityRepository", lambda *_a, **_kw: recorder
    )
    return recorder


def load_session_root() -> None:
    """What `axon serve` does at start; nothing before F0.4b."""
    from axon.mcp import server

    getattr(server, "load_session_root", lambda: None)()


def set_session_root(monkeypatch: pytest.MonkeyPatch, path: Path | str) -> None:
    monkeypatch.setenv("AXON_SESSION_ROOT", str(path))
    load_session_root()


async def call_tool(name: str, args: dict[str, Any]) -> Any:
    """The tool's result, or the PolicyDenied that the MCP error wraps."""
    from mcp.server.mcpserver.exceptions import ToolError

    from axon.mcp import server
    from axon.policy.core import PolicyDenied

    try:
        return await server.mcp.call_tool(name, args)
    except ToolError as exc:
        if isinstance(exc.__cause__, PolicyDenied):
            return exc.__cause__
        raise


def is_tree_denial(outcome: Any, restricted: str) -> bool:
    decision = getattr(outcome, "decision", None)
    return (
        decision is not None
        and decision.reason_code.value == REASON_TREE
        and decision.metadata == {"risk": "write", "restricted": restricted}
        and str(outcome) == f"policy denied tool action: {REASON_TREE}"
    )


def patch_write_verdict(monkeypatch: pytest.MonkeyPatch, judge: Callable[..., Any]) -> None:
    """Replace the MCP verdict. By module: `axon.observability.traced_tool` as a dotted
    name is the decorator of that name, which the package re-exports."""
    import importlib

    module = importlib.import_module("axon.observability.traced_tool")
    monkeypatch.setattr(module, "mcp_write_verdict", judge)


def claude_line(cwd: str | None = None, text: str = "a made-up request", **extra: Any) -> str:
    row = {
        "type": "user", "sessionId": "s-1", "uuid": f"u-{text}",
        "timestamp": "2026-10-01T10:00:00Z",
        "message": {"role": "user", "content": text}, **extra,
    }
    if cwd is not None:
        row["cwd"] = cwd
    return json.dumps(row) + "\n"


def codex_meta(cwd: str) -> str:
    return json.dumps(
        {"type": "session_meta", "timestamp": "2026-10-01T10:00:00Z",
         "payload": {"id": "cx-1", "cwd": cwd}}
    ) + "\n"


def codex_line(cwd: str | None = None, text: str = "a made-up request") -> str:
    message = {"type": "response_item", "timestamp": "2026-10-01T10:00:01Z",
               "payload": {"type": "message", "role": "user",
                           "content": [{"type": "input_text", "text": text}]}}
    lines = [] if cwd is None else [{"type": "turn_context", "payload": {"cwd": cwd}}]
    return "".join(json.dumps(row) + "\n" for row in [*lines, message])


def transcript_text(shape: str, opening: str, *later: str) -> str:
    """Two chat turns that opened in `opening`, then one line per later cwd."""
    if shape == "claude":
        return "".join(
            [claude_line(opening, "one"), claude_line(opening, "two"),
             *(claude_line(cwd, f"later-{i}") for i, cwd in enumerate(later))]
        )
    return "".join(
        [codex_meta(opening), codex_line(None, "one"), codex_line(None, "two"),
         *(codex_line(cwd, f"later-{i}") for i, cwd in enumerate(later))]
    )


class ActivityRecorder(Recorder):
    """Counts the cursor reads and records the ingests."""

    def __init__(self) -> None:
        super().__init__()
        self.cursor_reads = 0

    async def get_cursor(self, **_kw: Any) -> None:
        self.cursor_reads += 1

    async def ingest_batch(self, _sessions: Any, events: Any, *_a: Any, **_kw: Any) -> int:
        self.writes.append("ingest_batch")
        return len(events)


def transcript_surfaces(
    path: Path, caller_cwd: Path, monkeypatch: pytest.MonkeyPatch
) -> dict[str, tuple[bool, str]]:
    """Each transcript surface's outcome: (it treated the file as restricted, detail)."""
    import asyncio

    from typer.testing import CliRunner

    from axon.__main__ import app
    from axon.activity import importer
    from axon.hooks import session_end

    runner = CliRunner()
    found: dict[str, tuple[bool, str]] = {}

    restricted = importer.transcript_is_restricted(path, str(caller_cwd))
    found["transcript_is_restricted"] = (restricted is True, str(restricted))

    repo = ActivityRecorder()
    result = asyncio.run(importer.import_transcript(path, repo))
    found["import_transcript"] = (
        result.skipped == "restricted cwd" and not repo.writes and not repo.cursor_reads,
        f"{result} {repo.writes} {repo.cursor_reads}",
    )

    backfilled = ActivityRecorder()
    claude_dir = path.parent / f"backfill-{path.stem}"
    claude_dir.mkdir(exist_ok=True)
    (claude_dir / "t.jsonl").write_bytes(path.read_bytes())
    with monkeypatch.context() as patch:
        patch.setattr(
            "axon.store.pg_activity_repository.PostgresActivityRepository", lambda *_a, **_kw: backfilled
        )
        out = runner.invoke(
            app,
            ["activity", "backfill", "--claude-dir", str(claude_dir),
             "--codex-dir", str(path.parent / "none")],
        )
    found["backfill"] = (
        out.exit_code == 0 and "skipped=1" in out.output and not backfilled.writes,
        f"{out.output} {backfilled.writes}",
    )

    saved: list[str] = []

    async def save(*_a: Any, **_kw: Any) -> None:
        saved.append("saved")

    with monkeypatch.context() as patch:
        patch.setattr("axon.cli.pb._save_session_memory_with_spool", save)
        patch.setattr("axon.memory.transcript.last_compact_summary", lambda _p: "a summary")
        out = runner.invoke(
            app, ["compact-hook"],
            input=json.dumps(
                {"session_id": "s", "transcript_path": str(path), "cwd": str(caller_cwd)}
            ),
        )
        found["compact-hook"] = (
            out.stderr == "[axon] compact-hook: restricted session, skipped\n" and not saved,
            f"{out.stderr} {saved}",
        )
        saved.clear()
        out = runner.invoke(
            app, ["session", "save", "--cwd", str(caller_cwd), "--transcript", str(path)]
        )
        found["session save"] = (
            out.stderr == "[axon] session-save: restricted session, skipped\n" and not saved,
            f"{out.output} {saved}",
        )

    steps: list[str] = []
    with monkeypatch.context() as patch:
        patch.setattr(
            session_end, "STEPS",
            [(f"step {i}", lambda *_a: steps.append("ran")) for i in range(4)],
        )
        session_end.run_session_end(str(path), str(caller_cwd))
    found["run_session_end"] = (not steps, f"{len(steps)} steps ran")
    return found


def not_restricted(surfaces: dict[str, tuple[bool, str]]) -> dict[str, str]:
    return {name: detail for name, (held, detail) in surfaces.items() if not held}


@dataclass(frozen=True)
class Mount:
    point: str
    id: int
    root: str = "/"
    fstype: str = "ext4"
    optional: str = "shared:1 "


_ESCAPES = {"\\": "\\134", " ": "\\040", "\t": "\\011", "\n": "\\012"}


class SyntheticMounts:
    """Kernel mount evidence made up by a test; only tests can install it.

    Opened directories report the id of the deepest mount at or above their path.
    """

    def __init__(
        self, monkeypatch: pytest.MonkeyPatch, *mounts: Mount, fstype: str = "ext4"
    ) -> None:
        self.mounts = [Mount("/", 21, fstype=fstype), *mounts]
        self.reads = 0
        with suppress(ImportError):
            from axon import mount_evidence

            monkeypatch.setattr(mount_evidence, "read_namespace", lambda: "mnt:[1]")
            monkeypatch.setattr(mount_evidence, "read_mountinfo", self.mountinfo)
            monkeypatch.setattr(mount_evidence, "read_fdinfo", self.fdinfo)

    def mountinfo(self) -> bytes:
        self.reads += 1
        return "".join(self.line(m) for m in self.mounts).encode()

    @staticmethod
    def line(m: Mount) -> str:
        point = "".join(_ESCAPES.get(char, char) for char in m.point)
        return f"{m.id} 1 8:1 {m.root} {point} rw,relatime {m.optional}- {m.fstype} /dev/x rw\n"

    def fdinfo(self, _fd: int, path: str) -> str:
        covering = [
            m for m in self.mounts
            if m.point == "/" or path == m.point or path.startswith(m.point + "/")
        ]
        deepest = max(covering, key=lambda m: len(m.point.rstrip("/")))
        return f"pos:\t0\nflags:\t012100000\nmnt_id:\t{deepest.id}\nino:\t1\n"


def verdict(name: str) -> Any:
    from axon.identity import Containment

    return Containment[name]


def unclear_reason() -> str:
    from axon import identity

    return identity.unclear_reason()
