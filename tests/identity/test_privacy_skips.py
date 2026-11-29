"""The path-free counter of restricted-tree skips (F0.4b criteria 16 and 22)."""

from __future__ import annotations

import asyncio
import json
import os
import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from axon.__main__ import app
from axon.hooks import git_event
from tests._restricted_tree import (
    Tree,
    call_tool,
    init_repo,
    make_tree,
    record_mcp_stores,
    refusals_bytes,
    set_session_root,
    signal_commit,
    skips_path,
)
from tests.cli.test_status_spool_refusals import _StoreDown

runner = CliRunner()
_EVENTS = {
    "git_commit", "git_post_merge", "cli_note", "cli_session_note", "cli_adr_add", "mcp_write"
}
_OUTCOMES = {"skipped", "refused", "denied", "unclear"}


@pytest.fixture
def tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Tree:
    tree = make_tree(tmp_path, monkeypatch)
    signal_commit(init_repo(tree.T / "repo"))
    monkeypatch.chdir(tree.T / "repo")
    monkeypatch.setattr("axon.store.session_store.SessionStore", _StoreDown)
    monkeypatch.setattr("axon.hooks.git_event.SessionStore", _StoreDown)
    return tree


def _status() -> list[str]:
    result = runner.invoke(app, ["status", "--repo", "axon"])
    assert isinstance(result.exception, ConnectionRefusedError), "setup: the store is down"
    assert result.exit_code == 1
    return result.stdout.splitlines()


def _doctor_line() -> list[str]:
    result = runner.invoke(app, ["doctor"])
    return [line for line in result.stdout.splitlines() if "capture.spool_refusals" in line]


def _note() -> None:
    result = runner.invoke(app, ["note", "a made-up note"])
    assert result.exit_code == 1, result.output
    assert result.stderr.count("\n") == 1, result.stderr
    assert result.stderr.startswith("restricted tree: axon note refused in "), result.stderr


def _act(surface: str, monkeypatch: pytest.MonkeyPatch) -> tuple[str, str]:
    if surface == "git":
        assert git_event.main(["commit"]) == 0
        return "git_commit", "skipped"
    if surface == "note":
        _note()
        return "cli_note", "refused"
    if surface == "adr":
        assert runner.invoke(app, ["adr", "add", "-p", "p", "--title", "t"]).exit_code == 1
        return "cli_adr_add", "refused"
    recorder = record_mcp_stores(monkeypatch)
    set_session_root(monkeypatch, os.getcwd())
    asyncio.run(call_tool("axon_capture", {"summary": "a made-up choice", "repo": "p"}))
    assert recorder.writes == []
    return "mcp_write", "denied"


@pytest.mark.parametrize("surface", ["git", "note", "adr", "mcp"])
def test_tree_skips_are_counted_not_refused(surface, tree, monkeypatch):
    monkeypatch.setattr("typer.prompt", lambda *_a, **_kw: "typed")
    before = (_status()[1], _doctor_line(), refusals_bytes())
    assert before[1], "setup: doctor prints the refusal line"
    assert refusals_bytes() is None

    event, outcome = _act(surface, monkeypatch)

    assert (_status()[1], _doctor_line(), refusals_bytes()) == before
    text = skips_path().read_text(encoding="utf-8")
    data = json.loads(text)
    assert set(data) == {"version", "counts", "last_at", "last_event", "last_outcome"}
    assert data["version"] == 1
    assert data["counts"] == {event: {outcome: 1}}
    assert (data["last_event"], data["last_outcome"]) == (event, outcome)
    assert event in _EVENTS and outcome in _OUTCOMES
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", data["last_at"])
    assert "/" not in text and "\\" not in text
    assert "made-up" not in text and "typed" not in text and "client" not in text
    assert _status()[2] == (
        f"privacy skips (info): 1 ({event} {outcome} 1; last {data['last_at']} {event} {outcome})"
    )


def test_status_line_exact(tree, monkeypatch):
    assert _status()[2] == "privacy skips (info): 0"

    class Clock:
        @staticmethod
        def now(tz):
            from datetime import datetime

            return datetime(2026, 12, 1, 10, 0, 0, tzinfo=tz)

    monkeypatch.setattr("axon.store.privacy_skips.datetime", Clock)
    assert git_event.main(["commit"]) == 0
    _note()

    assert _status()[2] == (
        "privacy skips (info): 2 (cli_note refused 1, git_commit skipped 1; "
        "last 2026-12-01T10:00:00Z cli_note refused)"
    )


_CORRUPT = {
    "not JSON": b"{not json",
    "not an object": b"[]",
    "count of the wrong type": b'{"version": 1, "counts": {"git_commit": {"skipped": "1"}}, '
    b'"last_at": "x", "last_event": "git_commit", "last_outcome": "skipped"}',
    "not UTF-8": b"\xff\xfe",
    "unknown event": b'{"version": 1, "counts": {"/secret/path": {"skipped": 1}}, '
    b'"last_at": "x", "last_event": "git_commit", "last_outcome": "skipped"}',
    "event a list": b'{"version": 1, "counts": {}, '
    b'"last_at": "x", "last_event": [], "last_outcome": "skipped"}',
    "outcome an object": b'{"version": 1, "counts": {}, '
    b'"last_at": "x", "last_event": "git_commit", "last_outcome": {}}',
}
_UNREADABLE = "privacy skips (info): unreadable record"


def _write_record(content: bytes) -> None:
    skips_path().parent.mkdir(parents=True, exist_ok=True)
    skips_path().write_bytes(content)


@pytest.mark.parametrize("surface", ["git", "note"])
def test_unwritable_and_corrupt_record(surface, tree, monkeypatch, capsys):
    # a directory where the record goes: it can be neither read nor replaced
    skips_path().mkdir(parents=True)
    (skips_path() / "kept").write_text("x", encoding="utf-8")
    assert _status()[2] == _UNREADABLE
    capsys.readouterr()

    if surface == "git":
        assert git_event.main(["commit"]) == 0
        assert capsys.readouterr().err == "[axon] git hook: restricted tree, skipped\n"
    else:
        _note()

    assert (skips_path() / "kept").read_text(encoding="utf-8") == "x"
    assert [p.name for p in skips_path().parent.glob("privacy-skips*")] == ["privacy-skips.json"]
    assert _status()[2] == _UNREADABLE


@pytest.mark.parametrize("kind", sorted(_CORRUPT))
def test_corrupt_status_before_and_after_successful_rewrite(kind, tree):
    _write_record(_CORRUPT[kind])
    assert _status()[2] == _UNREADABLE

    _note()

    data = json.loads(skips_path().read_text(encoding="utf-8"))
    assert data["counts"] == {"cli_note": {"refused": 1}}
    assert set(data) == {"version", "counts", "last_at", "last_event", "last_outcome"}
    assert _status()[2] == (
        f"privacy skips (info): 1 (cli_note refused 1; last {data['last_at']} cli_note refused)"
    )


@pytest.mark.parametrize("surface", ["git", "note", "mcp"])
def test_corrupt_rewrite_failure_preserves_bytes(surface, tree, monkeypatch, capsys):
    _write_record(_CORRUPT["not JSON"])
    replace = os.replace

    def failing(src, dst, *args, **kwargs):
        if Path(dst) == skips_path():
            raise PermissionError("read-only")
        return replace(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "replace", failing)
    if surface == "git":
        capsys.readouterr()
        assert git_event.main(["commit"]) == 0
        assert capsys.readouterr().err == "[axon] git hook: restricted tree, skipped\n"
    else:
        _act(surface, monkeypatch)

    assert skips_path().read_bytes() == _CORRUPT["not JSON"]
    assert [p.name for p in skips_path().parent.glob("privacy-skips*")] == ["privacy-skips.json"]
    assert _status()[2] == _UNREADABLE
