"""Every table comes from a numbered migration (F1.1a [r4 39])."""

from __future__ import annotations

import ast
import re
from pathlib import Path

_PACKAGE = Path(__file__).resolve().parents[2] / "src" / "axon"
_DDL = re.compile(r"CREATE\s+TABLE|ALTER\s+TABLE|CREATE\s+(UNIQUE\s+)?INDEX", re.IGNORECASE)
#: The runner creates its own bookkeeping table. `LessonStore.init` creates the table of
#: the legacy lessons database until F1.1d removes that route (door 16).
_ALLOWED = {"store/pg_migrations.py", "store/lessons.py"}


def _ddl(source: str) -> list[int]:
    lines = []
    for node in ast.walk(ast.parse(source)):
        text = None
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value
        elif isinstance(node, ast.JoinedStr):
            text = "".join(
                part.value if isinstance(part, ast.Constant) else "x" for part in node.values
            )
        if text and _DDL.search(text):
            lines.append(node.lineno)
    return lines


def test_ddl_only_in_migrations():
    for planted in ("a = 'create table x ()'", "b = f'ALTER TABLE {a}'",
                    "c = '''CREATE\n UNIQUE INDEX y'''", "d = 'CREATE INDEX z'"):
        assert _ddl(planted), planted

    found = {
        rel: lines
        for path in sorted(_PACKAGE.rglob("*.py"))
        if (rel := path.relative_to(_PACKAGE).as_posix()) not in _ALLOWED
        and (lines := _ddl(path.read_text(encoding="utf-8")))
    }

    assert found == {}


def test_the_moved_tables_are_in_migrations():
    sql = "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted((_PACKAGE / "store" / "migrations" / "pg").glob("*.sql"))
    )

    tables = set(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", sql))
    assert {"decisions", "adr", "failure_record", "outcome_record", "lessons", "store_meta"} <= (
        tables
    )
