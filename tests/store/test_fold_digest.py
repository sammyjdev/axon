"""axon-gravacao-lenta, S1 without a database: the one `fold_digest` function, every write
of `decisions` in `src/` handling it (crit 11), the 0015 files and the scripts and docs
that list the ways back (crit 15, 16)."""

from __future__ import annotations

import ast
import hashlib
import re
import sys
from pathlib import Path

import pytest

from axon.store import memory, wayback
from axon.store.memory import fold, fold_digest
from tests.fase4._roles import invoke

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
MIGRATION = SRC / "axon" / "store" / "migrations" / "pg" / "0015_fold_digest.sql"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


@pytest.mark.parametrize(("one", "other"), [
    ("Café às 9", "CAFE AS 9"),
    ("  Café às 9 \n", "cafe as 9"),
    ("\u0301\u0300", "\u0302"),
])
def test_texts_equal_after_fold_have_one_digest(one, other):
    assert fold(one).strip() == fold(other).strip()
    assert fold_digest(one) == fold_digest(other) == _sha(fold(one).strip())


def test_the_digest_is_the_sha256_hex_of_the_folded_stripped_text():
    assert fold_digest("Café às 9") == _sha("cafe as 9")
    assert fold_digest(None) == fold_digest("") == hashlib.sha256(b"").hexdigest()
    assert fold_digest("Café às 9") != fold_digest("Café às 10")
    assert re.fullmatch(r"[0-9a-f]{64}", fold_digest("a\ud800b"))  # a lone surrogate


def test_there_is_one_digest_function():
    from axon.store import pg_decision_repository

    assert memory.fold_digest is fold_digest
    assert not hasattr(pg_decision_repository, "fold_digest") or (
        pg_decision_repository.fold_digest is fold_digest)
    defined = [p for p in SRC.rglob("*.py") if "def fold_digest" in p.read_text("utf-8")]
    assert defined == [SRC / "axon" / "store" / "memory.py"]


# --- crit 11: no write of decisions in src/ forgets the digest ---------------------------

_WRITES = re.compile(r"\b(INSERT\s+INTO|UPDATE)\s+(public\.)?decisions\b", re.I)


def _sql_strings(path: Path) -> list[str]:
    if path.suffix == ".sql":
        return [s for s in path.read_text("utf-8").split(";") if s.strip()]
    tree = ast.parse(path.read_text("utf-8"))
    return [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def _writes_of_decisions() -> list[tuple[str, str]]:
    found = []
    for path in sorted(SRC.rglob("*")):
        if path.suffix not in (".py", ".sql"):
            continue
        for sql in _sql_strings(path):
            if not _WRITES.search(sql):
                continue
            if sql.lstrip().upper().startswith("UPDATE") and not re.search(
                    r"\bbody\s*=", sql, re.I):
                continue  # an UPDATE that leaves the text as it is
            found.append((str(path.relative_to(ROOT)), sql))
    return found


def test_every_insert_or_body_update_of_decisions_in_src_writes_the_digest():
    writes = _writes_of_decisions()
    assert len(writes) >= 4, writes  # memory.py x2, pg_decision_repository.py x2
    missing = [where for where, sql in writes if "fold_digest" not in sql]
    assert not missing, f"writes of decisions without fold_digest: {missing}"


def test_the_scan_sees_a_write_that_forgets_the_digest(tmp_path, monkeypatch):
    bad = tmp_path / "axon" / "bad.py"
    bad.parent.mkdir()
    bad.write_text('SQL = ("UPDATE decisions SET body = $1" " WHERE id = $2")\n')
    monkeypatch.setattr(sys.modules[__name__], "SRC", tmp_path)
    monkeypatch.setattr(sys.modules[__name__], "ROOT", tmp_path)
    assert [w for w, sql in _writes_of_decisions() if "fold_digest" not in sql] == [
        "axon/bad.py"]


# --- crit 7 and 15: the files of 0015 ------------------------------------------------------

def _statements(text: str) -> list[str]:
    body = "\n".join(line for line in text.splitlines() if not line.startswith("--"))
    return [" ".join(s.split()) for s in body.split(";") if s.strip()]


def test_0015_adds_only_the_column_and_the_index_of_door_1():
    assert _statements(MIGRATION.read_text("utf-8")) == [
        "ALTER TABLE public.decisions ADD COLUMN IF NOT EXISTS fold_digest text",
        "CREATE INDEX IF NOT EXISTS decisions_fold_digest_idx ON public.decisions"
        " (fold_digest, identity_partition, (frontmatter->>'repo'))",
    ]
    assert "ANALYZE" not in MIGRATION.read_text("utf-8").upper().replace("-- ", "")


def test_the_way_back_of_0015_drops_the_index_the_column_and_its_row():
    assert _statements(wayback.block("0015")) == [
        "DROP INDEX IF EXISTS public.decisions_fold_digest_idx",
        "ALTER TABLE public.decisions DROP COLUMN IF EXISTS fold_digest",
        "DELETE FROM public.schema_version WHERE version = '0015_fold_digest'",
    ]


def test_way_back_0015_of_another_database_exits_3_before_connecting(monkeypatch):
    import asyncpg

    def no_connect(*a, **k):
        raise AssertionError("connected")

    monkeypatch.setattr(asyncpg, "connect", no_connect)
    result = invoke(["db", "way-back", "0015", "--database", "axon"],
                    {"AXON_PG_URL": "postgresql://u:p@127.0.0.1:1/other"})
    assert result.exit_code == 3, result.output
    assert "database_mismatch" in result.output


def test_0015_takes_no_form():
    env = {"AXON_PG_URL": "postgresql://u:p@127.0.0.1:1/axon"}
    for form in ("--read-only", "--full"):
        assert invoke(["db", "way-back", "0015", form, "--database", "axon"],
                      env).exit_code == 1


def test_the_help_lists_0015():
    result = invoke(["db", "way-back", "--help"], {})
    assert "0015" in result.output


# --- crit 16: the kit and the docs ---------------------------------------------------------

def test_the_vps_kit_expects_15_migrations():
    kit = (ROOT / "deploy" / "vps" / "ci" / "vps-kit.sh").read_text("utf-8")
    assert 'expect_out "applied 0, pending 15"' in kit
    assert 'expect_out "applied 15, pending 0"' in kit
    assert "pending 14" not in kit and "applied 14" not in kit


def test_the_rehearsal_goes_back_from_0015_before_0014():
    text = (ROOT / "deploy" / "vps" / "rehearse-migration.sh").read_text("utf-8")
    for step in ("# 4:", "# 8:"):
        block = text.split(step, 1)[1].split("\n# ", 1)[0]
        assert block.index("way-back 0015") < block.index("way-back 0014"), step
    assert 'echo "REHEARSAL PASS 10/10"' in text


@pytest.mark.parametrize("doc", ["DEPLOY-VPS.md", "storage.md", "PROJECT_OVERVIEW.md"])
def test_the_docs_name_the_way_back_of_0015(doc):
    assert "0015" in (ROOT / "docs" / doc).read_text("utf-8")


def test_the_adr_of_ad_002_is_listed():
    [adr] = (ROOT / "docs" / "decisions").glob("dec-140-*.md")
    assert "fold_digest" in adr.read_text("utf-8")
    assert f"decisions/{adr.name}" in (ROOT / "docs" / "ADR.md").read_text("utf-8")
