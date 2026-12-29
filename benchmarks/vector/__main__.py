"""`python -m benchmarks.vector embed|measure ...` (vector test, chain 20261228-axon-analise).

embed:   --data <ruler data> --model-dir <bekko folder> --out <vectors folder>
         Embeds the 10k items (the 1k scale first, timed apart) and the 107 questions once.
measure: --data <ruler data> --vectors <vectors folder> --store local --scale 1k|10k
         --out <json> [--reps 5]. One scale per process, so the peak memory is per scale.

Exit 2, naming the cause, when the store is unknown, a vector file or a data file is missing
or has another sha256; then nothing is measured and nothing is written.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path

from benchmarks.recall import data, measure

from . import bench, store, vectors

SCALES = ("1k", "10k")
PACKAGES = ("fastembed", "onnxruntime", "tokenizers", "numpy")


def _versions() -> dict[str, str]:
    out = {}
    for p in PACKAGES:
        try:
            out[p] = metadata.version(p)
        except metadata.PackageNotFoundError:
            out[p] = "absent"
    return out


def _check_data(d: Path) -> int:
    problems = data.verify(d, Path("/nonexistent"), "sintetico")
    for line in problems:
        print(line, file=sys.stderr)
    return 2 if problems else 0


def embed(a: argparse.Namespace) -> int:
    if _check_data(a.data):
        return 2
    syn = data.synthetic(a.data)
    first = syn.texts("1k")
    seen = {i for i, _ in first}
    docs = first + [(i, t) for i, t in syn.texts("10k") if i not in seen]
    queries = [{"qid": q["qid"], "query": q["query"]} for q in syn.questions]
    try:
        model = vectors.Bekko(a.model_dir)
    except vectors.VectorFileError as e:
        print(e, file=sys.stderr)
        return 2
    extra = {
        "seed": {"order": data.SEED_PREFIX + "<scale> (benchmarks.recall.data.write_order)",
                 "embedding": "none: ONNX inference, one thread, no sampling"},
        "doc_order": "the 1k scale in its write order, then the other 9,000 items of the "
                     "10k scale in its write order",
        "data_sha256": {e["name"]: e["sha256"] for e in data.load_manifest()["files"]
                        if data._wanted(e, "sintetico")},
        "condition": {"commit": measure._git("rev-parse", "HEAD"),
                      "date": datetime.now(UTC).isoformat(timespec="seconds"),
                      "machine": platform.node() + " " + platform.machine(),
                      "python": sys.version.split()[0], "packages": _versions()},
    }
    man = vectors.write(model, docs, queries, a.out, split=len(first), extra=extra)
    man["embed_peak_rss_mib"] = round(bench.peak_rss_mib(), 1)
    (Path(a.out) / "manifest.json").write_text(json.dumps(man, indent=1, sort_keys=True) + "\n",
                                               encoding="utf-8")
    print(f"{a.out}/manifest.json sha256={data.sha256_file(Path(a.out) / 'manifest.json')} "
          f"embed_s={man['embed_timing_s']} peak_rss_mib={man['embed_peak_rss_mib']}")
    return 0


def run_measure(a: argparse.Namespace) -> int:
    if a.store not in store.STORES:
        print("unknown store: " + a.store, file=sys.stderr)
        return 2
    try:
        vec = vectors.load(a.vectors)
    except vectors.VectorFileError as e:
        print(e, file=sys.stderr)
        return 2
    if _check_data(a.data):
        return 2
    syn = data.synthetic(a.data)
    ids = [i for i, _ in syn.texts(a.scale)]
    res, timing = bench.measure_scale(store.STORES[a.store], vec, ids, syn.questions, a.reps)
    doc = bench.document(a.store, a.scale, res, timing, vec.manifest_sha256, a.reps)
    doc["meta"]["packages"] = _versions()
    doc["results_sha256"] = measure.results_sha256(doc)
    measure.write_atomic(doc, a.out)
    print(f"{a.out} results_sha256={doc['results_sha256']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m benchmarks.vector")
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("embed")
    e.add_argument("--data", required=True, type=Path)
    e.add_argument("--model-dir", required=True, type=Path)
    e.add_argument("--out", required=True, type=Path)
    m = sub.add_parser("measure")
    m.add_argument("--data", required=True, type=Path)
    m.add_argument("--vectors", required=True, type=Path)
    m.add_argument("--store", required=True)
    m.add_argument("--scale", required=True, choices=SCALES)
    m.add_argument("--out", required=True, type=Path)
    m.add_argument("--reps", type=int, default=5)
    a = p.parse_args(argv)
    return embed(a) if a.cmd == "embed" else run_measure(a)


if __name__ == "__main__":
    sys.exit(main())
