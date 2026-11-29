"""The PostCompact hook honours the restricted tree (F0.4 criterion 34)."""

from __future__ import annotations

import pytest
from typer.testing import CliRunner

from axon.__main__ import app

from ._helpers import make_repo, payload, record, spy, transcript

runner = CliRunner()


@pytest.fixture
def restricted(monkeypatch, tmp_path):
    root = tmp_path / "employer"
    root.mkdir()
    monkeypatch.setenv("AXON_RESTRICTED_ROOT", str(root))
    return root


def _compact(tmp_path, cwd, transcript_cwd=None):
    path = transcript(tmp_path / "c.jsonl", transcript_cwd or cwd, compact=True)
    return runner.invoke(app, ["compact-hook"], input=payload(path, cwd))


@pytest.mark.parametrize("through", ["payload cwd", "transcript line"])
def test_restricted_compact_is_skipped(restricted, monkeypatch, tmp_path, through):
    inside = make_repo(restricted / "repo", monkeypatch)
    outside = make_repo(tmp_path / "mine", monkeypatch)
    calls: list[str] = []
    spy(monkeypatch, calls, "axon.cli.pb._save_compact_summary", "axon.store.pending.write_pending")

    if through == "payload cwd":
        result = _compact(tmp_path, inside)
    else:
        result = _compact(tmp_path, outside, transcript_cwd=inside)

    assert result.exit_code == 0, result.output
    assert result.stderr == "[axon] compact-hook: restricted session, skipped\n"
    assert calls == []
    assert record() is None


def test_check_error_fails_closed(restricted, monkeypatch, tmp_path):
    def unreadable(*_a):
        raise OSError("boom")

    monkeypatch.setattr("axon.activity.importer.transcript_is_restricted", unreadable)
    calls: list[str] = []
    spy(monkeypatch, calls, "axon.cli.pb._save_compact_summary", "axon.store.pending.write_pending")

    result = _compact(tmp_path, make_repo(tmp_path / "mine", monkeypatch))

    assert result.exit_code == 0, result.output
    assert result.stderr == "[axon] compact-hook: unreadable transcript, skipped (boom)\n"
    assert calls == []


def test_unrestricted_compact_is_saved(restricted, monkeypatch, tmp_path):
    saved: list[dict] = []
    monkeypatch.setattr("axon.cli.pb._save_compact_summary", lambda **kw: saved.append(kw))

    result = _compact(tmp_path, make_repo(tmp_path / "mine", monkeypatch))

    assert result.exit_code == 0, result.output
    assert saved == [{"project": "mine", "summary": "a made-up summary"}]
