"""One store on one scale of the recall ruler: hits from the store, the store's latency.

Hits use the ruler's own rows and counts (`benchmarks.recall.measure`): hit@5 and hit@1 on
the 40 answerable questions that are not pairs, with Wilson 95%. Latency is the time of
`store.query` alone (the query vector is already frozen), each question `reps` times.
Times and memory stay out of `results_sha256`, as in the ruler.
"""

from __future__ import annotations

import math
import resource
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from benchmarks.recall import data, measure

from .vectors import Vectors

K = measure.K


def percentile(xs: Sequence[float], p: float) -> float:
    """Nearest rank: the smallest value with at least p% of the values at or below it."""
    s = sorted(xs)
    return s[max(0, math.ceil(p / 100 * len(s)) - 1)]


def rss_mib() -> float:
    """Resident memory of this process now, from /proc (0 when it cannot be read)."""
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024
    except OSError:
        pass
    return 0.0


def peak_rss_mib() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


def measure_scale(store_cls: Callable[[], Any], vec: Vectors, ids: Sequence[str],
                  questions: list[dict[str, Any]], reps: int = 5
                  ) -> tuple[dict[str, Any], dict[str, float]]:
    timing: dict[str, float] = {"rss_before_put_mib": rss_mib()}
    st = store_cls()
    rows = vec.doc_rows(ids)
    t = time.perf_counter()
    st.put(list(ids), rows)
    timing["put_s"] = time.perf_counter() - t
    timing["rss_after_put_mib"] = rss_mib()
    if hasattr(st, "nbytes"):
        timing["store_bytes"] = float(st.nbytes)

    by_text = {q["query"]: vec.query_vector(q["qid"]) for q in questions}

    def rank(_mems: list, query: str, limit: int) -> list:
        return [SimpleNamespace(id=i) for i, _ in st.query(by_text[query], limit)]

    found = measure.synthetic_rows([], questions, rank)
    lat = []
    for _ in range(reps):
        for q in questions:
            v = by_text[q["query"]]
            t0 = time.perf_counter_ns()
            st.query(v, K)
            lat.append((time.perf_counter_ns() - t0) / 1e6)
    timing |= {"query_p50_ms": percentile(lat, 50), "query_p95_ms": percentile(lat, 95),
               "query_mean_ms": sum(lat) / len(lat), "queries_timed": float(len(lat))}
    return {"memories": len(ids), "counts": measure.synthetic_counts(found), "rows": found}, timing


def document(store_name: str, scale: str, res: dict[str, Any], timing: dict[str, float],
             vectors_manifest_sha256: str, reps: int | None = None) -> dict[str, Any]:
    shas = {e["name"]: e["sha256"] for e in data.load_manifest()["files"]
            if data._wanted(e, "sintetico")}
    meta = measure.condition(shas, {"set": "sintetico", "store": store_name, "scale": scale,
                                    "vectors_manifest_sha256": vectors_manifest_sha256,
                                    "reps": reps})
    return measure.finish(meta, {scale: res}, {**timing, "peak_rss_mib": peak_rss_mib()})
