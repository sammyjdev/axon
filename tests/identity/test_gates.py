"""When each privacy gate counts as configured (F0.4 criteria 15, 18, 32)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from axon.activity import importer
from axon.config.runtime import work_projects
from axon.identity import IdentityMissingError, require_identity, resolve_gates


def _declare(path: Path, root: str = "none", names: str = "") -> None:
    path.write_text(
        'version = 1\nstore = "default"\ndeclared_at = "2026-01-01T00:00:00Z"\n\n'
        f"[gates]\nrestricted_root = '{root}'\nwork_projects = [{names}]\n",
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    "env,file_root,configured",
    [
        (None, "none", True),
        (None, "{tree}", True),
        ("{tree}", "none", True),
        ("none", "{tree}/missing", True),
        ("  ", "none", True),
        ("{tree}/missing", "none", False),
        ("src", "none", False),
        (".", "none", False),
        (None, "{tree}/missing", False),
    ],
)
def test_restricted_root_configured(
    _identity_declared, monkeypatch, tmp_path, env, file_root, configured
):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "src").mkdir()
    tree = tmp_path.as_posix()
    _declare(_identity_declared, file_root.format(tree=tree))
    if env is not None:
        monkeypatch.setenv("AXON_RESTRICTED_ROOT", env.format(tree=tree))

    assert resolve_gates().restricted_configured is configured

    if configured:
        require_identity(record=False)
    else:
        with pytest.raises(IdentityMissingError) as refused:
            require_identity(record=False)
        assert refused.value.code == "restricted_root_unconfigured"
        assert tree not in str(refused.value)


@pytest.mark.parametrize(
    "env,file_names,expected",
    [
        (None, "", frozenset()),
        (None, '"ProjX "', {"projx"}),
        ("A, b ,a", '"projx"', {"a", "b"}),
        ("NONE", '"projx"', frozenset()),
        (" , ", '"projx"', {"projx"}),
        (" , ", None, None),
        (None, None, None),
        (None, '""', None),
        ("projx", "invalid", {"projx"}),
        (None, "invalid", None),
    ],
)
def test_work_projects_configured(_identity_declared, monkeypatch, env, file_names, expected):
    if file_names is None:
        _identity_declared.unlink()
    elif file_names == "invalid":
        _identity_declared.write_text("not = [toml", encoding="utf-8")
    else:
        _declare(_identity_declared, names=file_names)
    if env is not None:
        monkeypatch.setenv("AXON_WORK_PROJECTS", env)

    gate = resolve_gates().work_projects

    assert gate == (None if expected is None else frozenset(expected))
    assert work_projects() == set(expected or ())


@pytest.mark.parametrize(
    "root,under,restricted",
    [
        ("none", "{tree}/repo", False),
        ("{tree}", "{tree}/repo", True),
        ("{tree}", "{other}/repo", False),
        # named but unconfigured: still restricted
        ("{tree}/missing", "{tree}/missing/repo", True),
        # no root named at all
        (None, "{tree}/repo", False),
        (None, "~/dev/client-a/repo", False),
    ],
)
def test_is_restricted_gate_cases(
    _identity_declared, monkeypatch, tmp_path, root, under, restricted
):
    monkeypatch.setattr(importer, "RESTRICTED_ROOT", None)
    names = {"tree": (tmp_path / "t").as_posix(), "other": (tmp_path / "o").as_posix()}
    (tmp_path / "t").mkdir()
    if root is None:
        _identity_declared.unlink()
    else:
        _declare(_identity_declared, root.format(**names))

    assert importer.is_restricted(under.format(**names)) is restricted


def test_is_restricted_never_raises(monkeypatch):
    monkeypatch.setenv("AXON_RESTRICTED_ROOT", "~no_such_user_f04/tree")

    anywhere = os.path.abspath("made-up")

    # a root nobody can resolve cannot be shown to be elsewhere (F0.4b criteria 18, 24)
    assert importer.is_restricted(anywhere) is True
    # a cwd nobody can resolve cannot be shown to be outside the named tree
    assert importer.is_restricted("bad\x00path") is True
