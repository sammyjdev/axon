"""Chain 20261228-axon-analise, S2 (crit 10, 11, 16, 17) without a database: the size
limit and its variable, refused before any connection, and the order of `rank` when a
memory is longer than 250 characters."""

from __future__ import annotations

import asyncio
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from axon.store.memory import (
    Memory,
    MemoryError,
    MemoryRepository,
    memory_max_chars,
    project_of,
    rank,
)

PROJECT = project_of("test-agent")
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def repo(monkeypatch):
    store = MemoryRepository("postgresql://axon@127.0.0.1:1/never")

    async def refuse():
        raise AssertionError("a connection was opened")

    monkeypatch.setattr(store, "_ensure_pool", refuse)
    return store


def _refused(repo, text: str) -> str:
    with pytest.raises(MemoryError) as refused:
        asyncio.run(repo.remember(PROJECT, text))
    return refused.value.code


# --- the limit (crit 10, 11) -----------------------------------------------------------


@pytest.mark.parametrize("raw", [None, "", "  "])
def test_an_absent_or_empty_limit_is_2000(monkeypatch, raw):
    if raw is None:
        monkeypatch.delenv("AXON_MEMORY_MAX_CHARS", raising=False)
    else:
        monkeypatch.setenv("AXON_MEMORY_MAX_CHARS", raw)
    assert memory_max_chars() == 2000


@pytest.mark.parametrize("raw", ["250", "500", "2000"])
def test_a_limit_from_250_to_2000_is_the_value(monkeypatch, raw):
    monkeypatch.setenv("AXON_MEMORY_MAX_CHARS", raw)
    assert memory_max_chars() == int(raw)


@pytest.mark.parametrize("raw", ["0", "249", "2001", "abc", "-500", "5e2", "500.0"])
def test_another_limit_is_invalid_memory_limit_and_nothing_connects(repo, monkeypatch, raw):
    monkeypatch.setenv("AXON_MEMORY_MAX_CHARS", raw)
    with pytest.raises(MemoryError) as refused:
        memory_max_chars()
    assert refused.value.code == "invalid_memory_limit"
    assert _refused(repo, "um fato curto") == "invalid_memory_limit"


@pytest.mark.parametrize("text", ["a" * 2001, "a" * 2000 + " ", "ã" * 2001])
def test_past_2000_is_text_too_long_before_any_connection(repo, monkeypatch, text):
    monkeypatch.delenv("AXON_MEMORY_MAX_CHARS", raising=False)
    assert _refused(repo, text) == "text_too_long"


def test_the_limit_is_read_on_each_write(repo, monkeypatch):
    monkeypatch.setenv("AXON_MEMORY_MAX_CHARS", "500")
    assert _refused(repo, "b" * 501) == "text_too_long"
    monkeypatch.setenv("AXON_MEMORY_MAX_CHARS", "2000")
    with pytest.raises(AssertionError, match="a connection was opened"):
        asyncio.run(repo.remember(PROJECT, "b" * 501))


def test_the_import_applies_the_same_limit(repo, monkeypatch):
    from axon import provenance

    monkeypatch.setenv("AXON_AGENT", "import-openbot")
    provenance.reset_for_tests()
    with pytest.raises(MemoryError) as refused:
        asyncio.run(repo.import_item(PROJECT, "m-1", "c" * 2001, None))
    assert refused.value.code == "text_too_long"


def test_a_secret_past_the_limit_is_secret_detected(repo):
    text = ("palavra " * 300)[:2100] + " senha: " + "Ab3x" + "Yz99 " + "x" * 400
    assert len(text) > 2000
    assert _refused(repo, text) == "secret_detected"


# --- the order of rank (crit 16) -------------------------------------------------------

NOW = datetime(2026, 12, 29, tzinfo=UTC)


def _m(memory_id: str, text: str, days_ago: int, origin: str | None = "test-agent") -> Memory:
    return Memory(memory_id, text, NOW - timedelta(days=days_ago), origin)


def _today(memories, query, limit):
    """The order of master 34626ea, frozen: more shared words, then newer, then id."""
    from axon.store.memory import words

    wanted = words(query)
    scored = [(len(wanted & words(m.text)), m) for m in memories]
    scored = [p for p in scored if p[0]]
    scored.sort(key=lambda p: (-p[0], -p[1].created_at.timestamp(), p[1].id))
    return [m for _, m in scored[:limit]]


def test_texts_up_to_250_give_the_same_list_as_today():
    rng = random.Random(7)  # noqa: S311 - a fixed sample, not a secret
    vocab = ["digest", "horario", "brasilia", "cofre", "relatorio", "piloto", "agente",
             "memoria", "projeto", "busca", "senha", "prazo", "cliente", "fatura"]
    for _ in range(200):
        memories = []
        for i in range(30):
            text = " ".join(rng.choice(vocab) for _ in range(rng.randint(1, 30)))[:250]
            origin = None if i % 5 == 0 else "test-agent"
            if origin is None:
                text = "[origin unknown] " + text
            memories.append(_m(f"dec-{i:03d}", text, rng.randint(0, 5), origin))
        query = " ".join(rng.sample(vocab, rng.randint(1, 5)))
        for limit in (1, 5, 20):
            assert rank(memories, query, limit) == _today(memories, query, limit)


def test_a_word_only_past_250_stays_in_the_list_after_the_others():
    long_tail = _m("dec-001", "x" * 251 + " fatura atrasada", 0)
    short = _m("dec-002", "fatura do cliente", 3)
    other = _m("dec-003", "nada a ver", 0)
    assert rank([long_tail, short, other], "fatura", 5) == [short, long_tail]


def test_rank_counts_the_head_of_a_long_text():
    head = "cliente fatura prazo " + "y" * 300
    tail = "y" * 300 + " cliente fatura prazo"
    a, b = _m("dec-001", tail, 0), _m("dec-002", head, 5)
    assert rank([a, b], "cliente fatura prazo", 5) == [b, a]


def test_the_mark_counts_with_the_head():
    marked = _m("dec-001", "[origin unknown] " + "a" * 250 + " origin", 1, origin=None)
    plain = _m("dec-002", "z" * 260 + " origin", 0)
    assert rank([marked, plain], "origin unknown", 5) == [marked, plain]


def test_a_tie_is_newer_then_id():
    a = _m("dec-002", "q" * 260 + " fatura", 1)
    b = _m("dec-001", "q" * 260 + " fatura", 1)
    c = _m("dec-003", "q" * 260 + " fatura", 0)
    assert rank([a, b, c], "fatura", 5) == [c, b, a]


# --- the docstring and the docs (crit 17) ----------------------------------------------


def test_the_remember_docstring_says_the_limit_and_what_to_do():
    import inspect

    from axon.mcp.memory_tools import axon_remember

    doc = inspect.getdoc(axon_remember) or ""
    for needed in ("2000", "secret_detected", "text_too_long"):
        assert needed in doc


@pytest.mark.parametrize("name", ["USAGE_GUIDE.md", "RELIABILITY.md", "storage.md"])
def test_the_docs_name_the_limit_and_the_codes(name):
    text = (ROOT / "docs" / name).read_text(encoding="utf-8")
    for needed in ("AXON_MEMORY_MAX_CHARS", "secret_detected", "text_too_long"):
        assert needed in text, (name, needed)


def test_the_storage_doc_says_what_the_filter_does_not_catch():
    text = (ROOT / "docs" / "storage.md").read_text(encoding="utf-8")
    assert "does not catch" in text


def test_the_adr_of_the_long_text_order_is_indexed():
    adr = ROOT / "docs" / "decisions" / "dec-140-long-memory-order.md"
    assert adr.exists()
    assert "max(C, J - 1)" in adr.read_text(encoding="utf-8")
    assert "dec-140-long-memory-order.md" in (ROOT / "docs" / "ADR.md").read_text("utf-8")
