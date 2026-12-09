"""Every AXON hook definition carries its own partition (Fase 3, crit 3; review F1).

The git block, the pre-commit entry and the husky or custom snippet each set
`AXON_PARTITION` for the hook's own process. A value the shell that runs `git` exported
never reaches the hook: with no partition given, the definition sets it empty and the
hook refuses (`partition_missing`).
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml
from typer.testing import CliRunner

from axon.__main__ import app
from axon.hooks import husky_integration, precommit_integration

pytestmark = pytest.mark.skipif(shutil.which("sh") is None, reason="needs a POSIX shell")


@pytest.fixture
def fake_python(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An "interpreter" that prints the partition its process got."""
    script = tmp_path / "bin" / "python"
    script.parent.mkdir()
    script.write_text('#!/bin/sh\nprintf "[%s]" "$AXON_PARTITION"\n', encoding="utf-8")
    script.chmod(0o755)
    monkeypatch.setattr(sys, "executable", str(script))
    return script


def _precommit(partition: str | None) -> str:
    (repo,) = yaml.safe_load("repos:\n" + precommit_integration.axon_repo_entry(partition))[
        "repos"]
    entry = {hook["id"]: hook["entry"] for hook in repo["hooks"]}["axon-post-commit"]
    # pre-commit runs `shlex.split(entry)` with no shell
    # S603: argv list built by AXON from this test's interpreter path
    done = subprocess.run(shlex.split(entry), env={**os.environ, "AXON_PARTITION": "client"},  # noqa: S603
                          capture_output=True, text=True, check=True)
    return done.stdout


def _husky(partition: str | None) -> str:
    done = subprocess.run(  # noqa: S603 - fixed argv, the snippet AXON prints
        ["sh", "-c", husky_integration.wrapper_text("post-commit", partition)],  # noqa: S607
        env={**os.environ, "AXON_PARTITION": "client"}, capture_output=True, text=True, check=True)
    return done.stdout


@pytest.mark.usefixtures("fake_python")
@pytest.mark.parametrize("run", [_precommit, _husky], ids=["pre-commit", "husky"])
def test_the_hook_takes_its_own_partition_never_the_shells(run):
    assert run("personal") == "[personal]"
    assert run(None) == "[]"  # empty: the hook refuses with partition_missing


def test_precommit_apply_without_a_partition_refuses(tmp_path: Path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)  # noqa: S603, S607
    cfg = tmp_path / ".pre-commit-config.yaml"
    cfg.write_bytes(b"repos: []\n")
    with patch("os.isatty", return_value=True):
        result = CliRunner().invoke(
            app, ["hooks", "install", "--apply", "--path", str(tmp_path)])
    assert result.exit_code == 2, result.output
    assert "partition_missing" in result.output
    assert cfg.read_bytes() == b"repos: []\n"
    hooks = tmp_path / ".git" / "hooks"
    assert not (hooks / "post-commit").exists() and not (hooks / "post-merge").exists()


def test_old_precommit_entries_are_not_kept_silently(tmp_path: Path):
    cfg = tmp_path / ".pre-commit-config.yaml"
    old = precommit_integration.axon_repo_entry(None).replace("env AXON_PARTITION='' ", "")
    assert "AXON_PARTITION" not in old  # an entry written before the partitions
    for entries in (old, precommit_integration.axon_repo_entry("client")):
        cfg.write_text("repos:\n" + entries, encoding="utf-8")
        with pytest.raises(ValueError, match="another partition or from before"):
            precommit_integration.merge_into(cfg, "personal")
    cfg.write_text("repos:\n" + precommit_integration.axon_repo_entry("personal"),
                   encoding="utf-8")
    assert precommit_integration.merge_into(cfg, "personal") is False
