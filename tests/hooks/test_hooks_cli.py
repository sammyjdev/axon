"""Smoke tests for pb hooks install (dec-113)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from axon.cli.pb import app
from axon.hooks.precommit_integration import dry_run_message

runner = CliRunner()


def _init_git(root: Path) -> None:
    (root / ".git" / "hooks").mkdir(parents=True, exist_ok=True)


def stub_precommit(bin_dir: Path, monkeypatch: pytest.MonkeyPatch, script: str) -> None:
    """Put a ``pre-commit`` that runs ``script`` (Python, cwd = the repo) first on PATH."""
    bin_dir.mkdir()
    body = bin_dir / "stub.py"
    body.write_text(script, encoding="utf-8")
    if os.name == "nt":
        (bin_dir / "pre-commit.cmd").write_text(f'@"{sys.executable}" "{body}" %*\n')
    else:
        launcher = bin_dir / "pre-commit"
        launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{body}" "$@"\n')
        launcher.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")


# Writes the two lines of a real driver that AXON verifies.
WRITES_DRIVERS = """
import pathlib, sys
config = sys.argv[sys.argv.index("--config") + 1]
for flag, hook_type in zip(sys.argv, sys.argv[1:]):
    if flag == "--hook-type":
        driver = pathlib.Path(".git", "hooks", hook_type)
        driver.write_text(
            f"#!/bin/sh\\nARGS=(hook-impl --config={config} --hook-type={hook_type})\\n"
        )
        driver.chmod(0o755)
"""


class TestHooksInstall:
    def test_dry_run_for_pre_commit_framework(self, tmp_path: Path) -> None:
        _init_git(tmp_path)
        (tmp_path / ".pre-commit-config.yaml").write_text("repos: []\n")
        result = runner.invoke(app, ["hooks", "install", "--path", str(tmp_path)])
        assert result.exit_code == 0
        assert "pre-commit framework" in result.stdout
        assert "axon-post-commit" in result.stdout
        cfg = tmp_path / ".pre-commit-config.yaml"
        preview = dry_run_message(cfg) + "\n"
        assert preview in result.stdout
        assert (
            "would run: pre-commit install --config .pre-commit-config.yaml "
            "--hook-type post-commit --hook-type post-merge\n"
        ) in result.stdout.split(preview)[1]
        assert "already in" not in result.stdout
        # No mutation without --apply
        assert cfg.read_bytes() == b"repos: []" + os.linesep.encode()
        assert not list((tmp_path / ".git" / "hooks").iterdir())

    def test_apply_in_non_tty_refuses(self, tmp_path: Path) -> None:
        _init_git(tmp_path)
        (tmp_path / ".pre-commit-config.yaml").write_text("repos: []\n")
        # Force no-TTY deterministically (a real terminal leaves os.isatty(0)
        # True and the refusal path unexercised).
        with patch("os.isatty", return_value=False):
            result = runner.invoke(
                app, ["hooks", "install", "--path", str(tmp_path), "--apply"]
            )
        assert result.exit_code == 1
        assert "TTY" in result.stderr

    def test_apply_in_tty_mutates_pre_commit_config(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stub_precommit(tmp_path / "bin", monkeypatch, WRITES_DRIVERS)
        _init_git(tmp_path)
        (tmp_path / ".pre-commit-config.yaml").write_text("repos: []\n")
        with patch("os.isatty", return_value=True):
            result = runner.invoke(
                app, ["hooks", "install", "--path", str(tmp_path), "--apply",
                      "--partition", "personal"]
            )
        assert result.exit_code == 0
        text = (tmp_path / ".pre-commit-config.yaml").read_text()
        assert "axon-post-commit" in text

    def test_husky_dry_run_shows_paste_text(self, tmp_path: Path) -> None:
        _init_git(tmp_path)
        (tmp_path / "package.json").write_text(json.dumps({"husky": {}}))
        result = runner.invoke(app, ["hooks", "install", "--path", str(tmp_path)])
        assert result.exit_code == 0
        assert "husky" in result.stdout.lower()
        assert "post-commit" in result.stdout

    def test_husky_refuses_to_mutate_with_apply(self, tmp_path: Path) -> None:
        _init_git(tmp_path)
        (tmp_path / "package.json").write_text(json.dumps({"husky": {}}))
        with patch("os.isatty", return_value=True):
            result = runner.invoke(
                app, ["hooks", "install", "--path", str(tmp_path), "--apply"]
            )
        assert result.exit_code == 0
        assert "manual paste" in result.stdout.lower()
        # No .husky/ files mutated by AXON
        assert not (tmp_path / ".husky").exists()

    def test_non_git_repo_errors(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["hooks", "install", "--path", str(tmp_path)])
        assert result.exit_code == 1

    def test_status_shows_toolchain(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        _init_git(tmp_path)
        monkeypatch.chdir(tmp_path)
        result = runner.invoke(app, ["hooks", "status"])
        assert result.exit_code == 0
        assert "toolchain" in result.stdout
