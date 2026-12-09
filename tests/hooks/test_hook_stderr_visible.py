"""What a hook prints reaches the person who ran git (F0.4b criterion 19)."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from axon.hooks.git_installer import HOOKS, install_hooks
from axon.hooks.husky_integration import wrapper_text
from tests._restricted_tree import init_repo, make_tree

_LINE = "[axon] git hook: restricted tree, skipped"


@pytest.mark.skipif(shutil.which("sh") is None, reason="needs a POSIX shell")
def test_skip_line_reaches_git_stderr(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    tree = make_tree(tmp_path, monkeypatch)
    repo = init_repo(tree.T / "repo")
    install_hooks(repo, partition="personal")

    # S603: argv list, no shell, fixed arguments; S607: git is looked up on PATH
    # https://docs.astral.sh/ruff/rules/subprocess-without-shell-equals-true/
    # https://docs.astral.sh/ruff/rules/start-process-with-partial-path/
    done = subprocess.run(  # noqa: S603
        ["git", "commit", "-q", "--allow-empty", "-m", "arch: a made-up choice"],  # noqa: S607
        cwd=repo, capture_output=True, text=True,
    )

    assert done.returncode == 0, done.stderr
    assert done.stderr.splitlines().count(_LINE) == 1, done.stderr


@pytest.mark.parametrize("hook", sorted(HOOKS))
def test_husky_wrapper_keeps_stderr(hook: str):
    assert wrapper_text(hook).splitlines()[1] == (
        f"AXON_PARTITION='' {sys.executable} -m axon.hooks.git_event {HOOKS[hook]} || true"
    )


@pytest.mark.parametrize("hook", sorted(HOOKS))
def test_reinstall_drops_the_redirect(hook: str, tmp_path: Path):
    hooks = tmp_path / ".git" / "hooks"
    hooks.mkdir(parents=True)
    (hooks / hook).write_text(
        "#!/usr/bin/env bash\necho mine\n\n# >>> AXON git hook >>>\n"
        f"/usr/bin/python3 -m axon.hooks.git_event {HOOKS[hook]} 2>/dev/null || true\n"
        "# <<< AXON git hook <<<\n",
        encoding="utf-8",
    )

    install_hooks(tmp_path, partition="personal")

    text = (hooks / hook).read_text(encoding="utf-8")
    assert "echo mine" in text
    assert "2>/dev/null" not in text
    assert f" -m axon.hooks.git_event {HOOKS[hook]} || true\n" in text
