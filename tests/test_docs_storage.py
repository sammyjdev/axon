"""`docs/storage.md` holds the tested way back from migration 0009 (F1.1a [new A4])."""

from __future__ import annotations

import re
from pathlib import Path

DOC = Path(__file__).resolve().parents[1] / "docs" / "storage.md"
HEADING = "## Code downgrade after 0009"
#: The statements of the plan's section Rollback, word for word.
STATEMENTS = [
    "DROP INDEX IF EXISTS uq_session_note_digest;",
    "DROP INDEX IF EXISTS uq_session_memory_digest;",
    "ALTER TABLE session_note DROP COLUMN body_digest;",
    "ALTER TABLE session_memory DROP COLUMN summary_digest;",
    "CREATE UNIQUE INDEX uq_session_note_natural"
    " ON session_note (project, md5(body), created_at);",
    "CREATE UNIQUE INDEX uq_session_memory_natural"
    " ON session_memory (project, md5(summary), raw_turns, created_at)"
    " WHERE session_id IS NULL;",
    "DELETE FROM schema_version WHERE version = '0009_digest_natural_keys';",
]


def section() -> str:
    text = DOC.read_text(encoding="utf-8")
    assert text.count(f"{HEADING}\n") == 1
    return re.split(r"^## ", text.split(f"{HEADING}\n", 1)[1], maxsplit=1, flags=re.M)[0]


def downgrade_sql() -> str:
    [block] = re.findall(r"```sql\n(.*?)```", section(), flags=re.S)
    return block


def test_0009_downgrade_section():
    text = section()
    statements = [" ".join(part.split()) + ";" for part in downgrade_sql().split(";") if
                  part.strip()]

    assert statements == STATEMENTS
    assert "'0009_digest_natural_keys'" in downgrade_sql()
    flat = " ".join(text.split())
    for words in ("one-way", "Stop every writer first", "in one transaction", "add3c9b6",
                  "096c0ef9", "Pre-`0008` code is already incompatible"):
        assert words in flat, words
