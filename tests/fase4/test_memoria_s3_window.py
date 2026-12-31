"""Chain 20261228-axon-analise, S3 (crit 19) without a database: `rank` scores a memory
`max(C, J - 1)`, C the query words in the mark plus the first 250 characters, J the most
query words inside one 250-character stretch of the folded text."""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta

from axon.store.memory import Memory, rank, score_of, window_words, words

NOW = datetime(2026, 12, 29, tzinfo=UTC)
QUERY = "cliente fatura prazo cofre"


def _m(memory_id: str, text: str, days_ago: int = 0, origin: str | None = "test-agent"):
    return Memory(memory_id, text, NOW - timedelta(days=days_ago), origin)


def _filler(n: int) -> str:
    return ("y" * 9 + " ") * (n // 10) + "y" * (n % 10)


def test_four_words_together_at_1500_score_3_ahead_of_a_short_memory_with_2():
    long_ = _m("dec-001", _filler(1500) + " cliente fatura prazo cofre " + _filler(300), 5)
    short = _m("dec-002", "cliente e fatura", 0)
    assert score_of(long_, words(QUERY)) == 3
    assert score_of(short, words(QUERY)) == 2
    assert rank([short, long_], QUERY, 5) == [long_, short]


def test_the_same_four_words_one_every_500_never_pass_a_short_memory_with_2():
    spread = _m("dec-001", " ".join(_filler(500) + " " + w for w in QUERY.split()), 0)
    short = _m("dec-002", "cliente e fatura", 5)
    assert score_of(spread, words(QUERY)) <= 2
    assert rank([spread, short], QUERY, 5) == [short, spread]


def test_up_to_250_characters_j_is_c():
    text = "cliente fatura prazo cofre"
    m = _m("dec-001", text)
    assert window_words(words(QUERY), text) == 4
    assert score_of(m, words(QUERY)) == 4


def test_a_window_is_250_characters_from_the_first_word_to_the_end_of_the_last():
    wanted = words("alfa beta")
    assert window_words(wanted, "alfa " + "x" * 240 + " beta") == 2  # exactly 250 wide
    assert window_words(wanted, "alfa " + "x" * 241 + " beta") == 1  # 251 wide


def test_one_shared_word_anywhere_keeps_the_memory_in_the_list():
    far = _m("dec-001", _filler(1800) + " cofre", 0)
    assert score_of(far, words(QUERY)) == 0
    assert rank([far, _m("dec-002", "nada a ver")], QUERY, 5) == [far]


def test_a_tie_is_newer_then_id():
    text = _filler(600) + " cliente fatura"
    a, b, c = _m("dec-002", text, 1), _m("dec-001", text, 1), _m("dec-003", text, 0)
    assert rank([a, b, c], QUERY, 5) == [c, b, a]


def test_the_mark_is_not_part_of_the_window():
    marked = _m("dec-001", "[origin unknown] " + _filler(400) + " cofre", 0, origin=None)
    assert score_of(marked, words("origin unknown cofre")) == 2


def test_texts_up_to_250_keep_the_order_of_master():
    from axon.store.memory import words as w

    def today(memories, query, limit):
        wanted = w(query)
        scored = [(len(wanted & w(m.text)), m) for m in memories]
        scored = [p for p in scored if p[0]]
        scored.sort(key=lambda p: (-p[0], -p[1].created_at.timestamp(), p[1].id))
        return [m for _, m in scored[:limit]]

    rng = random.Random(11)  # noqa: S311 - a fixed sample, not a secret
    vocab = ["digest", "horario", "brasilia", "cofre", "relatorio", "piloto", "agente",
             "memoria", "projeto", "busca", "senha", "prazo", "cliente", "fatura"]
    for _ in range(200):
        memories = []
        for i in range(30):
            text = " ".join(rng.choice(vocab) for _ in range(rng.randint(1, 30)))[:250]
            origin = None if i % 4 == 0 else "test-agent"
            if origin is None:
                text = "[origin unknown] " + text
            memories.append(_m(f"dec-{i:03d}", text, rng.randint(0, 5), origin))
        query = " ".join(rng.sample(vocab, rng.randint(1, 5)))
        for limit in (1, 5, 20):
            assert rank(memories, query, limit) == today(memories, query, limit)


def test_a_word_longer_than_the_window_does_not_raise():
    # review 6540693060 N1: a query word above 250 characters used to walk `first` past the
    # last hit (IndexError). A hit wider than the window still counts as itself: 1.
    long_word = "z" * 300
    assert window_words({long_word}, "abc " + long_word + " def") == 1
    assert window_words({long_word, "abc"}, "abc " + long_word) == 1
    assert window_words({long_word, "abc"}, long_word + " abc") == 1
