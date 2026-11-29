"""`axon doctor` fails on an undeclared machine (F0.4 criteria 21, 22, 31)."""

from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from axon.__main__ import app

runner = CliRunner()
_NAME = f"{'capture.identity':<32}"
_RUN = "        → Run: axon bootstrap --identity"


class _Store:
    def __init__(self, *_a, **_kw):
        pass

    async def init(self):
        return None

    async def latest_decision_ts(self):
        return None

    async def close(self):
        return None


@pytest.fixture(autouse=True)
def _no_database(monkeypatch, tmp_path):
    monkeypatch.setattr("axon.store.session_store.SessionStore", _Store)
    monkeypatch.chdir(tmp_path)


def test_doctor_fails_without_identity(no_identity):
    result = runner.invoke(app, ["doctor"])

    assert result.exit_code == 2, result.output
    lines = result.stdout.splitlines()
    line = f"[FAIL] {_NAME} no identity declaration at {no_identity}"
    assert lines[lines.index(line) + 1] == _RUN

    no_identity.write_text("version = 2\n", encoding="utf-8")
    result = runner.invoke(app, ["doctor"])

    assert result.exit_code == 2, result.output
    lines = result.stdout.splitlines()
    line = f"[FAIL] {_NAME} invalid identity at {no_identity}: version must be 1"
    assert lines[lines.index(line) + 1] == _RUN + " --replace"


def test_doctor_ok_with_identity(_identity_declared):
    result = runner.invoke(app, ["doctor"])

    line = f"[ ok ] {_NAME} declared: store default ({_identity_declared})"
    assert line in result.stdout.splitlines()
    assert result.exit_code != 2, result.output


def test_privacy_gates_count_in_exit_code(monkeypatch, tmp_path):
    monkeypatch.setattr("axon.doctor.run_all_checks", lambda **_kw: [])
    assert runner.invoke(app, ["doctor"]).exit_code == 0

    monkeypatch.setenv("AXON_RESTRICTED_ROOT", str(tmp_path / "missing"))
    result = runner.invoke(app, ["doctor"])

    assert result.exit_code == 2, result.output
    assert f"[FAIL] {'privacy.restricted_root':<32}" in result.stdout


def test_ci_json_lists_identity_and_gates(no_identity):
    result = runner.invoke(app, ["doctor", "--ci"])

    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert data["version"] == "1"
    status = {c["name"]: c["status"] for c in data["checks"]}
    assert status["capture.identity"] == "fail"
    assert status["privacy.restricted_root"] == "fail"
    assert status["privacy.work_projects"] == "fail"
    assert "capture.spool_refusals" in status
    assert runner.invoke(app, ["doctor"]).exit_code == 2
