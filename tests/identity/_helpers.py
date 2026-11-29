"""Shared stand-ins for the refusal tests. No real content in any fixture."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest

from axon.config.runtime import load_runtime_config


def git(repo: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_DIR")}
    # S603: argv list, no shell, and every argument comes from these tests.
    # https://docs.astral.sh/ruff/rules/subprocess-without-shell-equals-true/
    # S607: git is looked up on PATH because its location differs per machine.
    # https://docs.astral.sh/ruff/rules/start-process-with-partial-path/
    return subprocess.run(  # noqa: S603
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid",  # noqa: S607
         "-c", "commit.gpgsign=false", *args],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    ).stdout


def make_repo(path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    # an inherited GIT_DIR would point git at another repository
    for name in list(os.environ):
        if name.startswith("GIT_") and not name.startswith("GIT_CONFIG_"):
            monkeypatch.delenv(name)
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q", "-b", "main")
    return path


def transcript(path: Path, cwd: Path | None = None, *, compact: bool = False) -> Path:
    extra = {"cwd": str(cwd)} if cwd else {}
    if compact:
        rows = [{"type": "user", "isCompactSummary": True, "role": "user",
                 "text": "a made-up summary"}]
    else:
        rows = [
            {"type": "user", "role": "user", "text": "a made-up request"},
            {"type": "assistant", "role": "assistant", "text": "a made-up answer"},
        ]
    path.write_text(
        "".join(
            json.dumps(
                {
                    "type": row["type"],
                    "sessionId": "s-1",
                    "uuid": f"s-1-{index}",
                    "message": {"role": row["role"], "content": row["text"]},
                    **({"isCompactSummary": True} if row.get("isCompactSummary") else {}),
                    **extra,
                }
            )
            + "\n"
            for index, row in enumerate(rows)
        ),
        encoding="utf-8",
    )
    return path


def payload(transcript_path: Path | str, cwd: Path | str) -> str:
    return json.dumps(
        {"session_id": "s-1", "transcript_path": str(transcript_path), "cwd": str(cwd)}
    )


def record_path() -> Path:
    return load_runtime_config().data_root / "spool-refusals.json"


def record() -> dict | None:
    path = record_path()
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def tree(*roots: Path) -> dict[str, bytes]:
    return {
        str(p): p.read_bytes()
        for root in roots
        if root.exists()
        for p in root.rglob("*")
        if p.is_file() and ".git" not in p.parts
    }


def _importable(monkeypatch: pytest.MonkeyPatch, target: str) -> None:
    """`agy_runner` needs termios; where there is none, stand an empty module in."""
    if not target.startswith("axon.activity.agy_runner."):
        return
    try:
        import axon.activity.agy_runner
    except ImportError:
        import axon.activity

        fake = types.ModuleType("axon.activity.agy_runner")
        fake.run_agy = None
        monkeypatch.setitem(sys.modules, "axon.activity.agy_runner", fake)
        monkeypatch.setattr(axon.activity, "agy_runner", fake, raising=False)


def spy(monkeypatch: pytest.MonkeyPatch, calls: list[str], *targets: str) -> None:
    """Replace each dotted target with a recorder; the code under test must not reach it."""
    for target in targets:
        _importable(monkeypatch, target)

        def recorder(*_a, _name=target, **_kw):
            calls.append(_name)
            raise AssertionError(f"reached {_name}")

        monkeypatch.setattr(target, recorder)
