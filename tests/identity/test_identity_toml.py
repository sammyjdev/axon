"""The identity writer escapes what it writes (F0.4 criterion 36)."""

from __future__ import annotations

import tomllib

import pytest
from typer.testing import CliRunner

from axon.__main__ import app
from axon.identity import format_identity


def test_round_trip_with_backslash_and_quote():
    path = "C:\\Users\\x\\employer"

    text = format_identity(path, ['a"b'], "2026-01-01T00:00:00Z")

    assert tomllib.loads(text)["gates"] == {"restricted_root": path, "work_projects": ['a"b']}


@pytest.mark.parametrize("char", ["\x00", "\n", "\x1f", "\x7f"])
def test_control_character_is_rejected(no_identity, char):
    with pytest.raises(ValueError):
        format_identity("none", [f"a{char}b"], "2026-01-01T00:00:00Z")
    with pytest.raises(ValueError):
        format_identity(f"/a{char}b", [], "2026-01-01T00:00:00Z")

    if char == "\x00":
        return  # a NUL cannot travel in argv
    result = CliRunner().invoke(
        app,
        ["bootstrap", "--identity", "--restricted-root", "none", "--work-projects", f"a{char}b"],
    )

    assert result.exit_code == 2, result.output
    assert not no_identity.exists()
