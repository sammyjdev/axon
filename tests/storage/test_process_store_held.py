"""A server keeps the store it opened at startup (F1.1a [r4 31]).

No database is needed: every DSN here is unreachable, and the first open fails.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from axon.store import (
    StoreSchemaTooNew,
    close_process_store,
    open_process_store,
    process_store,
)

_FIRST = "postgresql://axon:axon@127.0.0.1:1/axon_tests_have_no_database"
_OTHER = "postgresql://other:other@127.0.0.1:1/axon_tests_have_no_database"


def _table(variable: str) -> str:
    return f'[storage.postgres.identities.default]\ndsn_env = "{variable}"\n'


@pytest.fixture
def config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The file an absolute AXON_CONFIG names; it picks FIRST_DSN."""
    path = tmp_path / "axon.toml"
    path.write_text(_table("FIRST_DSN"), encoding="utf-8")
    monkeypatch.setenv("AXON_CONFIG", str(path))
    monkeypatch.setenv("FIRST_DSN", _FIRST)
    monkeypatch.setenv("OTHER_DSN", _OTHER)
    return path


async def test_a_held_store_reads_no_config_file(config: Path):
    opened = await open_process_store()
    try:
        config.write_text("[storage\n", encoding="utf-8")

        assert process_store() is opened
    finally:
        await close_process_store()


async def test_a_held_store_ignores_another_dsn_until_closed(
    config: Path, monkeypatch: pytest.MonkeyPatch
):
    opened = await open_process_store()
    try:
        config.write_text(_table("OTHER_DSN"), encoding="utf-8")
        monkeypatch.delenv("FIRST_DSN")

        assert process_store() is opened
        assert process_store().dsn == _FIRST
    finally:
        await close_process_store()

    assert process_store().dsn == _OTHER


async def test_a_newer_schema_drops_the_hold_and_a_down_database_does_not(
    config: Path, monkeypatch: pytest.MonkeyPatch
):
    from axon.store.opening import Store

    async def newer(self: Store) -> None:
        raise StoreSchemaTooNew("0999", "0011")

    with monkeypatch.context() as patched:
        patched.setattr(Store, "ready", newer)
        with pytest.raises(StoreSchemaTooNew):
            await open_process_store()
    config.write_text(_table("OTHER_DSN"), encoding="utf-8")
    assert process_store().dsn == _OTHER
    await close_process_store()

    # the database of this open is down: the store is held all the same
    config.write_text(_table("FIRST_DSN"), encoding="utf-8")
    opened = await open_process_store()
    try:
        config.write_text(_table("OTHER_DSN"), encoding="utf-8")

        assert process_store() is opened
    finally:
        await close_process_store()
