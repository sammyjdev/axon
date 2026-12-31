"""S1 of chain 20261224-axon-recall-melhoria (criteria 10-12): score with the whole text.

Measure only; the product does not change.
"""

from __future__ import annotations

from benchmarks.recall import candidates, data, measure


def _full(texts):
    return data.build_memories([(f"m-{n}", t) for n, t in enumerate(texts, 1)], cut=False)


def test_whole_text_finds_a_word_past_250_and_returns_the_cut_text():
    long = "filler " * 40 + "kubernetes rollout"  # the word sits past character 250
    mems = _full([long, "nothing to see"])
    assert candidates.base(data.build_memories([("m-1", long)]), "kubernetes", 5) == []
    got = candidates.CANDIDATES["texto-inteiro"](mems, "kubernetes", 5)
    assert [m.id for m in got] == ["m-1"]
    assert got[0].text == data.PREFIX + long[:250]


def test_whole_text_keeps_the_order_of_the_base_on_short_texts():
    s = data.load_sample()
    texts = [m["text"] for m in s["memories"]]
    full, cut = _full(texts), data.build_memories([(f"m-{n}", t) for n, t in enumerate(texts, 1)])
    for q in s["questions"]:
        a = [m.id for m in candidates.CANDIDATES["texto-inteiro"](full, q["query"], 5)]
        assert a == [m.id for m in candidates.base(cut, q["query"], 5)]


def test_the_ruler_knows_which_candidate_reads_the_whole_text():
    assert candidates.FULL_TEXT == {"texto-inteiro"}


def test_won_and_lost_are_counted_per_question_against_the_base():
    base = [{"qid": "a", "any_turn": True}, {"qid": "b", "any_turn": False},
            {"qid": "c", "any_turn": False}]
    other = [{"qid": "a", "any_turn": False}, {"qid": "b", "any_turn": True},
             {"qid": "c", "any_turn": True}]
    assert measure.won_lost(base, other, "any_turn") == {"won": 2, "lost": 1}


def test_the_sample_run_compares_each_candidate_with_the_base():
    doc = measure.run_sample(["base", "texto-inteiro"])
    vs = doc["results"]["amostra"]["texto-inteiro"]["vs_base"]
    assert vs["hit5"] == {"won": 0, "lost": 0}
    assert doc["results"]["amostra"]["texto-inteiro"]["rows"] == \
        doc["results"]["amostra"]["base"]["rows"]


def _row(qid, *, pair=False, hit5=False, hit1=False, nao=False):
    return {"qid": qid, "top5": ["x"], "answerable": True, "pair": pair, "lang": "en",
            "hit5": hit5, "hit1": hit1, "new_above_old": nao, "old_in_top5": False,
            "new_in_top5": nao}


def test_won_minus_lost_on_hits_equals_the_change_of_the_counts():
    # a pair question turns hit@1 and hit@5 on, a non-pair one turns them off and another on:
    # counts leave the pairs out, so won and lost must leave them out too
    base = [_row("q1", hit5=True, hit1=True), _row("q2"), _row("p1", pair=True)]
    new = [_row("q1"), _row("q2", hit5=True, hit1=True),
           _row("p1", pair=True, hit5=True, hit1=True, nao=True)]
    per = {"base": {"rows": base}, "new": {"rows": new}}
    measure._versus(per, measure.SYNTHETIC_KEYS)
    before, after = measure.synthetic_counts(base), measure.synthetic_counts(new)
    for key in measure.SYNTHETIC_KEYS:
        v = per["new"]["vs_base"][key]
        assert v["won"] - v["lost"] == after[key]["k"] - before[key]["k"], key
    assert per["new"]["vs_base"]["hit1"] == {"won": 1, "lost": 1}
    assert per["new"]["vs_base"]["new_above_old"] == {"won": 1, "lost": 0}
