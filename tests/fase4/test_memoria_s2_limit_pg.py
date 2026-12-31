"""Chain 20261228-axon-analise, S2 on Postgres (crit 9, 11-15): a memory is stored whole up
to the limit, the same-text check is on the whole text, the import applies the same limit,
old rows never change, and the code of master reads a long memory whole."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.pg

from axon import provenance  # noqa: E402
from axon.openbot.rules import sha8  # noqa: E402
from axon.store import memory as memory_mod  # noqa: E402
from axon.store.memory import MemoryError, project_of  # noqa: E402
from tests._store_helpers import fetch, fresh_database  # noqa: E402
from tests.fase4._roles import invoke  # noqa: E402

PROJECT = project_of("test-agent")


@pytest.fixture
def dsn(monkeypatch):
    monkeypatch.delenv("AXON_MEMORY_MAX_CHARS", raising=False)
    with fresh_database() as url:
        monkeypatch.setenv("AXON_PG_URL", url)
        yield url


async def _with_memory(call):
    from axon.store import open_store

    async with open_store("default") as store:
        return await call(store.memory)


def _remember(text: str):
    return asyncio.run(_with_memory(lambda m: m.remember(PROJECT, text)))


def _text(n: int, tail: str = "") -> str:
    """`n` characters of plain words, ending with `tail`."""
    body = ("palavra comum do agente " * (n // 24 + 2))[: n - len(tail)]
    return body + tail


def _row(dsn: str, memory_id: str) -> dict:
    rows = asyncio.run(fetch(dsn, "SELECT body, frontmatter FROM decisions WHERE id = $1",
                             memory_id))
    row = rows[0]
    front = row["frontmatter"]
    return {"body": row["body"],
            "summary": (json.loads(front) if isinstance(front, str) else front)["summary"]}


# --- crit 9: whole body, summary of 250 ------------------------------------------------


@pytest.mark.parametrize("text", [
    _text(1), _text(250), _text(251), _text(2000), _text(2000, "é😀"), _text(1999, "😀"),
], ids=["1", "250", "251", "2000", "accent-emoji-at-1999-2000", "emoji-at-1999"])
def test_a_text_up_to_2000_is_stored_whole_with_a_summary_of_250(dsn, text):
    stored, memory_id = _remember(text)
    assert stored is True
    row = _row(dsn, memory_id)
    assert row["body"] == text
    assert row["summary"] == text[:250]


def test_past_2000_writes_no_row(dsn):
    with pytest.raises(MemoryError) as refused:
        _remember(_text(2001))
    assert refused.value.code == "text_too_long"
    assert asyncio.run(fetch(dsn, "SELECT id FROM decisions")) == []


# --- crit 11: a lower limit, and recall with an invalid one ----------------------------


def test_a_limit_of_500_refuses_501_and_stores_500(dsn, monkeypatch):
    monkeypatch.setenv("AXON_MEMORY_MAX_CHARS", "500")
    with pytest.raises(MemoryError) as refused:
        _remember(_text(501))
    assert refused.value.code == "text_too_long"
    stored, _ = _remember(_text(500))
    assert stored is True


def test_an_invalid_limit_refuses_the_write_and_recall_still_works(dsn, monkeypatch):
    from axon.mcp import memory_tools

    stored, memory_id = _remember("o digest sai as nove no horario de brasilia")
    assert stored is True
    monkeypatch.setenv("AXON_MEMORY_MAX_CHARS", "abc")
    with pytest.raises(MemoryError) as refused:
        _remember("outro fato do digest")
    assert refused.value.code == "invalid_memory_limit"

    async def recall(store):
        monkeypatch.setattr(memory_tools, "_store", lambda: store)
        return await memory_tools.axon_recall("digest")

    answer = asyncio.run(_with_memory(recall))
    assert answer.startswith(f"- {memory_id} (")
    assert len(asyncio.run(fetch(dsn, "SELECT id FROM decisions"))) == 1


# --- crit 12: the same whole text ------------------------------------------------------


async def _insert_cut(store, text: str) -> str:
    """A memory as master wrote it: `body` cut at 250."""
    stored, memory_id = await store.remember(PROJECT, text[:250])
    assert stored is True
    return memory_id


def test_a_long_text_whose_cut_version_exists_is_a_new_memory(dsn):
    text = _text(800, " fim do fato longo")
    old = asyncio.run(_with_memory(lambda m: _insert_cut(m, text)))
    stored, new = _remember(text)
    assert stored is True and new != old
    again, same = _remember(text.upper())
    assert (again, same) == (False, new)


# --- crit 13: the import -----------------------------------------------------------------


def _jsonl(path: Path, items: list[tuple[str, str]]) -> Path:
    path.write_text("".join(json.dumps({"id": i, "text": t, "created_at": None}) + "\n"
                            for i, t in items), encoding="utf-8")
    return path


def _import(path: Path):
    return invoke(["import", "openbot-memories", "--agent", "test-agent", str(path)],
                  {"AXON_AGENT": "import-openbot"})


def test_the_import_takes_2000_refuses_2001_and_goes_on(dsn, tmp_path, monkeypatch):
    monkeypatch.setenv("AXON_AGENT", "import-openbot")
    provenance.reset_for_tests()
    long_ok, too_long = _text(2000), _text(2001)
    result = _import(_jsonl(tmp_path / "m.jsonl", [
        ("m-1", long_ok), ("m-2", too_long), ("m-3", "Prefere respostas curtas")]))
    assert result.exit_code == 0, result.output
    assert "imported m-1 " in result.stdout
    assert f"refused m-2 {sha8(too_long)} text_too_long" in result.stdout
    assert "imported m-3 " in result.stdout
    rows = asyncio.run(fetch(dsn, "SELECT source_session, body FROM decisions ORDER BY id"))
    assert [(r["source_session"], r["body"]) for r in rows] == [
        ("openbot-memory:m-1", long_ok), ("openbot-memory:m-3", "Prefere respostas curtas")]


# --- crit 14: old rows never change, no migration --------------------------------------

_HASH = (
    "SELECT md5(string_agg(concat_ws('|', id, body, frontmatter::text, identity_partition,"
    " coalesce(origin_agent, '-'), coalesce(origin_session, '-'),"
    " coalesce(origin_commit, '-'), coalesce(source_session, '-')), E'\\n' ORDER BY id))"
    " FROM decisions WHERE id = ANY($1::text[])"
)


async def _legacy_copy(dsn: str, model: str, new_id: str) -> None:
    """A copy of `model` as a legacy row adopted into its partition: no origin at all. The
    guard refuses such an INSERT today, so the test database (superuser) turns the user
    triggers off for that one statement, as the rows written before 0013 never met them."""
    import asyncpg

    con = await asyncpg.connect(dsn)
    try:
        async with con.transaction():
            await con.execute("ALTER TABLE decisions DISABLE TRIGGER USER")
            await con.execute(
                "INSERT INTO decisions (id, frontmatter, body, vault_path, created_at,"
                " identity_partition, origin_agent, origin_session, origin_commit,"
                " source_session) SELECT $1, frontmatter, body, NULL, created_at,"
                " identity_partition, NULL, NULL, NULL, NULL FROM decisions WHERE id = $2",
                new_id, model)
            await con.execute("ALTER TABLE decisions ENABLE TRIGGER USER")
    finally:
        await con.close()


def test_old_rows_keep_their_hash_and_no_migration_is_pending(dsn, tmp_path, monkeypatch):
    from axon.store.pg_migrations import PG_MIGRATIONS_DIR, applied_versions, pending_versions

    short = _remember("o digest sai as nove")[1]
    cut = asyncio.run(_with_memory(lambda m: _insert_cut(m, _text(800))))
    model = _remember("uma memoria antiga sem origem declarada")[1]
    no_origin = "dec-900"
    asyncio.run(_legacy_copy(dsn, model, no_origin))
    monkeypatch.setenv("AXON_AGENT", "import-openbot")
    provenance.reset_for_tests()
    with monkeypatch.context() as before:  # imported before the limit existed
        before.setattr(memory_mod, "memory_max_chars", lambda: 5000)
        imported = asyncio.run(_with_memory(lambda m: m.import_item(
            PROJECT, "m-old", _text(3000, " importada longa"), None)))[1]
    monkeypatch.setenv("AXON_AGENT", "test-agent")
    provenance.reset_for_tests()
    old = [short, cut, no_origin, imported]
    before_hash = asyncio.run(fetch(dsn, _HASH, old))[0]["md5"]

    async def recall(store):
        return memory_mod.rank(await store.all_of(PROJECT), "digest memoria importada", 5)

    assert asyncio.run(_with_memory(recall))
    assert _remember("um fato novo depois da mudanca")[0] is True
    monkeypatch.setenv("AXON_AGENT", "import-openbot")
    provenance.reset_for_tests()
    result = _import(_jsonl(tmp_path / "m.jsonl", [
        ("m-old", _text(3000, " importada longa")), ("m-new", "Prefere respostas curtas")]))
    assert result.exit_code == 0, result.output
    assert "imported m-new " in result.stdout
    exported = invoke(["export", "openbot-memories", "--agent", "test-agent", "--origin",
                       "import-openbot", "--since", "2026-01-01", "--out",
                       str(tmp_path / "back.jsonl")], {"AXON_AGENT": "test-agent"})
    assert exported.exit_code == 0, exported.output
    assert asyncio.run(fetch(dsn, _HASH, old))[0]["md5"] == before_hash

    async def status():
        import asyncpg

        con = await asyncpg.connect(dsn)
        try:
            return await applied_versions(con), await pending_versions(con)
        finally:
            await con.close()

    applied, pending = asyncio.run(status())
    assert pending == []
    assert len(applied) == len(list(PG_MIGRATIONS_DIR.glob("*.sql"))) == 15  # 0015 of #263


# --- crit 15: the way back -------------------------------------------------------------

_MASTER_SELECT = (  # master 34626ea, src/axon/store/memory.py, frozen
    "SELECT id, frontmatter, body, created_at, origin_agent, source_session FROM decisions"
    " WHERE frontmatter->>'repo' = $1 AND identity_partition = $2"
)


async def _master_all_of(dsn: str, project: str, partition: str) -> list[str]:
    """`MemoryRepository.all_of` and `_memory` of master 34626ea, frozen: the texts."""
    import asyncpg

    con = await asyncpg.connect(dsn)
    try:
        await con.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads,
                                 schema="pg_catalog")
        rows = await con.fetch(_MASTER_SELECT + " ORDER BY created_at, id", project, partition)
    finally:
        await con.close()
    return [(r["body"] or r["frontmatter"].get("summary", "")) if r["origin_agent"]
            else f"[origin unknown] {r['body'] or r['frontmatter'].get('summary', '')}"
            for r in rows]


def test_the_code_of_master_reads_a_memory_of_2000_whole(dsn):
    text = _text(2000, " ultima frase")
    assert _remember(text)[0] is True
    partition = provenance.read_partition()
    assert asyncio.run(_master_all_of(dsn, PROJECT, partition)) == [text]
