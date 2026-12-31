"""S3 of chain 20261228-axon-analise (criteria 18, 20): the ruler for memories stored whole.

Invented texts only; the long set itself lives outside the repo.
"""

from __future__ import annotations

import json

from axon.store.memory import rank
from benchmarks.recall import candidates, data, measure


def _full(texts):
    return data.build_memories([(f"m-{n}", t) for n, t in enumerate(texts, 1)], cut=False)


def test_the_two_long_candidates_read_the_whole_text_and_the_old_set_stays():
    assert candidates.LONG_TEXT == {"cabeca", "cabeca-janela"}
    assert candidates.FULL_TEXT == {"texto-inteiro"}
    assert candidates.WHOLE == {"texto-inteiro", "cabeca", "cabeca-janela"}
    assert {"base", "produto", "texto-inteiro"} <= set(candidates.CANDIDATES)


def test_the_window_candidate_is_the_product_and_the_head_one_ignores_the_middle():
    middle = "filler " * 150 + "alpha bravo charlie delta" + " tail" * 200
    mems = _full([middle, "alpha bravo here"])
    q = "alpha bravo charlie delta"
    assert [m.id for m in candidates.cabeca_janela(mems, q, 5)] == ["m-1", "m-2"]
    assert [m.id for m in candidates.cabeca(mems, q, 5)] == ["m-2", "m-1"]
    assert candidates.cabeca_janela(mems, q, 5) == rank(mems, q, 5)


def test_on_short_texts_both_long_candidates_keep_the_base_order():
    s = data.load_sample()
    texts = [m["text"] for m in s["memories"]]
    full, cut = _full(texts), data.build_memories([(f"m-{n}", t) for n, t in enumerate(texts, 1)])
    for q in s["questions"]:
        want = [m.id for m in candidates.base(cut, q["query"], 5)]
        for name in ("cabeca", "cabeca-janela"):
            assert [m.id for m in candidates.CANDIDATES[name](full, q["query"], 5)] == want


def _q(short):
    return data.LmeQuestion("q1", False, "where", [("t-1", "x")], ["t-1"], ["s-1"], short)


def test_the_short_evidence_count_is_added_only_for_the_long_candidates():
    plain = measure.lme_row(_q(True), ["t-1"])
    assert "short_evidence" not in plain
    assert set(measure.lme_counts([plain])) == {"any_turn", "all_turns", "any_session",
                                                "silent_abs"}
    rows = [measure.lme_row(_q(True), ["t-1"], long=True),
            measure.lme_row(_q(False), ["t-1"], long=True),
            measure.lme_row(_q(True), [], long=True)]
    got = measure.lme_counts(rows)["any_turn_short_evidence"]
    assert got == measure.count(1, 2)


def _write_v3(root, longs, questions):
    folder = root / data.V3
    folder.mkdir(parents=True)
    (folder / "memories.jsonl").write_text(
        "".join(json.dumps({"item_id": i, "text": t}) + "\n" for i, t in longs), encoding="utf-8")
    (folder / "questions.jsonl").write_text(
        "".join(json.dumps(q) + "\n" for q in questions), encoding="utf-8")
    files = [{"path": n, "bytes": (folder / n).stat().st_size,
              "sha256": data.sha256_file(folder / n)} for n in data.V3_FILES]
    (folder / "manifest.json").write_text(json.dumps({"files": files}), encoding="utf-8")
    return folder


class _Syn:
    def texts(self, scale):
        assert scale == "1k"
        return [("k-1", "short known text"), ("k-2", "another short text")]


def test_the_long_set_is_checked_by_its_own_manifest(tmp_path):
    assert data.verify_v3(tmp_path) == [f"missing: {data.V3}/manifest"]
    folder = _write_v3(tmp_path, [("v-1", "alpha " * 100)],
                       [{"qid": "x", "lang": "en", "query": "alpha", "item_id": "v-1",
                         "where": "head"}])
    assert data.verify_v3(tmp_path) == []
    (folder / "questions.jsonl").write_text("{}\n", encoding="utf-8")
    assert data.verify_v3(tmp_path) == [f"sha256 differs: {data.V3}/questions.jsonl"]


def test_the_long_set_is_mixed_with_the_1k_level_in_a_fixed_order_and_counted_per_place(
        tmp_path):
    head = "zulu yankee xray " + "filler " * 200
    tail = "filler " * 200 + "victor whiskey uniform"
    _write_v3(tmp_path, [("v-1", head), ("v-2", tail)],
              [{"qid": "h", "lang": "en", "query": "zulu yankee xray", "item_id": "v-1",
                "where": "head"},
               {"qid": "t", "lang": "en", "query": "victor whiskey uniform", "item_id": "v-2",
                "where": "tail"}])
    a, b = data.long_set(tmp_path, _Syn()), data.long_set(tmp_path, _Syn())
    assert a == b
    assert sorted(i for i, _ in a.texts) == ["k-1", "k-2", "v-1", "v-2"]
    res, _ = measure.measure_long(a, ["base", "cabeca", "cabeca-janela"])
    assert res["memories"] == 4
    counts = res["candidates"]["cabeca-janela"]["counts"]
    assert counts["hit5_head"] == measure.count(1, 1)
    assert counts["hit5_tail"] == measure.count(1, 1)
    assert counts["hit5_middle"] == measure.count(0, 0)
    assert "vs_base" in res["candidates"]["cabeca"]
