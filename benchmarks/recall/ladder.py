"""S2: choose the values on development questions only (criterion 13), then climb the ladder
base -> A1 -> A2 -> A3 -> A4 on the ruler, each step measured once against the last step
that entered (criteria 18-20).
"""

from __future__ import annotations

import json
import statistics
import time
from pathlib import Path
from typing import Any

from . import candidates as cands
from . import data, measure

RULES = Path(__file__).resolve().parent / "regras.json"
B_VALUES = (0.25, 0.5, 0.75)
BANDS = (0.0, 0.05, 0.10)
T_VALUES = (0.2, 0.3, 0.4, 0.5)
ROUNDS = 5
DEV_SCALE = "10k"
PREDECESSORS = ("base", "A1", "A2")


# --- choices (criterion 13: ties -> the smaller value) ----------------------------------------


def choose(results: dict[float, tuple]) -> float:
    """The value with the best tuple (compared in order); a tie goes to the smaller value."""
    return min(results, key=lambda v: (tuple(-x for x in results[v]), v))


def choose_band(results: dict[float, tuple[int, int, int]]) -> float:
    """value -> (new above old on the dev pairs, dev hit@5, dev hit@1): the most pairs
    without lowering hit@5 or hit@1 of band 0; 0.0 means A3 stays out."""
    _, h5, h1 = results[0.0]
    kept = {v: r for v, r in results.items() if r[1] >= h5 and r[2] >= h1}
    return choose({v: (r[0],) for v, r in kept.items()})


def choose_t(results: dict[float, tuple[int, int]], ref_hit5: int,
             need: int = 6) -> float | None:
    """value -> (dev silent of 24, dev hit@5 of 20): the most silence losing at most 1 hit;
    None when no value silences `need` (A4 stays out without the ruler)."""
    kept = {v: r for v, r in results.items() if r[1] >= ref_hit5 - 1}
    if not kept:
        return None
    best = choose({v: (r[0],) for v, r in kept.items()})
    return best if kept[best][0] >= need else None


# --- entry rules (criteria 18-20) ------------------------------------------------------------


def _floors(new: dict[str, int]) -> list[str]:
    out = []
    if new["hit5_1k"] < 24:
        out.append("hit5_1k below 24")
    if new["pairs_10k"] < 5:
        out.append("pairs_10k below 5")
    if new["pairs_1k"] < 6:
        out.append("pairs_1k below 6")
    if new["any_turn"] < 304:
        out.append("any_turn below 304")
    return out


def enters(prev: dict[str, int], new: dict[str, int], time_ok: bool) -> tuple[bool, list[str]]:
    """A1, A2, A3: no loss on hit@5 and hit@1 in 10k, the floors, one gain, the time."""
    why = [f"{k} below the step before" for k in ("hit5_10k", "hit1_10k") if new[k] < prev[k]]
    why += _floors(new)
    if not any(new[k] > prev[k] for k in ("hit5_10k", "hit1_10k", "pairs_10k", "any_turn")):
        why.append("nothing rose over the step before")
    if not time_ok:
        why.append("p50 over 2x the old order")
    return (not why, why)


def enters_a4(prev: dict[str, int], new: dict[str, int],
              time_ok: bool) -> tuple[bool, list[str]]:
    """A4: silence >= 14/55 in 10k, at most 1 hit@5 lost per scale and 5 any-turn lost,
    hit@5 10k not taken from 28 or more to under 28, the floors and the time."""
    why = []
    if new["silent_10k"] < 14:
        why.append("silent_10k below 14")
    for k in ("hit5_10k", "hit5_1k"):
        if prev[k] - new[k] > 1:
            why.append(f"{k} lost more than 1")
    if prev["any_turn"] - new["any_turn"] > 5:
        why.append("any_turn lost more than 5")
    if prev["hit5_10k"] >= 28 > new["hit5_10k"]:
        why.append("hit5_10k fell under 28")
    why += _floors(new)
    if not time_ok:
        why.append("p50 over 2x the old order")
    return (not why, why)


def time_ok(old: list[float], new: list[float]) -> bool:
    return statistics.median(new) <= 2.0 * statistics.median(old)


# --- the rules file ---------------------------------------------------------------------------


def load_rules(path: Path = RULES) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def order_of(state: str, rules: dict[str, Any], t: float | None = None) -> cands.Order:
    """`base`, `A1`, `A2`, optionally `+A3`, as an Order (A4 adds `t`)."""
    head, _, a3 = state.partition("+")
    weight = {"base": "count", "A1": "idf", "A2": "bm25"}[head]
    b = rules["a2_b"] if head == "A2" else 0.0
    band = rules["a3_band"][head] if a3 else 0.0
    return cands.Order(weight, b=b, band=band, t=t)


def _dev_counts(mems: list, questions: list[dict], order) -> dict[str, int]:
    rows = measure.synthetic_rows(mems, questions, order)
    ans = [r for r in rows if r["answerable"]]
    return {"hit5": sum(r["hit5"] for r in ans), "hit1": sum(r["hit1"] for r in ans),
            "pairs": sum(r["new_above_old"] for r in rows if r["pair"]),
            "silent": sum(r["top5"] == [] for r in rows if not r["answerable"]),
            "n_ans": len(ans), "n_unans": sum(not r["answerable"] for r in rows),
            "n_pairs": sum(r["pair"] for r in rows)}


def tune(syn: data.Synthetic) -> dict[str, Any]:
    """Every value of `regras.json`, from the development questions in 10k only."""
    mems = data.build_memories(syn.texts(DEV_SCALE))
    dev = syn.dev
    seen: dict[str, Any] = {}
    b_res = {}
    for b in B_VALUES:
        c = _dev_counts(mems, dev, cands.Order("bm25", b=b))
        b_res[b] = (c["hit5"], c["hit1"])
        seen[f"A2 b={b}"] = c
    rules: dict[str, Any] = {"a2_b": choose(b_res)}
    rules["a3_band"] = {}
    for head in PREDECESSORS:
        res = {}
        for band in BANDS:
            order = order_of(head, {**rules, "a3_band": {head: band}})
            c = _dev_counts(mems, dev, order)
            res[band] = (c["pairs"], c["hit5"], c["hit1"])
            seen[f"{head}+A3 band={band}"] = c
        rules["a3_band"][head] = choose_band(res)
    rules["a4_t"] = {}
    for state in (*PREDECESSORS, *(f"{h}+A3" for h in PREDECESSORS)):
        head = state.partition("+")[0]
        if "+" in state and rules["a3_band"][head] == 0.0:
            rules["a4_t"][state] = None  # A3 stays out after `head`: this step cannot happen
            continue
        ref = _dev_counts(mems, dev, order_of(state, rules))["hit5"]
        res = {}
        for t in T_VALUES:
            c = _dev_counts(mems, dev, order_of(state, rules, t=t))
            res[t] = (c["silent"], c["hit5"])
            seen[f"{state}+A4 t={t}"] = c
        rules["a4_t"][state] = choose_t(res, ref)
    first = next(iter(seen.values()))
    rules["questions"] = "v1/dev + v2/questions-dev, " + DEV_SCALE
    rules["dev_sizes"] = {k: first[k] for k in ("n_ans", "n_unans", "n_pairs")}
    rules["dev_counts"] = {k: {x: v[x] for x in ("hit5", "hit1", "pairs", "silent")}
                           for k, v in seen.items()}
    return rules


# --- the ladder on the ruler --------------------------------------------------------------------


def summary(syn_res: dict, lme_res: dict, name: str) -> dict[str, int]:
    k = {s: syn_res[s]["candidates"][name]["counts"] for s in ("1k", "10k")}
    lc = lme_res[name]["counts"]
    return {"hit5_10k": k["10k"]["hit5"]["k"], "hit1_10k": k["10k"]["hit1"]["k"],
            "hit5_1k": k["1k"]["hit5"]["k"], "hit1_1k": k["1k"]["hit1"]["k"],
            "pairs_10k": k["10k"]["new_above_old"]["k"], "pairs_1k": k["1k"]["new_above_old"]["k"],
            "old_in5_10k": k["10k"]["old_in_top5"]["k"], "old_in5_1k": k["1k"]["old_in_top5"]["k"],
            "silent_10k": k["10k"]["silent"]["k"], "silent_1k": k["1k"]["silent"]["k"],
            "any_turn": lc["any_turn"]["k"], "all_turns": lc["all_turns"]["k"],
            "any_session": lc["any_session"]["k"], "silent_abs": lc["silent_abs"]["k"]}


def timing(syn: data.Synthetic, order) -> dict[str, Any]:
    """Criterion 20: old and new alternated in one process, 107 questions x 5 rounds in 10k."""
    mems = data.build_memories(syn.texts("10k"))
    old_fn, new_fn = cands.base, order.uncached()
    old, new = [], []
    for r in range(ROUNDS):
        for n, q in enumerate(syn.questions):
            pair = ((old_fn, old), (new_fn, new))
            for fn, sink in (pair if (r + n) % 2 == 0 else pair[::-1]):
                t = time.perf_counter()
                fn(mems, q["query"], measure.K)
                sink.append(time.perf_counter() - t)

    def q(xs, p):
        return statistics.quantiles(xs, n=100)[p - 1]

    return {"ok": time_ok(old, new), "p50_old": statistics.median(old),
            "p50_new": statistics.median(new), "p95_old": q(old, 95), "p95_new": q(new, 95),
            "ratio_p50": statistics.median(new) / statistics.median(old), "calls": len(new)}


def climb(data_dir: Path, lme_file: Path, rules: dict[str, Any]) -> tuple[dict, dict]:
    syn = data.synthetic(Path(data_dir))
    fns: dict[str, Any] = {"base": cands.base}
    syn_res, t1 = measure.measure_synthetic(syn, ["base"], fns=fns)
    lme_res, t2 = measure.measure_lme(Path(lme_file), ["base"], fns=fns)
    timings = {**t1, **t2}
    prev_name, prev_state = "base", "base"
    prev = summary(syn_res, lme_res, "base")
    steps = [{"step": "base", "metrics": prev, "entered": True}]

    def measure_step(name, order):
        s, ta = measure.measure_synthetic(syn, [name], fns={name: order})
        lm, tb = measure.measure_lme(Path(lme_file), [name], fns={name: order})
        for scale in ("1k", "10k"):
            syn_res[scale]["candidates"][name] = s[scale]["candidates"][name]
        lme_res[name] = lm[name]
        timings.update(ta)
        timings.update(tb)
        return summary(syn_res, lme_res, name)

    plan = [("A1", "A1"), ("A2", "A2")]
    for name, head in plan:
        state = head
        order = order_of(state, rules)
        got = measure_step(name, order)
        tm = timing(syn, order)
        ok, why = enters(prev, got, tm["ok"])
        timings[f"ladder.{name}"] = tm
        steps.append({"step": name, "state": state, "against": prev_name, "metrics": got,
                      "time_ok": tm["ok"], "entered": ok, "why_not": why})
        if ok:
            prev_name, prev_state, prev = name, state, got
    band = rules["a3_band"][prev_state]
    if band == 0.0:
        steps.append({"step": "A3", "entered": False, "why_not": ["band 0 won on development"],
                      "measured": False})
    else:
        state = prev_state + "+A3"
        order = order_of(state, rules)
        got = measure_step("A3", order)
        tm = timing(syn, order)
        ok, why = enters(prev, got, tm["ok"])
        timings["ladder.A3"] = tm
        steps.append({"step": "A3", "state": state, "against": prev_name, "metrics": got,
                      "time_ok": tm["ok"], "entered": ok, "why_not": why, "band": band})
        if ok:
            prev_name, prev_state, prev = "A3", state, got
    t = rules["a4_t"].get(prev_state)
    final = {"state": prev_state, "t": None}
    if t is None:
        steps.append({"step": "A4", "entered": False, "measured": False,
                      "why_not": ["no t silenced 6 of 24 on development"]})
    else:
        order = order_of(prev_state, rules, t=t)
        got = measure_step("A4", order)
        tm = timing(syn, order)
        ok, why = enters_a4(prev, got, tm["ok"])
        timings["ladder.A4"] = tm
        steps.append({"step": "A4", "state": prev_state + "+A4", "against": prev_name,
                      "metrics": got, "time_ok": tm["ok"], "entered": ok, "why_not": why, "t": t})
        if ok:
            prev_name, final = "A4", {"state": prev_state, "t": t}
    measure._versus(lme_res, measure.LME_KEYS)
    for scale in ("1k", "10k"):
        measure._versus(syn_res[scale]["candidates"], measure.SYNTHETIC_KEYS)
    results = {"steps": steps, "final": {**final, "last_step": prev_name},
               "sintetico": syn_res, "lme": lme_res}
    return results, timings


def run(data_dir: Path, lme_file: Path) -> dict[str, Any]:
    rules = load_rules()
    manifest = data.load_manifest()
    shas = {e["name"]: e["sha256"] for e in manifest["files"]}
    t0 = time.perf_counter()
    results, timings = climb(data_dir, lme_file, rules)
    flat = {k: v for k, v in timings.items() if not isinstance(v, dict)}
    flat["total"] = time.perf_counter() - t0
    doc = measure.finish(measure.condition(shas, {"set": "ladder",
                                                  "rules_sha256": data.sha256_file(RULES)}),
                         results, flat)
    doc["timing"]["ladder"] = {k: v for k, v in timings.items() if isinstance(v, dict)}
    doc["results_sha256"] = measure.results_sha256(doc)
    return doc
