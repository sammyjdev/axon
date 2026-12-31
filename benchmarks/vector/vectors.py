"""The frozen vectors of the vector test: made once by the local model, read by every arm.

Files in one folder (kept outside the repo, like the data they come from):
- `docs.npy`, float32 (n, dim), L2-normalized; `docs.ids.jsonl`, one id per line, same order;
- `queries.npy` and `queries.ids.jsonl`, the same for the questions (one row per qid);
- `manifest.json`: model, revision, dims, the sha256 of the four files, the seed and the
  condition of the run. `load` refuses a file whose sha256 differs from the manifest.

The model is bekko (`hotchpotch/bekko-embedding-v1-a25m`, 384 dims, ONNX, MIT), the local
model of the PoC of 2026-12-06, loaded as there: fastembed, mean pooling, normalized,
one thread, only from a local folder whose five files match the sha256 below.
"""

from __future__ import annotations

import importlib
import json
import os
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from axon.core.decision import SUMMARY_MAX_LEN
from benchmarks.recall import data

FILES = ("docs.npy", "docs.ids.jsonl", "queries.npy", "queries.ids.jsonl")
BEKKO = "hotchpotch/bekko-embedding-v1-a25m"
BEKKO_REVISION = "44f0b8af0f487acd0ccf1a7cb7ae7a29a6dfc09c"
BEKKO_DIM = 384
#: sha256 of the five files at BEKKO_REVISION (the PoC's SHA256SUMS of 2026-12-05)
BEKKO_FILES = {
    "config.json": "1719a7afae7032fd3b1320af2673740a17ac5fa7e6a12bb5b09e2611bfe8305a",
    "tokenizer.json":
        "8bd47075711f75a143d1b78e01a41cc65c1c591b00d3cfeffc23db07adce1392",  # gitleaks:allow
    "tokenizer_config.json":
        "2ee40d1066ac855e1ea38ac422dbe1f3ddf84c9d415e79272adce569668f3de4",  # gitleaks:allow
    "special_tokens_map.json":
        "6e3204c5a4004719c185007a745d1940471a6fb02521cfa0a00306dbb6bc5903",  # gitleaks:allow
    "onnx/model.onnx": "d676a3d4f769e63de4bf6778068761eced1721f29b1b6909e94b3f9544e2edd3",
}


class VectorFileError(RuntimeError):
    pass


class Embedder(Protocol):
    name: str
    revision: str
    dim: int

    def embed(self, texts: list[str]) -> np.ndarray: ...


def doc_text(text: str) -> str:
    """What the store keeps of a memory, without the origin mark: its first 250 characters."""
    return text[:SUMMARY_MAX_LEN]


class Bekko:
    """bekko from a local folder, offline, checked file by file before loading."""

    name = BEKKO
    revision = BEKKO_REVISION
    dim = BEKKO_DIM
    threads = 1

    def __init__(self, model_dir: Path) -> None:
        if os.environ.get("HF_HUB_OFFLINE") != "1":
            raise VectorFileError("HF_HUB_OFFLINE must be 1: the model loads only from disk")
        d = Path(model_dir)
        for rel, sha in BEKKO_FILES.items():
            p = d / rel
            if not p.is_file() or data.sha256_file(p) != sha:
                raise VectorFileError(f"model file missing or another sha256: {rel}")
        # fastembed stays retired as a repo dependency (dec-138): it lives only in the S1
        # benchmark venv outside the repo, so this measurement loads it lazily by name.
        fastembed = importlib.import_module("fastembed")
        description = importlib.import_module("fastembed.common.model_description")
        TextEmbedding = fastembed.TextEmbedding
        ModelSource, PoolingType = description.ModelSource, description.PoolingType

        TextEmbedding.add_custom_model(model=BEKKO, pooling=PoolingType.MEAN,
                                       normalization=True, sources=ModelSource(hf=BEKKO),
                                       dim=BEKKO_DIM, model_file="onnx/model.onnx")
        self._model = TextEmbedding(BEKKO, cache_dir=str(d.parent / "fastembed-cache"),
                                    threads=self.threads, specific_model_path=str(d))

    def embed(self, texts: list[str]) -> np.ndarray:
        return np.array(list(self._model.embed(texts)), dtype=np.float32)


def _write_ids(path: Path, ids: Sequence[str]) -> None:
    path.write_text("".join(json.dumps(i) + "\n" for i in ids), encoding="utf-8")


def _read_ids(path: Path) -> list[str]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def write(embedder: Embedder, docs: Sequence[tuple[str, str]], queries: Sequence[dict],
          out_dir: Path, split: int | None = None, extra: dict[str, Any] | None = None
          ) -> dict[str, Any]:
    """Embed `docs` [(id, text)] and `queries` [{qid, query}] once and write the folder.

    `split`: the first `split` docs are timed apart (the 1k scale), then the rest.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    texts = [doc_text(t) for _, t in docs]
    cut = len(texts) if split is None else split
    timing: dict[str, float] = {}
    t = time.perf_counter()
    first = embedder.embed(texts[:cut])
    timing["docs_first_s"] = time.perf_counter() - t
    t = time.perf_counter()
    rest = embedder.embed(texts[cut:]) if cut < len(texts) else np.zeros((0, first.shape[1]),
                                                                          dtype=np.float32)
    timing["docs_rest_s"] = time.perf_counter() - t
    t = time.perf_counter()
    qmat = embedder.embed([q["query"] for q in queries])
    timing["queries_s"] = time.perf_counter() - t
    dmat = np.vstack([first, rest]).astype(np.float32)
    if dmat.shape != (len(docs), embedder.dim) or qmat.shape != (len(queries), embedder.dim):
        raise VectorFileError("the model gave another shape")
    if not (np.isfinite(dmat).all() and np.isfinite(qmat).all()):
        raise VectorFileError("the model gave a value that is not finite")
    np.save(out / "docs.npy", dmat)
    np.save(out / "queries.npy", qmat.astype(np.float32))
    _write_ids(out / "docs.ids.jsonl", [i for i, _ in docs])
    _write_ids(out / "queries.ids.jsonl", [q["qid"] for q in queries])
    manifest = {
        "model": {"name": embedder.name, "revision": embedder.revision, "dim": embedder.dim,
                  "pooling": "mean", "normalized": True, "dtype": "float32",
                  "threads": getattr(embedder, "threads", None)},
        "docs": len(docs), "queries": len(queries), "docs_first": cut,
        "text_rule": "doc: first 250 characters of the item text (benchmarks.recall.data."
                     "text_of), no origin mark, no prefix; query: as written, no prefix",
        "files": {f: {"bytes": (out / f).stat().st_size, "sha256": data.sha256_file(out / f)}
                  for f in FILES},
        "embed_timing_s": {k: round(v, 3) for k, v in timing.items()},
        **(extra or {}),
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n",
                                       encoding="utf-8")
    return manifest


@dataclass(frozen=True)
class Vectors:
    doc_ids: list[str]
    docs: np.ndarray
    query_ids: list[str]
    queries: np.ndarray
    manifest: dict[str, Any]
    manifest_sha256: str

    def doc_rows(self, ids: Sequence[str]) -> np.ndarray:
        pos = {i: n for n, i in enumerate(self.doc_ids)}
        missing = [i for i in ids if i not in pos]
        if missing:
            raise VectorFileError(f"no vector for {len(missing)} ids, first {missing[0]}")
        return self.docs[[pos[i] for i in ids]]

    def query_vector(self, qid: str) -> np.ndarray:
        return self.queries[self.query_ids.index(qid)]


def load(folder: Path) -> Vectors:
    d = Path(folder)
    try:
        manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        files = manifest["files"]
    except (OSError, ValueError, KeyError) as e:
        raise VectorFileError(f"manifest.json unreadable: {e}") from e
    for f in FILES:
        p = d / f
        if f not in files or not p.is_file() or data.sha256_file(p) != files[f]["sha256"]:
            raise VectorFileError(f"missing or another sha256: {f}")
    v = Vectors(_read_ids(d / "docs.ids.jsonl"), np.load(d / "docs.npy"),
                _read_ids(d / "queries.ids.jsonl"), np.load(d / "queries.npy"), manifest,
                data.sha256_file(d / "manifest.json"))
    if v.docs.shape[0] != len(v.doc_ids) or v.queries.shape[0] != len(v.query_ids):
        raise VectorFileError("ids and rows differ in number")
    return v
