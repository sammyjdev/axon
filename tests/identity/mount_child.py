"""Runs in a private user and mount namespace, for test_mount_containment_linux.py.

`python mount_child.py <plan.json>`: make the plan's bind mounts, then drive every
capture surface from the plan's directory and print what each did as one JSON line.
Anything that fails before the surfaces are driven exits 3: setup, not a verdict.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import os
import subprocess
import sys
import traceback
from pathlib import Path
from typing import Any

SETUP_FAILED = 3


def _shared_mounts() -> list[str]:
    lines = Path("/proc/self/mountinfo").read_text(encoding="utf-8").splitlines()
    return [line for line in lines if "shared:" in line.split(" - ", 1)[0]]


def _set_up(plan: dict[str, Any]) -> None:
    namespace = os.readlink("/proc/self/ns/mnt")
    if namespace == plan["parent_namespace"]:
        raise RuntimeError("not in a private mount namespace")
    shared = _shared_mounts()
    if shared:
        raise RuntimeError(f"propagation is not private: {shared[0]}")
    for source, target in plan["binds"]:
        # S603/S607: fixed argv, paths made by the test; mount is looked up on PATH
        # https://docs.astral.sh/ruff/rules/subprocess-without-shell-equals-true/
        subprocess.run(["mount", "--bind", source, target], check=True)  # noqa: S603, S607
        if not os.path.samestat(os.stat(source), os.stat(target)):
            raise RuntimeError(f"{target} does not show the bind source")
    os.environ["AXON_RESTRICTED_ROOT"] = plan["root"]
    os.environ["AXON_SESSION_ROOT"] = plan["cwd"]
    os.chdir(plan["cwd"])


def _drive(plan: dict[str, Any]) -> dict[str, Any]:
    import pytest
    from typer.testing import CliRunner

    from axon.__main__ import app
    from axon.activity import importer
    from axon.hooks import git_event
    from axon.policy.core import PolicyDenied
    from tests._restricted_tree import (
        WRITE_TOOLS,
        ActivityRecorder,
        Recorder,
        call_tool,
        data_root,
        lesson_drafts,
        load_session_root,
        record_mcp_stores,
        refusals_bytes,
        skip_counts,
        transcript_text,
    )

    patch = pytest.MonkeyPatch()
    cwd, opening = plan["cwd"], plan["opening"]
    vault = Path(plan["vault"])
    found: dict[str, Any] = {}

    for event in ("commit", "post-merge"):
        store = Recorder()
        patch.setattr(git_event, "_default_store", lambda store=store: store)
        err = io.StringIO()
        before = len(lesson_drafts())
        with contextlib.redirect_stderr(err):
            code = git_event.main([event])
        found[event] = {
            "exit": code, "err": err.getvalue(), "writes": store.writes,
            "drafts": len(lesson_drafts()) - before,
        }
        for draft in Path(os.environ["AXON_DATA_ROOT"]).glob("lesson-draft/*"):
            draft.unlink()

    for name, args in (
        ("note", ["note", "made up"]),
        ("session note", ["session", "note", "made up"]),
        ("adr add", ["adr", "add", "--project", "p", "--title", "t"]),
    ):
        store = Recorder()
        prompts: list[str] = []
        patch.setattr("axon.store.session_store.SessionStore", lambda *_a, s=store, **_k: s)
        patch.setattr("typer.prompt", lambda text, p=prompts, **_kw: p.append(text) or "typed")
        result = CliRunner().invoke(app, args)
        found[name] = {
            "exit": result.exit_code, "err": result.stderr, "writes": store.writes,
            "prompts": len(prompts),
        }

    load_session_root()
    for tool, args in WRITE_TOOLS.items():
        recorder = record_mcp_stores(patch, vault=vault)
        args = dict(args)
        if "payload" in args:
            args["payload"] = {"repo": cwd}
        elif "repo" in args:
            args["repo"] = cwd
        outcome = asyncio.run(call_tool(tool, args))
        denied = isinstance(outcome, PolicyDenied)
        found[f"mcp {tool}"] = {
            "reason": outcome.decision.reason_code.value if denied else None,
            "restricted": outcome.decision.metadata.get("restricted") if denied else None,
            "writes": recorder.writes,
        }

    found["is_restricted"] = importer.is_restricted(cwd)
    for shape in ("claude", "codex"):
        path = vault.parent / f"{shape}.jsonl"
        path.write_text(transcript_text(shape, opening, cwd), encoding="utf-8")
        activity = ActivityRecorder()
        imported = asyncio.run(importer.import_transcript(path, activity))
        found[f"transcript {shape}"] = {
            "opening": importer.is_restricted(opening),
            "restricted": importer.transcript_is_restricted(path, opening),
            "skipped": imported.skipped, "writes": activity.writes,
        }

    found["counts"] = skip_counts()
    found["refusals"] = refusals_bytes() is not None
    found["files"] = sorted(
        str(p) for root in (Path(cwd) / ".axon", vault, Path(os.environ["AXON_DATA_ROOT"]))
        if root.exists() for p in root.rglob("*") if p.is_file()
    ) + sorted(
        p.name for p in data_root().glob("*") if p.is_file() and p.name != "privacy-skips.json"
    )
    return found


def main() -> int:
    plan = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    try:
        _set_up(plan)
    except Exception:
        traceback.print_exc()
        return SETUP_FAILED
    print(json.dumps(_drive(plan)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
