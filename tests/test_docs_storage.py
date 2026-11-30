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


UPGRADE = "## Upgrading past migration 0009"


def flat(text: str) -> str:
    return " ".join(text.split())


def test_0009_upgrade_section():
    document = DOC.read_text(encoding="utf-8")
    assert document.count(f"{UPGRADE}\n") == 1
    assert document.index(f"{UPGRADE}\n") < document.index(f"{HEADING}\n")
    text = flat(re.split(r"^## ", document.split(f"{UPGRADE}\n", 1)[1], maxsplit=1, flags=re.M)[0])

    for words in (
        # which commands apply it
        "one-way", "`axon doctor`", "`axon status`", "`export`", "`rekey-repo` without `--apply`",
        "`pending drain` with an empty spool", "a hook and a server start",
        # the order
        "every older server and hook of every installation that shares the database",
        "back it up", "upgrade all of them",
        # the size, read first
        "SELECT count(*), pg_total_relation_size('session_note') FROM session_note;",
        "pg_total_relation_size('session_memory') FROM session_memory;",
        "from the command line with servers stopped",
        # what an older installation saved
        "`pending/`", "`pending-quarantine/`", "`.axon/`", "`AXON_DATA_ROOT`", "`axon note`",
        "`axon_capture_event`", "not spooled and is lost",
        # no code-only rollback
        "Do not roll the code back alone", "(#code-downgrade-after-0009)",
    ):
        assert words in text, words
    assert text.index("axon pending recover") < text.index("axon pending drain")


def test_legacy_lessons_need_the_main_database():
    text = flat(DOC.read_text(encoding="utf-8"))

    assert (
        "On the `legacy` route every lesson operation needs the main database too, to read the"
        " route" in text
    )


def test_only_this_version_on_refuses_a_newer_schema():
    first = flat(DOC.read_text(encoding="utf-8").split("\n\n")[1])

    assert "Only AXON from this change on refuses to open a store" in first
    assert "an older AXON opens it and fails to save" in first


def test_the_dsn_table_is_documented_as_axon_config_only():
    text = flat(DOC.read_text(encoding="utf-8"))

    for words in (
        "read only from the `AXON_CONFIG` file",
        "Commands, hooks and servers need `AXON_CONFIG` in their environment",
        "`identity.toml` is looked for beside that file",
        "`scripts/rekey_sessions.py` and `scripts/purge_test_artifacts.py` ignore the table",
        "`--pg-url`",
        "`scripts/axon-mirror.sh` reads `AXON_PG_URL`",
        "set the target explicitly",
    ):
        assert words in text, words
    assert "`axon.toml` can name another variable" not in text
