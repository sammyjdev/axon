"""`axon init` says capture is closed until the machine is declared (F0.4 criterion 7)."""

from __future__ import annotations

from typer.testing import CliRunner

from axon.__main__ import app
from tests.cli.test_spool_not_committable import _git

_NOTE = "note: no identity declared; capture refuses until: axon bootstrap --identity"


def test_init_prints_the_note_without_identity(no_identity, tmp_path):
    _git(tmp_path, "init")

    result = CliRunner().invoke(app, ["init", str(tmp_path)])

    assert result.exit_code == 0, result.output
    assert result.stdout.splitlines().count(_NOTE) == 1
    assert ".axon/" in (tmp_path / ".gitignore").read_text(encoding="utf-8").splitlines()


def test_init_is_silent_with_identity(tmp_path):
    _git(tmp_path, "init")

    result = CliRunner().invoke(app, ["init", str(tmp_path)])

    assert result.exit_code == 0, result.output
    assert _NOTE not in result.output
