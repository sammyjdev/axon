"""Characterization of `axon activity backfill --dry-run` with no database (F1.1a [r4 1] a).

It pins what the command prints today, read at 096c0ef9. It is not a specification.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from axon.cli.pb import app

_UNREACHABLE = "postgresql://axon:axon@127.0.0.1:1/axon_tests_have_no_database"


def _transcripts(root: Path) -> tuple[Path, Path]:
    claude, codex = root / "claude", root / "codex"
    (claude / "proj").mkdir(parents=True)
    codex.mkdir()
    base = {"timestamp": "2026-10-01T10:00:00Z", "cwd": "/nonexistent/p", "sessionId": "s1"}
    lines = [
        {**base, "type": "user", "uuid": "u1",
         "message": {"role": "user", "content": "rename the vault folder"}},
        {**base, "type": "user", "uuid": "u2",
         "message": {"role": "user", "content": "GH_TOKEN=abc123 review it"}},
    ]
    (claude / "proj" / "s1.jsonl").write_text(
        "".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8"
    )
    (claude / "proj" / "notes.jsonl").write_text('{"nothing": "known"}\n', encoding="utf-8")
    meta = {"type": "session_meta", "payload": {"id": "c1", "cwd": "/nonexistent/p"}}
    message = {
        "type": "response_item", "timestamp": "2026-10-02T10:00:00Z",
        "payload": {"type": "message", "role": "user",
                    "content": [{"type": "input_text", "text": "vault backup"}]},
    }
    (codex / "r.jsonl").write_text(
        json.dumps(meta) + "\n" + json.dumps(message) + "\n", encoding="utf-8"
    )
    return claude, codex


def test_dry_run_without_a_database_counts_whole_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("AXON_PG_URL", _UNREACHABLE)
    claude, codex = _transcripts(tmp_path)

    result = CliRunner().invoke(
        app,
        ["activity", "backfill", "--claude-dir", str(claude), "--codex-dir", str(codex),
         "--dry-run"],
    )

    assert result.exit_code == 0, result.output
    assert re.fullmatch(
        r"\[axon\] backfill: no database \([^\n]+\); counting whole files\n", result.stderr
    ), result.stderr
    assert result.stdout == (
        "[dry-run] claude-code: files=1, sessions=1, events=2, redactions=1, skipped=0\n"
        "[dry-run] codex: files=1, sessions=1, events=1, redactions=0, skipped=0\n"
        "[dry-run] unknown: files=1, sessions=0, events=0, redactions=0, skipped=1\n"
    )
