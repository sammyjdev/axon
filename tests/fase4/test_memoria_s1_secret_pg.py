"""Chain 20261228-axon-analise, S1 on Postgres (crit 2, 3, 6): a refused secret writes 0
rows, an old memory with the same text stays as it is, and the import refuses the item
and goes on to the next one. Every secret-shaped value is FAKE and built at run time."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.pg

from axon import provenance  # noqa: E402
from axon.openbot.rules import sha8  # noqa: E402
from axon.store import secret_filter  # noqa: E402
from axon.store.memory import MemoryError, project_of  # noqa: E402
from tests._store_helpers import fetch, fresh_database, value  # noqa: E402
from tests.fase4._roles import invoke  # noqa: E402

PROJECT = project_of("test-agent")
VALUE8 = "Ab3x" + "Yz99"  # FAKE


@pytest.fixture
def dsn(monkeypatch):
    with fresh_database() as url:
        monkeypatch.setenv("AXON_PG_URL", url)
        yield url


async def _with_memory(call):
    from axon.store import open_store

    async with open_store("default") as store:
        return await call(store.memory)


def test_a_secret_writes_no_row(dsn):
    with pytest.raises(MemoryError) as refused:
        asyncio.run(_with_memory(lambda m: m.remember(PROJECT, f"senha: {VALUE8}")))
    assert refused.value.code == "secret_detected"
    assert asyncio.run(value(dsn, "SELECT count(*) FROM decisions")) == 0


def test_the_same_text_as_an_old_memory_with_a_secret_is_refused_and_the_old_stays(
        dsn, monkeypatch):
    text = f"acesso: password={VALUE8}"
    with monkeypatch.context() as before:  # a memory written before the filter existed
        before.setattr(secret_filter, "has_secret", lambda _t: False)
        stored, old = asyncio.run(_with_memory(lambda m: m.remember(PROJECT, text)))
    assert stored is True
    with pytest.raises(MemoryError) as refused:
        asyncio.run(_with_memory(lambda m: m.remember(PROJECT, text)))
    assert refused.value.code == "secret_detected"
    rows = asyncio.run(fetch(dsn, "SELECT id, body FROM decisions"))
    assert [(r["id"], r["body"]) for r in rows] == [(old, text)]


def test_a_text_that_only_talks_about_a_secret_is_stored(dsn):
    stored, _ = asyncio.run(_with_memory(
        lambda m: m.remember(PROJECT, "a senha do cofre mudou")))
    assert stored is True


def test_the_import_refuses_an_item_with_a_secret_and_goes_on(dsn, tmp_path, monkeypatch):
    monkeypatch.setenv("AXON_AGENT", "import-openbot")
    provenance.reset_for_tests()
    secret = f"o token = {VALUE8} do painel"
    items = [{"id": "m-1", "text": secret, "created_at": None},
             {"id": "m-2", "text": "Prefere respostas curtas", "created_at": None}]
    file = Path(tmp_path / "m.jsonl")
    file.write_text("".join(json.dumps(i) + "\n" for i in items), encoding="utf-8")
    result = invoke(["import", "openbot-memories", "--agent", "nora", str(file)],
                    {"AXON_AGENT": "import-openbot"})
    assert result.exit_code == 0, result.output
    assert f"refused m-1 {sha8(secret)} secret_detected" in result.stdout
    assert "imported m-2 " in result.stdout
    assert "imported 1, skipped 0, refused 1" in result.stdout
    assert VALUE8 not in result.output
    rows = asyncio.run(fetch(dsn, "SELECT source_session FROM decisions"))
    assert [r["source_session"] for r in rows] == ["openbot-memory:m-2"]
