"""S2 of chain 20261224-axon-recall-melhoria (criteria 13-20): the order, one rule at a time.

Pure functions on invented memories; no dataset, no database, no network.
"""

from __future__ import annotations

import math
import random
from datetime import UTC, datetime, timedelta

import pytest

from axon.store.memory import Memory
from benchmarks.recall import candidates, ladder

T0 = datetime(2026, 12, 24, tzinfo=UTC)


def _m(i: str, text: str, sec: int) -> Memory:
    return Memory(id=i, text=text, created_at=T0 + timedelta(seconds=sec), origin_agent=None)


def _ids(found):
    return [m.id for m in found]


A1 = candidates.Order("idf")


# --- crit 14: A1, rarity -------------------------------------------------------------------


def test_a1_puts_the_rare_word_before_the_common_one():
    mems = [_m("dec-001", "deploy cedo", 9), _m("dec-002", "deploy tarde", 8),
            _m("dec-003", "deploy rapido", 7), _m("dec-004", "turno da noite", 1)]
    assert _ids(candidates.base(mems, "deploy sexta noite", 5))[0] == "dec-001"
    assert _ids(A1(mems, "deploy sexta noite", 5))[0] == "dec-004"


def test_a1_weight_is_the_formula_summed_with_fsum():
    mems = [_m("a", "alpha beta", 0), _m("b", "alpha", 1), _m("c", "gamma", 2)]
    n_total = 3
    idf = {w: math.log(1 + (n_total - n + 0.5) / (n + 0.5)) for w, n in
           (("alpha", 2), ("beta", 1))}
    assert A1.scores(mems, "alpha beta")["a"] == math.fsum(idf.values())
    assert A1.scores(mems, "alpha beta")["b"] == idf["alpha"]
    assert "c" not in A1.scores(mems, "alpha beta")


def test_a1_tie_goes_to_the_newer_then_the_id():
    mems = [_m("dec-002", "deploy cedo", 1), _m("dec-001", "deploy tarde", 1),
            _m("dec-003", "deploy logo", 5)]
    assert _ids(A1(mems, "deploy", 5)) == ["dec-003", "dec-001", "dec-002"]


@pytest.mark.parametrize("order", [candidates.Order("idf"), candidates.Order("bm25", b=0.5),
                                   candidates.Order("idf", band=0.1),
                                   candidates.Order("idf", t=0.3)])
def test_every_order_ignores_the_order_it_is_given(order):
    mems = [_m(f"dec-{n:03d}", f"deploy {'sexta' if n % 3 else 'noite'} item{n % 7}", n % 5)
            for n in range(1, 130)]
    shuffled = list(mems)
    random.Random(3).shuffle(shuffled)  # noqa: S311
    for q in ("deploy sexta", "noite item3", "nada"):
        assert order(shuffled, q, 5) == order(mems, q, 5)


def test_no_shared_word_gives_nothing_as_today():
    mems = [_m("a", "alpha", 0)]
    for order in (A1, candidates.Order("bm25", b=0.75), candidates.Order("idf", band=0.05)):
        assert order(mems, "zeta", 5) == []


# --- crit 15: A2, length --------------------------------------------------------------------


def test_a2_prefers_the_shorter_memory_with_the_same_words():
    long = _m("long", "deploy " + " ".join(f"word{n}" for n in range(30)), 9)
    short = _m("short", "deploy rule", 1)
    filler = [_m(f"f{n}", f"other thing{n}", 0) for n in range(5)]
    mems = [long, short, *filler]
    assert _ids(A1(mems, "deploy", 5)) == ["long", "short"]
    assert _ids(candidates.Order("bm25", b=0.75)(mems, "deploy", 5)) == ["short", "long"]


def test_a2_with_b_zero_is_a1():
    mems = [_m("a", "alpha beta gamma delta", 0), _m("b", "alpha", 1), _m("c", "beta x", 2)]
    assert _ids(candidates.Order("bm25", b=0.0)(mems, "alpha beta", 5)) == \
        _ids(A1(mems, "alpha beta", 5))


# --- crit 16: A3, near ties ------------------------------------------------------------------


def test_a3_treats_scores_in_one_band_as_a_tie_and_puts_the_newer_first():
    texts = ["beta", "alpha", "delta gamma", "gamma delta", "gamma alpha", "gamma"]
    mems = [_m(f"m{k}", t, k) for k, t in enumerate(texts)]
    q = "alpha beta gamma delta"
    scores = A1.scores(mems, q)
    assert scores["m0"] > scores["m4"] > 0.9 * scores["m0"]  # within 10% of the top
    assert _ids(A1(mems, q, 9)) == ["m0", "m4", "m3", "m2", "m1", "m5"]
    order = candidates.Order("idf", band=0.10)
    assert _ids(order(mems, q, 9)) == ["m4", "m3", "m2", "m0", "m1", "m5"]
    top = max(scores.values())
    assert order.bands(mems, q) == {i: math.floor(s / (0.10 * top)) for i, s in scores.items()}


def test_a3_with_band_zero_is_the_order_below_it():
    mems = [_m("a", "alpha beta", 0), _m("b", "alpha", 5), _m("c", "beta", 9)]
    assert candidates.Order("idf", band=0.0)(mems, "alpha beta", 5) == A1(mems, "alpha beta", 5)


# --- crit 17: A4, abstain -------------------------------------------------------------------


def _many(n: int) -> list[Memory]:
    return [_m(f"dec-{k:04d}", f"common filler number{k % 10}", k) for k in range(n)]


def test_a4_is_silent_when_the_best_cover_is_below_t_with_100_memories():
    mems = _many(99) + [_m("hit", "common rareword", 500)]
    # 100 memories; the query has two words nobody has, so the best cover is low
    order = candidates.Order("idf", t=0.5)
    assert order(mems, "common unknownone unknowntwo", 5) == []
    assert _ids(order(mems, "common rareword", 5))[0] == "hit"


def test_a4_never_abstains_below_100_memories():
    mems = _many(98) + [_m("hit", "common rareword", 500)]
    order = candidates.Order("idf", t=0.5)
    assert len(mems) == 99
    assert order(mems, "common unknownone unknowntwo", 5) != []


def test_a4_weight_of_the_question_uses_a1_for_every_query_word():
    mems = _many(100)
    order = candidates.Order("bm25", b=0.5, t=0.4)
    total = order.question_weight(mems, "common zzzword")
    n_total = 100
    expect = math.fsum([math.log(1 + (n_total - 100 + 0.5) / 100.5),
                        math.log(1 + (n_total + 0.5) / 0.5)])
    assert total == pytest.approx(expect, rel=0, abs=0)


# --- crit 13: choices only on development, ties to the smaller value ---------------------------


def test_choice_takes_the_best_and_on_a_tie_the_smaller_value():
    assert ladder.choose({0.75: (10, 3), 0.25: (10, 3), 0.5: (9, 9)}) == 0.25
    assert ladder.choose({0.25: (9, 1), 0.5: (10, 0)}) == 0.5


def test_band_choice_keeps_hits_and_drops_a3_when_zero_wins():
    # value -> (new_above_old dev pairs, hit5 dev, hit1 dev); band 0 is the reference
    assert ladder.choose_band({0.0: (2, 15, 8), 0.05: (4, 15, 8), 0.10: (5, 14, 8)}) == 0.05
    assert ladder.choose_band({0.0: (2, 15, 8), 0.05: (2, 15, 8), 0.10: (6, 15, 7)}) == 0.0


def test_t_choice_silences_most_losing_at_most_one_and_needs_six():
    # value -> (silent of 24, hit5 of 20); reference hit5 = 15
    assert ladder.choose_t({0.2: (4, 15), 0.3: (7, 15), 0.4: (9, 14), 0.5: (12, 13)}, 15) == 0.4
    assert ladder.choose_t({0.2: (2, 15), 0.3: (5, 14), 0.4: (8, 13), 0.5: (9, 12)}, 15) is None


# --- crit 18-20: entry rules --------------------------------------------------------------------


BASE = {"hit5_10k": 21, "hit1_10k": 6, "hit5_1k": 24, "pairs_10k": 5, "pairs_1k": 6,
        "any_turn": 304, "silent_10k": 0}


def test_a1_to_a3_enter_only_with_no_loss_the_floors_one_gain_and_time():
    better = {**BASE, "hit5_10k": 23}
    assert ladder.enters(BASE, better, time_ok=True) == (True, [])
    assert ladder.enters(BASE, BASE, time_ok=True)[0] is False  # nothing rose
    ok, why = ladder.enters(BASE, {**better, "hit1_10k": 5}, time_ok=True)
    assert not ok and why == ["hit1_10k below the step before"]
    assert ladder.enters(BASE, {**better, "pairs_1k": 5}, time_ok=True)[0] is False
    assert ladder.enters(BASE, {**better, "any_turn": 303}, time_ok=True)[0] is False
    assert ladder.enters(BASE, {**better, "hit5_1k": 23}, time_ok=True)[0] is False
    assert ladder.enters(BASE, better, time_ok=False)[0] is False


def test_a4_enters_only_silencing_14_and_losing_at_most_1_and_5():
    prev = {**BASE, "hit5_10k": 29, "hit5_1k": 30}
    good = {**prev, "silent_10k": 14, "hit5_10k": 28, "hit5_1k": 29, "any_turn": prev["any_turn"]}
    assert ladder.enters_a4(prev, good, time_ok=True) == (True, [])
    assert ladder.enters_a4(prev, {**good, "silent_10k": 13}, time_ok=True)[0] is False
    assert ladder.enters_a4(prev, {**good, "hit5_10k": 27}, time_ok=True)[0] is False
    lme_prev = {**prev, "any_turn": 320}
    assert ladder.enters_a4(lme_prev, {**good, "any_turn": 315}, time_ok=True)[0] is True
    assert ladder.enters_a4(lme_prev, {**good, "any_turn": 314}, time_ok=True)[0] is False
    # from 28 or more to under 28 is refused even when the loss is 1
    assert ladder.enters_a4({**prev, "hit5_10k": 28}, {**good, "hit5_10k": 27},
                            time_ok=True)[0] is False


def test_time_rule_is_p50_new_at_most_twice_the_old():
    assert ladder.time_ok([1.0, 1.0, 1.0], [2.0, 2.0, 2.0]) is True
    assert ladder.time_ok([1.0, 1.0, 1.0], [2.1, 2.1, 2.1]) is False


def test_the_rules_file_has_a_value_for_every_possible_step_before():
    rules = ladder.load_rules()
    assert rules["a2_b"] in (0.25, 0.5, 0.75)
    assert set(rules["a3_band"]) == {"base", "A1", "A2"}
    assert set(rules["a4_t"]) == {"base", "A1", "A2", "base+A3", "A1+A3", "A2+A3"}
    assert rules["questions"] == "v1/dev + v2/questions-dev, 10k"
