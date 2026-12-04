"""What was read is judged again before it is stored (F0.4b criterion 33)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from axon.__main__ import app
from axon.activity import importer
from axon.hooks import session_end
from axon.memory import digest
from axon.memory import transcript as reader
from tests._restricted_tree import (
    ActivityRecorder,
    Tree,
    codex_line,
    init_repo,
    make_tree,
    transcript_text,
)

runner = CliRunner()
_SURFACES = ["import_transcript", "session_save", "compact_hook"]


class _Surface:
    """One surface with everything it could store replaced by a recorder."""

    def __init__(self, name: str, tree: Tree, monkeypatch: pytest.MonkeyPatch) -> None:
        self.name = name
        self.tree = tree
        self.cwd = init_repo(tree.O / "repo")
        self.path = tree.O / "t.jsonl"
        self.path.write_text(transcript_text("codex", str(self.cwd)), encoding="utf-8")
        self.stored: list[str] = []
        self.digested: list[str] = []
        self.scans = 0
        self.on_read: Callable[[], None] = lambda: None
        self.repo = ActivityRecorder()
        self.repo.writes = self.stored

        async def save(*_a: Any, **_kw: Any) -> None:
            self.stored.append("saved")

        def digest_turns(_turns: Any) -> str:
            self.digested.append("digested")
            return "a digest"

        def summary(_path: Any) -> str:
            self.on_read()
            return "a summary"

        monkeypatch.setattr("axon.cli.pb._save_session_memory_with_spool", save)
        monkeypatch.setattr(digest, "digest_turns", digest_turns)
        monkeypatch.setattr(reader, "last_compact_summary", summary)
        self._wrap(monkeypatch, importer, "parse_codex_session")
        self._wrap(monkeypatch, reader, "parse_transcript_turns")
        scan = importer._enters_restricted

        def counted(path: Path) -> bool:
            self.scans += 1
            return scan(path)

        monkeypatch.setattr(importer, "_enters_restricted", counted)

    def _wrap(self, monkeypatch: pytest.MonkeyPatch, module: Any, name: str) -> None:
        real = getattr(module, name)

        def read(*args: Any, **kwargs: Any) -> Any:
            result = real(*args, **kwargs)
            self.on_read()
            return result

        monkeypatch.setattr(module, name, read)

    def append(self) -> None:
        """The harness enters the tree right after the surface read the file."""
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(codex_line(str(self.tree.T / "repo"), "client text"))

    def run(self) -> str:
        if self.name == "import_transcript":
            result = asyncio.run(importer.import_transcript(self.path, self.repo))
            return f"skipped: {result.skipped}"
        if self.name == "session_save":
            return runner.invoke(
                app,
                ["session", "save", "--cwd", str(self.cwd), "--transcript", str(self.path)],
            ).stderr
        payload = {"session_id": "s", "transcript_path": str(self.path), "cwd": str(self.cwd)}
        return runner.invoke(app, ["compact-hook"], input=json.dumps(payload)).stderr


_REPORTS = {
    "import_transcript": "skipped: restricted cwd",
    "session_save": "[axon] session-save: restricted session, skipped\n",
    "compact_hook": "[axon] compact-hook: restricted session, skipped\n",
}


@pytest.fixture
def surface(request, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Surface:
    return _Surface(request.param, make_tree(tmp_path, monkeypatch), monkeypatch)


@pytest.mark.parametrize("surface", _SURFACES, indirect=True)
def test_line_appended_after_first_scan(surface: _Surface):
    surface.on_read = surface.append

    report = surface.run()

    assert surface.stored == []
    assert surface.digested == []
    assert report == _REPORTS[surface.name]


@pytest.mark.parametrize("surface", _SURFACES, indirect=True)
def test_line_appended_after_first_scan_and_a_second_scan_that_fails(
    surface: _Surface, monkeypatch
):
    def fail() -> None:
        def unreadable(_path: Any) -> bool:
            raise OSError("gone")

        monkeypatch.setattr(importer, "_enters_restricted", unreadable)

    surface.on_read = fail

    report = surface.run()

    assert surface.stored == []
    assert surface.digested == []
    assert report in {
        "skipped: restricted cwd",
        "[axon] session-save: unreadable transcript, skipped (gone)\n",
        "[axon] compact-hook: unreadable transcript, skipped (gone)\n",
    }


@pytest.mark.parametrize("surface", _SURFACES, indirect=True)
def test_unchanged_transcript_is_stored(surface: _Surface):
    surface.run()

    assert surface.stored == (
        ["ingest_batch"] if surface.name == "import_transcript" else ["saved"]
    )
    assert surface.scans == 2


@pytest.mark.parametrize("surface", ["import_transcript"], indirect=True)
def test_line_appended_after_first_scan_in_the_session_end_import(
    surface: _Surface, monkeypatch
):
    surface.on_read = surface.append
    monkeypatch.setattr(
        "axon.store.pg_activity_repository.PostgresActivityRepository", lambda *_a, **_kw: surface.repo
    )

    session_end.import_transcript_step(str(surface.path), str(surface.cwd))

    assert surface.stored == []
