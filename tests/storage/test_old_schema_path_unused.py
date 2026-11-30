"""Nothing outside `axon/store/` reaches the old schema path (F1.1a [r4 39]).

Until F1.1b the unbound stores and their `ensure_schema()` stay for the store tests.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

_PACKAGE = Path(__file__).resolve().parents[2] / "src" / "axon"
_BUILT = re.compile(r"SessionStore|FailureStore|OutcomeStore|Postgres\w*Repository")
_CALLED = ("ensure_schema", "migrate_database")


def _uses(source: str) -> list[tuple[int, str]]:
    """(line, name) of each construction of an old class and each schema call."""
    tree = ast.parse(source)
    renamed = {
        alias.asname: alias.name
        for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
        for alias in node.names if alias.asname
    }
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "attr", getattr(node.func, "id", ""))
        name = renamed.get(name, name)
        if _BUILT.fullmatch(name) or name in _CALLED:
            found.append((node.lineno, name))
    return found


def test_nothing_outside_store_reaches_the_old_schema_path():
    planted = (
        "SessionStore()", "failure_store.FailureStore(dsn)", "OutcomeStore(dsn)",
        "PostgresDecisionRepository(dsn)", "await repo.ensure_schema()",
        "migrate_database(dsn)", "from a import SessionStore as S\nS()",
    )
    assert [p for p in planted if not _uses(p)] == []
    assert _uses("store: SessionStore = opened.sessions\nawait store.init()") == []

    found = [
        f"src/axon/{rel}:{line} {name}"
        for path in sorted(_PACKAGE.rglob("*.py"))
        if not (rel := path.relative_to(_PACKAGE).as_posix()).startswith("store/")
        for line, name in _uses(path.read_text(encoding="utf-8"))
    ]

    assert found == []
