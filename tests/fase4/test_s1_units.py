"""S1 (Fase 4, crit 2 and 3) without a database: the switch, the role names put into SQL,
the shape of `grants.sql` and how a CLI command ends on `schema_behind`."""

from __future__ import annotations

import re

import pytest

from axon.store import pg_migrations
from axon.store.errors import StoreSchemaBehind, schema_refusal


@pytest.mark.parametrize(("value", "migrates"), [
    (None, True), ("", True), ("1", True), ("0", False), (" 0 ", False)])
def test_the_switch(monkeypatch, value, migrates):
    if value is None:
        monkeypatch.delenv("AXON_MIGRATE_ON_OPEN", raising=False)
    else:
        monkeypatch.setenv("AXON_MIGRATE_ON_OPEN", value)
    assert pg_migrations.migrate_on_open() is migrates


@pytest.mark.parametrize("name", ['a"b', "A", "x y", "1x", "x;drop", "", "a" * 64])
def test_a_role_name_that_is_not_plain_never_reaches_sql(name):
    with pytest.raises(ValueError):
        pg_migrations.grants_sql(name, "migrate")
    if name:
        with pytest.raises(ValueError):
            pg_migrations.role_name(name, "AXON_APP_ROLE")


def test_grants_sql_grants_dml_and_nothing_of_an_owner():
    full = pg_migrations.grants_sql("axon_app", "axon_migrate")
    assert "__" not in full
    sql = "\n".join(line for line in full.splitlines() if not line.startswith("--"))
    grants = " ".join(re.findall(r"GRANT\s+([^;]*?)\s+ON", sql, flags=re.S))
    for word in ("TRUNCATE", "REFERENCES", "TRIGGER", "CREATE", "ALL"):
        assert word not in grants.split(), word
    assert not re.search(r"GRANT\s+\w+\s+TO", sql)  # no membership
    assert "TO \"axon_migrate\"" in sql and sql.count("axon_migrate") == 1
    assert "schema_version" in sql


def test_schema_behind_is_found_in_a_group():
    behind = StoreSchemaBehind(["0014_adopt_definer"])
    assert behind.code == "schema_behind"
    assert schema_refusal(ExceptionGroup("g", [ValueError(), behind])) is behind
    assert "axon db migrate" in str(behind)


def test_a_command_ends_with_exit_2_on_schema_behind(monkeypatch):
    from typer.testing import CliRunner

    from axon.__main__ import app
    from axon.store.opening import Store

    async def behind(self) -> None:
        raise StoreSchemaBehind(["0014_adopt_definer"])

    monkeypatch.setattr(Store, "ready", behind)
    result = CliRunner().invoke(app, ["status"])
    assert result.exit_code == 2
    assert "schema_behind" in result.output
