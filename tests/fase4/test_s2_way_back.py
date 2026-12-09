"""S2 (Fase 4, crit 6 and 7): the ways back of 0014 and 0013 as `axon db way-back`.
The database parts run in CI, on a database of their own with the three roles."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from axon.store import wayback
from tests.fase4._roles import invoke

DOC = Path(__file__).resolve().parents[2] / "docs" / "storage.md"


def _section(text: str, heading: str, level: str = "## ") -> str:
    rest = text.split(f"{heading}\n", 1)[1]
    return re.split(rf"^{level}", rest, maxsplit=1, flags=re.M)[0]


def _sql(sub: str) -> list[str]:
    section = _section(DOC.read_text(encoding="utf-8"), "## Code downgrade after 0013")
    return re.findall(r"```sql\n(.*?)```", _section(section, sub, "### "), flags=re.S)


def _body(name: str) -> str:
    """The shipped block without its two header lines."""
    return "".join(
        line for line in wayback.block(name).splitlines(keepends=True)
        if not line.startswith("-- "))


def test_the_shipped_blocks_are_the_documented_ones():
    assert _body("0013_read_only") == _sql("### Read-only way back (the default)")[0]
    assert _body("0013_full") == _sql("### Full way back")[1]
    assert "DROP FUNCTION IF EXISTS provenance.adopt_legacy" in wayback.block("0014")


@pytest.mark.parametrize(("dsn", "name"), [
    ("postgresql:///axon?host=/var/run/postgresql&user=axon_app", "axon"),
    ("postgresql://u:p@127.0.0.1:5432/axon_rehearsal", "axon_rehearsal"),
    ("postgresql:///?host=/run&dbname=axon_restore_test", "axon_restore_test"),
    ("postgresql://127.0.0.1", None),
])
def test_the_database_of_a_dsn(dsn, name):
    assert wayback.dsn_database(dsn) == name


@pytest.mark.parametrize("args", [
    ["0014"], ["0013", "--read-only"], ["0013", "--full"]])
def test_another_database_exits_3_before_connecting(monkeypatch, args):
    import asyncpg

    def no_connect(*a, **k):
        raise AssertionError("connected")

    monkeypatch.setattr(asyncpg, "connect", no_connect)
    result = invoke(["db", "way-back", *args, "--database", "axon"],
                    {"AXON_PG_URL": "postgresql://u:p@127.0.0.1:1/other"})
    assert result.exit_code == 3, result.output
    assert "database_mismatch" in result.output


def test_0013_takes_exactly_one_form():
    env = {"AXON_PG_URL": "postgresql://u:p@127.0.0.1:1/axon"}
    assert invoke(["db", "way-back", "0013", "--database", "axon"], env).exit_code == 1
    assert invoke(["db", "way-back", "0013", "--read-only", "--full", "--database", "axon"],
                  env).exit_code == 1
    assert invoke(["db", "way-back", "0014", "--full", "--database", "axon"], env).exit_code == 1


# --- the rehearsal script (it runs for real in the vps-kit job, crit 28) ----------------

SCRIPT = Path(__file__).resolve().parents[2] / "deploy" / "vps" / "rehearse-migration.sh"


@pytest.mark.skipif(__import__("os").geteuid() == 0, reason="checks the non-root refusal")
def test_the_rehearsal_refuses_without_root():
    import subprocess

    done = subprocess.run(["bash", str(SCRIPT), "--lock", "/nonexistent"],  # noqa: S603, S607
                          capture_output=True, text=True, check=False)
    assert done.returncode == 2
    assert "run as root" in done.stderr


def test_the_rehearsal_has_ten_steps_and_only_its_database():
    text = SCRIPT.read_text(encoding="utf-8")
    steps = sorted({int(n) for n in re.findall(r"(?:expect_exit|pass|fail) (\d+)\b", text)})
    assert steps == list(range(1, 11))
    assert 'if [ "$DB" != axon_rehearsal ]' in text
    assert "REHEARSAL PASS 10/10" in text
    assert "dropdb" in text and "runuser -u postgres" in text
    assert "PGPASSWORD" not in text and "password=" not in text
