"""The refusal record: one file, one count per refusal (F0.4 criteria 23, 35, 38)."""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime

import pytest
from typer.testing import CliRunner

from axon.__main__ import app
from axon.doctor import run_all_checks
from axon.doctor.formatters.human import format_results as human_format
from axon.identity import IdentityMissingError, require_identity
from axon.store import pending
from axon.store.pg_session_repository import PostgresSessionRepository

from ._helpers import payload, record, record_path

runner = CliRunner()
_NOW = datetime(2026, 11, 26, 12, 0, 0, tzinfo=UTC)
_F02 = {
    "count": 2,
    "last_at": "2026-11-20T12:00:00+00:00",
    "last_dir": "/repo/.axon/pending",
    "last_reason": "git does not ignore the spool directory",
}
_NAME = f"{'capture.spool_refusals':<32}"
_GITIGNORE = "        → Fix the git ignore rule for the spool, then delete {record}"
_IDENTITY = (
    "        → Run: axon bootstrap --identity (or fix the gate it names), then delete {record}"
)


class _Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return _NOW


@pytest.fixture(autouse=True)
def _pinned_clock(monkeypatch):
    monkeypatch.setattr(pending, "datetime", _Clock)


def _write(data: dict | str) -> None:
    record_path().parent.mkdir(parents=True, exist_ok=True)
    text = data if isinstance(data, str) else json.dumps(data)
    record_path().write_text(text, encoding="utf-8")


def _refuse(where: str = "/made/up") -> IdentityMissingError:
    with pytest.raises(IdentityMissingError) as refused:
        require_identity(where=where)
    return refused.value


def _doctor_lines() -> tuple[str, str]:
    out = human_format(run_all_checks()).splitlines()
    index = next(i for i, ln in enumerate(out) if _NAME in ln)
    following = out[index + 1] if index + 1 < len(out) else ""
    return out[index], following


def _status_line() -> str:
    return runner.invoke(app, ["status", "--repo", "x"]).stdout.splitlines()[1]


def test_identity_refusal_is_recorded(no_identity):
    detail = _refuse().detail

    assert record() == {
        "count": 1,
        "last_at": _NOW.isoformat(),
        "last_dir": "/made/up",
        "last_reason": detail,
        "last_code": "identity_missing",
        "count_by_code": {"identity_missing": 1},
    }
    assert _doctor_lines() == (
        f"[warn] {_NAME} 1 capture refusal(s) (identity_missing 1); "
        f"last {_NOW.isoformat()} identity_missing: {detail}",
        _IDENTITY.format(record=record_path()),
    )


def test_f02_file_without_new_keys_is_seeded(no_identity):
    _write(_F02)

    _refuse()

    entry = record()
    assert entry["count"] == 3
    assert entry["count_by_code"] == {"spool_not_ignored": 2, "identity_missing": 1}
    assert entry["last_code"] == "identity_missing"


def test_doctor_and_status_read_an_f02_file():
    _write(_F02)

    line, suggestion = _doctor_lines()

    summary = (
        f"(spool_not_ignored 2); last {_F02['last_at']} spool_not_ignored: "
        f"{_F02['last_reason']}"
    )
    assert line == f"[warn] {_NAME} 2 capture refusal(s) {summary}"
    assert suggestion == _GITIGNORE.format(record=record_path())
    assert _status_line() == (
        f"capture refusals: 2 (spool_not_ignored 2; last {_F02['last_at']} "
        f"spool_not_ignored: {_F02['last_reason']})"
    )


def test_f02_refusal_keeps_its_last_dir():
    pending.record_spool_refusal("rel/pending", "git not found")

    assert record()["last_dir"] == os.path.abspath("rel/pending")
    assert record()["last_code"] == "spool_not_ignored"


async def test_backstop_raises_without_recording(no_identity):
    with pytest.raises(IdentityMissingError):
        await PostgresSessionRepository("postgresql://unused").save_note(None)

    assert record() is None


def test_two_refusals_in_a_row_count_two(no_identity):
    _refuse()
    _refuse()

    assert record()["count"] == 2
    assert record()["count_by_code"] == {"identity_missing": 2}


def test_suggestion_follows_last_code(no_identity):
    _refuse()
    pending.record_spool_refusal("d", "git not found")

    assert _doctor_lines()[1] == _GITIGNORE.format(record=record_path())
    assert "(identity_missing 1, spool_not_ignored 1)" in _doctor_lines()[0]

    _refuse()

    assert _doctor_lines()[1] == _IDENTITY.format(record=record_path())


def test_two_writers_use_distinct_temp_files(no_identity, monkeypatch):
    sources: list[str] = []
    replace = os.replace

    def spy(src, dst):
        sources.append(os.path.basename(src))
        replace(src, dst)

    monkeypatch.setattr(pending.os, "replace", spy)

    _refuse()
    _refuse()

    pattern = rf"spool-refusals\.json\.{os.getpid()}\.[0-9a-f]{{8}}\.tmp"
    assert len(set(sources)) == 2
    assert all(re.fullmatch(pattern, name) for name in sources)
    assert list(record_path().parent.glob("*.tmp")) == []


def _hook(tmp_path):
    return runner.invoke(
        app, ["session-hook"], input=payload(tmp_path / "none.jsonl", tmp_path)
    )


def test_unwritable_record_keeps_one_line(no_identity, tmp_path):
    record_path().mkdir(parents=True)

    result = _hook(tmp_path)

    assert result.exit_code == 0, result.output
    assert result.exception is None
    (line,) = result.stderr.splitlines()
    assert line.startswith("[axon] capture refused:")


def test_missing_parent_dir_is_created(no_identity, tmp_path):
    assert not record_path().parent.exists()

    assert _hook(tmp_path).exit_code == 0

    assert record()["count"] == 1


@pytest.mark.parametrize(
    "text",
    [
        "{not json",
        json.dumps({**_F02, "count": "2"}),
        json.dumps({**_F02, "count_by_code": {"identity_missing": "1"}}),
    ],
)
def test_corrupt_record_is_shown_and_rewritten(no_identity, tmp_path, text):
    _write(text)

    line, _ = _doctor_lines()

    assert line.startswith(f"[warn] {_NAME} refusal record unreadable (")
    assert line.endswith("); it is rewritten on the next refusal")
    assert _status_line() == f"capture refusals: unreadable record at {record_path()}"

    result = _hook(tmp_path)

    assert result.exit_code == 0, result.output
    assert len(result.stderr.splitlines()) == 1
    assert record()["count"] == 1
    assert record()["count_by_code"] == {"identity_missing": 1}
