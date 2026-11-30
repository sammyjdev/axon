"""`open_store` (F1.1a door 3, [r4 11]): one identity, one DSN, no file of its own."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.pg

pytest.importorskip("testcontainers.postgres")
from typer.testing import CliRunner  # noqa: E402

from axon.__main__ import app  # noqa: E402
from axon.config.runtime import load_runtime_config  # noqa: E402
from tests._store_helpers import fresh_database, value  # noqa: E402


def _files() -> set[str]:
    config = load_runtime_config()
    roots = {config.data_root, config.engine_root / "data", Path(os.environ["AXON_DATA_ROOT"])}
    return {str(path) for root in roots if root.exists() for path in root.rglob("*")}


@pytest.mark.parametrize("identity", ["personal", "work", "", "Default"])
async def test_only_default_identity(identity: str):
    from axon.store import open_store

    before = _files()

    with pytest.raises(ValueError) as refused:
        async with open_store(identity):
            pass

    assert str(refused.value) == "only the 'default' store exists before F2.1"
    assert _files() == before


def test_no_command_creates_a_personal_store(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    from axon.store import open_store

    assert callable(open_store)
    monkeypatch.chdir(tmp_path)
    for argv in (["note", "made up"], ["status", "--repo", "p"], ["pending", "drain"]):
        result = CliRunner().invoke(app, argv)
        assert result.exit_code == 0, result.output

    assert [path for path in _files() if "personal" in Path(path).name] == []


async def test_default_store_opens_and_closes():
    from axon.store import open_store

    async with open_store("default") as store:
        assert await store.decisions.all_decisions() == []
        assert await store.sessions.get_notes("p") == []
        assert await store.activity.list_session_ids() == []
        assert await store.failures.get_recent_failures("p") == []
        assert await store.outcomes.get_outcomes_for_context("p", "ship") == []


def test_open_store_migrates_a_fresh_database(monkeypatch: pytest.MonkeyPatch):
    import asyncio

    from axon.store import open_store

    async def opened() -> None:
        async with open_store("default"):
            pass

    with fresh_database() as dsn:
        monkeypatch.setenv("AXON_PG_URL", dsn)
        asyncio.run(opened())
        count = asyncio.run(value(dsn, "SELECT count(*) FROM schema_version"))

    assert count >= 10


def test_a_database_that_is_down_fails_on_the_first_operation(monkeypatch: pytest.MonkeyPatch):
    """As before F1.1a: a command that touches no row does not need the database."""
    import asyncio

    from axon.store import open_store

    monkeypatch.setenv(
        "AXON_PG_URL", "postgresql://axon:axon@127.0.0.1:1/axon_tests_have_no_database"
    )

    async def opened() -> None:
        async with open_store("default") as store:
            with pytest.raises(OSError):
                await store.sessions.get_notes("p")

    asyncio.run(opened())


def test_the_dsn_comes_from_the_default_identity(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    from axon.store import resolve_dsn

    assert resolve_dsn("default") == os.environ["AXON_PG_URL"]

    config = tmp_path / "axon.toml"
    config.write_text(
        '[storage.postgres.identities.default]\ndsn_env = "MADE_UP_DSN"\n', encoding="utf-8"
    )
    monkeypatch.setenv("AXON_CONFIG", str(config))
    monkeypatch.setenv("MADE_UP_DSN", "postgresql://made-up@127.0.0.1:1/x")
    assert resolve_dsn("default") == "postgresql://made-up@127.0.0.1:1/x"

    monkeypatch.delenv("MADE_UP_DSN")
    with pytest.raises(RuntimeError, match="MADE_UP_DSN is not set"):
        resolve_dsn("default")


def test_the_dsn_default_is_the_shipped_one(monkeypatch: pytest.MonkeyPatch):
    from axon.config.runtime import load_runtime_config as load
    from axon.store import resolve_dsn

    monkeypatch.delenv("AXON_PG_URL")

    assert resolve_dsn("default") == load().pg_url


_TABLE = '[storage.postgres.identities.default]\ndsn_env = "MADE_UP_DSN"\n'
_MADE_UP = "postgresql://made-up@127.0.0.1:1/x"


@pytest.mark.parametrize("name", ["axon.toml", "prometheus.toml"])
def test_a_folder_file_names_no_dsn(name: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """A file of the folder a command runs in never picks the database."""
    from axon.store import resolve_dsn

    (tmp_path / name).write_text(_TABLE, encoding="utf-8")
    monkeypatch.setenv("MADE_UP_DSN", _MADE_UP)
    monkeypatch.chdir(tmp_path)

    for blank in (None, "", "   "):
        if blank is None:
            monkeypatch.delenv("AXON_CONFIG")
        else:
            monkeypatch.setenv("AXON_CONFIG", blank)
        assert resolve_dsn("default") == os.environ["AXON_PG_URL"], repr(blank)


def test_a_relative_axon_config_names_no_dsn(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    from axon.store import resolve_dsn

    (tmp_path / "axon.toml").write_text(_TABLE, encoding="utf-8")
    monkeypatch.setenv("MADE_UP_DSN", _MADE_UP)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AXON_CONFIG", "axon.toml")

    assert resolve_dsn("default") == os.environ["AXON_PG_URL"]

    # `~` is expanded first, and then the path is absolute
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("AXON_CONFIG", "~/axon.toml")
    assert resolve_dsn("default") == _MADE_UP
