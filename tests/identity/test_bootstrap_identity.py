"""`axon bootstrap --identity` declares the machine once (F0.4 criteria 1, 3-6)."""

from __future__ import annotations

import os
import stat
import tomllib
from datetime import datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from axon.__main__ import app
from axon.config.runtime import load_runtime_config

runner = CliRunner()


def _run(*args: str):
    return runner.invoke(app, ["bootstrap", *args])


def _declare(root: str = "none", names: str = "none", *extra: str):
    return _run("--identity", "--restricted-root", root, "--work-projects", names, *extra)


def _gates(path: Path) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))["gates"]


def _tree(*roots: Path) -> set[Path]:
    return {p for root in roots if root.exists() for p in root.rglob("*")}


def test_declares_identity_file(no_identity, tmp_path):
    tree = tmp_path / "employer"
    tree.mkdir()

    result = _declare(str(tree), "a,b")

    assert result.exit_code == 0, result.output
    assert result.stdout == f"identity declared: store default at {no_identity}\n"
    data = tomllib.loads(no_identity.read_text(encoding="utf-8"))
    declared_at = data.pop("declared_at")
    assert declared_at.endswith("Z")
    datetime.fromisoformat(declared_at.replace("Z", "+00:00"))
    assert data == {
        "version": 1,
        "store": "default",
        "gates": {"restricted_root": str(tree), "work_projects": ["a", "b"]},
    }
    if os.name != "nt":
        assert stat.S_IMODE(no_identity.stat().st_mode) == 0o600


@pytest.mark.parametrize(
    "env,args,gates",
    [
        ({}, ["--restricted-root", "none", "--work-projects", "NONE"], ("none", [])),
        (
            {"AXON_WORK_PROJECTS": " a , B , a ", "AXON_RESTRICTED_ROOT": "{dir}"},
            [],
            ("{dir}", ["a", "b"]),
        ),
        (
            {"AXON_RESTRICTED_ROOT": "none", "AXON_WORK_PROJECTS": "none"},
            [],
            ("none", []),
        ),
    ],
)
def test_gate_values_and_errors_accepted(no_identity, monkeypatch, tmp_path, env, args, gates):
    for name, value in env.items():
        monkeypatch.setenv(name, value.format(dir=tmp_path))

    result = _run("--identity", *args)

    assert result.exit_code == 0, result.output
    assert _gates(no_identity) == {
        "restricted_root": gates[0].format(dir=tmp_path),
        "work_projects": gates[1],
    }


_ROOT_REQUIRED = (
    '--restricted-root is required (AXON_RESTRICTED_ROOT is unset): give a directory or "none"'
)
_WORK_REQUIRED = (
    "--work-projects is required (AXON_WORK_PROJECTS is unset): "
    'give a comma-separated list or "none"'
)
_NO_NAMES = "--work-projects needs at least one name, or none"


@pytest.mark.parametrize(
    "env,args,error",
    [
        ({}, ["--work-projects", "none"], _ROOT_REQUIRED),
        ({}, ["--restricted-root", "none"], _WORK_REQUIRED),
        ({"AXON_WORK_PROJECTS": " , "}, ["--restricted-root", "none"], _WORK_REQUIRED),
        ({}, ["--restricted-root", ".", "--work-projects", "none"], None),
        ({}, ["--restricted-root", "{dir}/missing", "--work-projects", "none"], None),
        (
            {"AXON_RESTRICTED_ROOT": "{dir}/missing"},
            ["--work-projects", "none"],
            "AXON_RESTRICTED_ROOT ({dir}/missing) is not an existing absolute directory: "
            "pass --restricted-root <dir> or none",
        ),
        ({}, ["--restricted-root", "none", "--work-projects", ""], _NO_NAMES),
        ({}, ["--restricted-root", "none", "--work-projects", " , "], _NO_NAMES),
    ],
)
def test_gate_values_and_errors(no_identity, monkeypatch, tmp_path, env, args, error):
    for name, value in env.items():
        monkeypatch.setenv(name, value.format(dir=tmp_path))

    result = _run("--identity", *[a.format(dir=tmp_path) for a in args])

    assert result.exit_code == 2, result.output
    assert result.stdout == ""
    if error is not None:
        assert result.stderr == error.format(dir=tmp_path) + "\n"
    else:
        assert "--restricted-root" in result.stderr
    assert not no_identity.exists()


def test_relative_axon_config_exits_2(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AXON_CONFIG", "rel/axon.toml")

    result = _declare()

    assert result.exit_code == 2, result.output
    assert "AXON_CONFIG must be an absolute path" in result.stderr
    assert not (tmp_path / "rel").exists()


def test_rerun_is_idempotent_and_replace_is_explicit(no_identity, tmp_path):
    assert _declare("none", "b,a").exit_code == 0
    first = no_identity.read_bytes()

    again = _declare("none", "A, b")
    assert again.exit_code == 0, again.output
    assert again.stdout == f"identity already declared at {no_identity}; unchanged\n"
    assert no_identity.read_bytes() == first

    other = _declare("none", "c")
    assert other.exit_code == 1
    assert other.stderr == (
        "identity file exists with different values; rerun with --replace to overwrite\n"
    )
    assert no_identity.read_bytes() == first

    replaced = _declare("none", "c", "--replace")
    assert replaced.exit_code == 0, replaced.output
    assert _gates(no_identity)["work_projects"] == ["c"]

    no_identity.write_text("version = 2\n", encoding="utf-8")
    invalid = _declare("none", "c")
    assert invalid.exit_code == 1
    assert invalid.stderr == (
        f"identity file at {no_identity} is invalid (version must be 1); rerun with --replace\n"
    )
    assert no_identity.read_text(encoding="utf-8") == "version = 2\n"

    assert _declare("none", "c", "--replace").exit_code == 0
    assert _gates(no_identity)["work_projects"] == ["c"]


@pytest.mark.parametrize(
    "args,message",
    [
        (["--identity", "--engine", "e"], "use --identity alone"),
        (["--identity", "--vault", "v"], "use --identity alone"),
        (["--identity", "--mode", "full-local"], "use --identity alone"),
        (["--identity", "--force"], "use --identity alone"),
        (["--restricted-root", "none"], "--restricted-root needs --identity"),
        (["--work-projects", "none"], "--work-projects needs --identity"),
        (["--replace"], "--replace needs --identity"),
    ],
)
def test_identity_is_exclusive(no_identity, tmp_path, monkeypatch, args, message):
    monkeypatch.chdir(tmp_path)

    result = _run(*args)

    assert result.exit_code == 2, result.output
    assert result.stderr == message + "\n"
    assert not no_identity.exists()
    assert list(tmp_path.iterdir()) == []


def test_plain_bootstrap_still_needs_engine_and_vault(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    for args, missing in ([[], "--engine"], [["--engine", "e"], "--vault"]):
        result = _run(*args)
        assert result.exit_code == 2, result.output
        assert "Missing option" in result.output
        assert missing in result.output
    assert list(tmp_path.iterdir()) == []


def test_only_the_identity_file_is_created(monkeypatch, tmp_path):
    config = tmp_path / "config" / "axon.toml"
    monkeypatch.setenv("AXON_CONFIG", str(config))
    data = load_runtime_config().data_root
    before = _tree(tmp_path, data)

    result = _declare()

    assert result.exit_code == 0, result.output
    assert _tree(tmp_path, data) - before == {config.parent, config.parent / "identity.toml"}
    text = (config.parent / "identity.toml").read_text(encoding="utf-8")
    assert tomllib.loads(text)["store"] == "default"
    assert "personal" not in {p.name for p in _tree(tmp_path, data)}
