from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from axon.cli.pb import app
from axon.doctor import CheckStatus
from axon.doctor.checks.privacy_gates import (
    check_restricted_root,
    check_work_projects,
)


@pytest.mark.parametrize("value", [None, "", "  "])
def test_an_unset_restricted_root_without_identity_fails(
    no_identity, monkeypatch, value
) -> None:
    if value is not None:
        monkeypatch.setenv("AXON_RESTRICTED_ROOT", value)

    result = check_restricted_root()

    assert result.status is CheckStatus.FAIL
    assert result.detail == (
        "restricted_root not configured: set AXON_RESTRICTED_ROOT to an existing directory, "
        f'or declare it in {no_identity} (a path or "none")'
    )


def test_a_set_restricted_root_is_ok(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("AXON_RESTRICTED_ROOT", str(tmp_path))

    result = check_restricted_root()

    assert (result.status, result.detail) == (CheckStatus.OK, f"restricted_root: {tmp_path}")


def test_a_missing_restricted_root_fails(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("AXON_RESTRICTED_ROOT", str(tmp_path / "employer"))

    assert check_restricted_root().status is CheckStatus.FAIL


def test_a_declared_none_is_ok() -> None:
    result = check_restricted_root()

    assert (result.status, result.detail) == (
        CheckStatus.OK,
        "restricted_root: none (declared)",
    )


@pytest.mark.parametrize("value", [None, "", " , "])
def test_unset_work_projects_without_identity_fail(no_identity, monkeypatch, value) -> None:
    if value is not None:
        monkeypatch.setenv("AXON_WORK_PROJECTS", value)

    result = check_work_projects()

    assert result.status is CheckStatus.FAIL
    assert result.detail == (
        "work_projects not configured: set AXON_WORK_PROJECTS, "
        f"or declare it in {no_identity} (a list, [] for none)"
    )


def test_set_work_projects_are_counted_never_named(monkeypatch) -> None:
    monkeypatch.setenv("AXON_WORK_PROJECTS", "client-a")

    result = check_work_projects()

    assert (result.status, result.detail) == (CheckStatus.OK, "work_projects: 1 project(s)")


def test_a_declared_empty_list_is_ok() -> None:
    result = check_work_projects()

    assert (result.status, result.detail) == (CheckStatus.OK, "work_projects: 0 project(s)")


def _open_both(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("AXON_ENGINE", str(tmp_path))
    monkeypatch.setenv("AXON_DATA_ROOT", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    # Every other check passes, so the exit code shows only the privacy gates.
    monkeypatch.setattr("axon.doctor.run_all_checks", lambda **_kwargs: [])


def test_doctor_fails_on_both_unconfigured_gates(no_identity, monkeypatch, tmp_path) -> None:
    _open_both(monkeypatch, tmp_path)

    result = CliRunner().invoke(app, ["doctor"])

    assert result.exit_code == 2, result.output
    assert "restricted_root not configured" in result.stdout
    assert "work_projects not configured" in result.stdout


def test_doctor_ci_reports_both_unconfigured_gates(no_identity, monkeypatch, tmp_path) -> None:
    _open_both(monkeypatch, tmp_path)

    result = CliRunner().invoke(app, ["doctor", "--ci"])

    assert result.exit_code == 0, result.output
    by_name = {c["name"]: c for c in json.loads(result.stdout)["checks"]}
    assert by_name["privacy.restricted_root"]["status"] == "fail"
    assert by_name["privacy.work_projects"]["status"] == "fail"
