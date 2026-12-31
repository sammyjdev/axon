# ruff: noqa: S101  (pytest asserts; tests/** has this ignore in pyproject)
"""Vector test, S1 (arm L): the store interface, the local store, the frozen vector files
and one measure on the invented sample of the recall ruler.

No model, no network and no dataset: a fake embedder stands in for bekko. Run with
`PYTHONPATH=src:. python -m pytest benchmarks/vector/tests` in a venv with numpy.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from axon.store.memory import words
from benchmarks.recall import data
from benchmarks.vector import bench, store, vectors
from benchmarks.vector.__main__ import main

DIM = 8


class FakeEmbedder:
    """Deterministic vectors from the words of a text: shared words, near vectors."""

    name = "fake"
    revision = "none"
    dim = DIM

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), DIM), dtype=np.float32)
        for n, t in enumerate(texts):
            for w in sorted(words(t)):
                h = hashlib.sha256(w.encode()).digest()
                out[n, h[0] % DIM] += 1.0
            if not out[n].any():
                out[n, 0] = 1.0
        return out / np.linalg.norm(out, axis=1, keepdims=True)


def _unit(*rows: list[float]) -> np.ndarray:
    m = np.array(rows, dtype=np.float32)
    return m / np.linalg.norm(m, axis=1, keepdims=True)


# --- the store interface ------------------------------------------------------------------


def test_local_store_is_a_vector_store():
    assert isinstance(store.LocalStore(), store.VectorStore)
    assert set(store.STORES) == {"local"}


def test_query_gives_top_k_by_cosine():
    s = store.LocalStore()
    s.put(["a", "b", "c"], _unit([1, 0], [0.6, 0.8], [0, 1]))
    got = s.query(np.array([1, 0.1], dtype=np.float32), 2)
    assert [i for i, _ in got] == ["a", "b"]
    assert got[0][1] > got[1][1]


def test_ties_go_by_id_and_k_above_size_gives_all():
    s = store.LocalStore()
    s.put(["z", "m", "a"], _unit([1, 0], [1, 0], [0, 1]))
    assert [i for i, _ in s.query(np.array([1, 0], dtype=np.float32), 10)] == ["m", "z", "a"]


def test_put_twice_adds_and_vectors_are_normalized():
    s = store.LocalStore()
    s.put(["a"], np.array([[3, 0]], dtype=np.float32))
    s.put(["b"], np.array([[0, 5]], dtype=np.float32))
    assert len(s) == 2
    assert s.query(np.array([0, 2], dtype=np.float32), 1)[0][1] == pytest.approx(1.0)


@pytest.mark.parametrize("ids,mat", [
    (["a", "a"], [[1, 0], [0, 1]]),  # duplicate id
    (["a"], [[1, 0], [0, 1]]),  # rows and ids differ
    (["a"], [[0, 0]]),  # zero vector
])
def test_put_refuses_bad_input(ids, mat):
    with pytest.raises(ValueError):
        store.LocalStore().put(ids, np.array(mat, dtype=np.float32))


def test_put_refuses_another_dimension():
    s = store.LocalStore()
    s.put(["a"], _unit([1, 0]))
    with pytest.raises(ValueError):
        s.put(["b"], _unit([1, 0, 0]))


# --- the vector files -----------------------------------------------------------------------


def _sample_set():
    s = data.load_sample()
    docs = [(f"s-{n:02d}", m["text"]) for n, m in enumerate(s["memories"], 1)]
    qs = [{"qid": f"q-{n:02d}", "query": q["query"]} for n, q in enumerate(s["questions"], 1)]
    return docs, qs


def test_write_then_load_gives_the_same_vectors(tmp_path):
    docs, qs = _sample_set()
    man = vectors.write(FakeEmbedder(), docs, qs, tmp_path, extra={"seed": "x"})
    got = vectors.load(tmp_path)
    assert got.doc_ids == [i for i, _ in docs]
    assert got.query_ids == [q["qid"] for q in qs]
    assert got.docs.shape == (len(docs), DIM) and got.docs.dtype == np.float32
    assert np.allclose(got.docs, FakeEmbedder().embed([vectors.doc_text(t) for _, t in docs]))
    assert man["model"]["dim"] == DIM and man["seed"] == "x"
    for f in vectors.FILES:
        assert man["files"][f]["sha256"] == data.sha256_file(tmp_path / f)


def test_load_refuses_a_changed_file(tmp_path):
    docs, qs = _sample_set()
    vectors.write(FakeEmbedder(), docs, qs, tmp_path)
    arr = np.load(tmp_path / "docs.npy")
    arr[0, 0] += 1
    np.save(tmp_path / "docs.npy", arr)
    with pytest.raises(vectors.VectorFileError, match="docs.npy"):
        vectors.load(tmp_path)


def test_doc_text_is_the_stored_text_without_the_mark():
    long = "x" * 400
    assert vectors.doc_text(long) == "x" * 250
    assert not vectors.doc_text("abc").startswith(data.PREFIX)


def test_bekko_refuses_a_model_file_with_another_sha256(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    for f in vectors.BEKKO_FILES:
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_bytes(b"not the model")
    with pytest.raises(vectors.VectorFileError, match="sha256"):
        vectors.Bekko(tmp_path)


def test_bekko_refuses_without_offline_hub(tmp_path, monkeypatch):
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    with pytest.raises(vectors.VectorFileError, match="HF_HUB_OFFLINE"):
        vectors.Bekko(tmp_path)


# --- the measure ------------------------------------------------------------------------------


def test_nearest_rank_percentile():
    xs = [5.0, 1.0, 3.0, 2.0, 4.0]
    assert bench.percentile(xs, 50) == 3.0
    assert bench.percentile(xs, 95) == 5.0
    assert bench.percentile([7.0], 95) == 7.0


def _sample_questions():
    s = data.load_sample()
    return [{"qid": f"q-{n:02d}", "query": q["query"], "lang": q.get("lang", "en"),
             "answerable": q.get("target") is not None,
             "target": None if q.get("target") is None else f"s-{q['target']:02d}",
             "pair": False} for n, q in enumerate(s["questions"], 1)]


def test_measure_scale_counts_hits_from_the_store(tmp_path):
    docs, qs = _sample_set()
    vectors.write(FakeEmbedder(), docs, qs, tmp_path)
    vec = vectors.load(tmp_path)
    res, timing = bench.measure_scale(store.LocalStore, vec, [i for i, _ in docs],
                                      _sample_questions(), reps=2)
    c = res["counts"]
    assert c["hit5"]["n"] == 5 and c["hit1"]["n"] == 5
    assert 0 <= c["hit1"]["k"] <= c["hit5"]["k"] <= 5
    assert len(c["hit5"]["wilson95"]) == 2
    assert res["memories"] == len(docs)
    assert all(len(r["top5"]) == 5 for r in res["rows"])
    assert {"put_s", "query_p50_ms", "query_p95_ms", "queries_timed"} <= set(timing)
    assert timing["queries_timed"] == 2 * len(qs)
    assert timing["query_p50_ms"] <= timing["query_p95_ms"]


def test_measure_uses_only_the_scale_ids(tmp_path):
    docs, qs = _sample_set()
    vectors.write(FakeEmbedder(), docs, qs, tmp_path)
    vec = vectors.load(tmp_path)
    keep = [i for i, _ in docs][:8]
    res, _ = bench.measure_scale(store.LocalStore, vec, keep, _sample_questions(), reps=1)
    assert res["memories"] == 8
    assert {i for r in res["rows"] for i in r["top5"]} <= set(keep)


def test_two_runs_give_the_same_results_sha256(tmp_path):
    docs, qs = _sample_set()
    vectors.write(FakeEmbedder(), docs, qs, tmp_path)
    vec = vectors.load(tmp_path)
    shas = []
    for _ in range(2):
        res, timing = bench.measure_scale(store.LocalStore, vec, [i for i, _ in docs],
                                          _sample_questions(), reps=1)
        doc = bench.document("local", "amostra", res, timing, vec.manifest_sha256)
        shas.append(doc["results_sha256"])
    assert shas[0] == shas[1]
    assert "peak_rss_mib" in doc["timing"]


def test_cli_refuses_an_unknown_store(tmp_path, capsys):
    rc = main(["measure", "--data", str(tmp_path), "--vectors", str(tmp_path),
               "--store", "pinecone", "--scale", "1k", "--out", str(tmp_path / "o.json")])
    assert rc == 2
    assert "unknown store" in capsys.readouterr().err


def test_cli_refuses_vectors_with_a_bad_manifest(tmp_path, capsys):
    (tmp_path / "manifest.json").write_text(json.dumps({"files": {}}))
    rc = main(["measure", "--data", str(tmp_path), "--vectors", str(tmp_path),
               "--store", "local", "--scale", "1k", "--out", str(tmp_path / "o.json")])
    assert rc == 2
    assert not Path(tmp_path / "o.json").exists()
