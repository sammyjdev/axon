"""Database drivers stay under `axon/store/` (F1.1a [r4 8]); the CLI's path seam is gone ([new A1])."""

from __future__ import annotations

import ast
import re
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
_SRC = _REPO / "src"
_PACKAGE = _SRC / "axon"
_DRIVERS = {"asyncpg", "sqlite3"}
_ATTACH = re.compile(r"\bATTACH\b", re.IGNORECASE)


def _drivers(source: str) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level:
            names = [node.module or ""]
        else:
            continue
        found |= {name.split(".")[0] for name in names} & _DRIVERS
    return found


def test_db_drivers_only_in_store():
    assert _drivers("def f():\n    import asyncpg.exceptions\n") == {"asyncpg"}
    assert _drivers("from sqlite3 import connect\n") == {"sqlite3"}

    outside = {
        path.relative_to(_PACKAGE).as_posix(): sorted(found)
        for path in sorted(_PACKAGE.rglob("*.py"))
        if not path.is_relative_to(_PACKAGE / "store")
        # I-03 (chain 20261216-axon-fase2, plan criterion 6): consolidation talks to Postgres.
        and not path.is_relative_to(_PACKAGE / "consolidation")
        and (found := _drivers(path.read_text(encoding="utf-8")))
    }

    assert outside == {}


def test_no_attach():
    assert _ATTACH.search("attach database 'x' as y")
    assert not _ATTACH.search("an attachment, attached")

    found = [
        path.relative_to(_REPO).as_posix()
        for path in sorted(_SRC.rglob("*"))
        if path.is_file()
        and path.suffix != ".pyc"
        and _ATTACH.search(path.read_text(encoding="utf-8", errors="replace"))
    ]

    assert found == []


def test_the_db_path_seam_is_gone():
    # put together here, so this file does not hold the name it looks for
    name = "_get" + "_db_path"

    found = [
        path.relative_to(_REPO).as_posix()
        for root in (_SRC, _REPO / "tests")
        for path in sorted(root.rglob("*.py"))
        if name in path.read_text(encoding="utf-8")
    ]

    assert found == []
