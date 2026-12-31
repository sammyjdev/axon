"""One run of the ruler: per question only ids and positions, counts with Wilson 95%, the
condition of the measure, and `results_sha256` over everything but date, machine and times.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from axon.core.decision import SUMMARY_MAX_LEN

from . import candidates as cands
from . import data
from .stats import wilson

K = 5
ROOT = Path(__file__).resolve().parents[2]
MEMORY_PY = ROOT / "src" / "axon" / "store" / "memory.py"
_FORBIDDEN_NAME = "".join(map(chr, (108, 111, 99, 111, 109, 111)))  # never written as a word
Rank = Callable[..., list]


# --- the JSON ------------------------------------------------------------------------------


def _canon(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def results_sha256(doc: dict[str, Any]) -> str:
    """sha256 of the document without `env` (date, machine, ...) and `timing`."""
    kept = {k: v for k, v in doc.items() if k not in ("env", "timing", "results_sha256")}
    return hashlib.sha256(_canon(kept)).hexdigest()


def write_atomic(doc: dict[str, Any], out: Path, dump: Callable[..., None] = json.dump) -> None:
    """Write to a temporary file next to `out`, then rename: a stopped run leaves nothing."""
    out = Path(out)
    fd, tmp = tempfile.mkstemp(prefix="." + out.name + ".", suffix=".tmp", dir=out.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            dump(doc, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write("\n")
        os.replace(tmp, out)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def count(k: int, n: int) -> dict[str, Any]:
    lo, hi = wilson(k, n)
    return {"k": k, "n": n, "wilson95": [round(lo, 2), round(hi, 2)]}


def _git(*args: str) -> str:
    try:
        res = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,  # noqa: S603,S607
                             check=True)
        return res.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def condition(data_shas: dict[str, str], params: dict[str, Any]) -> dict[str, Any]:
    status = _git("status", "--porcelain", "--untracked-files=no")
    return {"commit": _git("rev-parse", "HEAD"), "tree_clean": status == "",
            "memory_py_sha256": data.sha256_file(MEMORY_PY), "data_sha256": data_shas,
            "params": {"k": K, "cut": SUMMARY_MAX_LEN, **params}}


def _only_loopback() -> bool:
    try:
        lines = Path("/proc/self/net/dev").read_text().splitlines()[2:]
    except OSError:
        return False
    return sorted(line.split(":")[0].strip() for line in lines) == ["lo"]


def environment() -> dict[str, Any]:
    return {"date": datetime.now(UTC).isoformat(timespec="seconds"),
            "machine": platform.node() + " " + platform.machine(),
            "python": sys.version.split()[0], "net_only_loopback": _only_loopback(),
            "env_keys": sorted(os.environ)}


def finish(meta: dict[str, Any], results: dict[str, Any], timing: dict[str, float]) -> dict:
    doc = {"meta": meta, "results": results, "env": environment(),
           "timing": {k: round(v, 3) for k, v in timing.items()}}
    doc["results_sha256"] = results_sha256(doc)
    return doc


# --- against the base ---------------------------------------------------------------------

SYNTHETIC_KEYS = ("hit5", "hit1", "new_above_old")
LME_KEYS = ("any_turn", "all_turns", "any_session")


def won_lost(base_rows: list[dict], rows: list[dict], key: str) -> dict[str, int]:
    """Questions where `key` turned true (won) and turned false (lost), next to the base."""
    before = {r["qid"]: bool(r[key]) for r in base_rows if key in r}
    after = {r["qid"]: bool(r[key]) for r in rows if key in r}
    common = before.keys() & after.keys()
    return {"won": sum(after[q] and not before[q] for q in common),
            "lost": sum(before[q] and not after[q] for q in common)}


# hit@5 and hit@1 are counted without the pair questions (synthetic_counts): so are won and lost
HITS_WITHOUT_PAIRS = ("hit5", "hit1")


def _counted(rows: list[dict], key: str) -> list[dict]:
    if key in HITS_WITHOUT_PAIRS:
        return [r for r in rows if not r.get("pair")]
    return rows


def _versus(per: dict[str, dict], keys: tuple[str, ...]) -> None:
    if "base" not in per:
        return
    for name, res in per.items():
        if name != "base":
            res["vs_base"] = {k: won_lost(_counted(per["base"]["rows"], k),
                                          _counted(res["rows"], k), k) for k in keys}
            res["same_top5_as_base"] = sum(
                a["top5"] == b["top5"] for a, b in zip(per["base"]["rows"], res["rows"],
                                                         strict=True))


# --- synthetic set ---------------------------------------------------------------------------


def _pos(ids: list[str], x: str | None) -> int | None:
    return ids.index(x) + 1 if x in ids else None


def synthetic_rows(mems: list, questions: list[dict[str, Any]], rank: Rank) -> list[dict]:
    rows = []
    for q in questions:
        top = [m.id for m in rank(mems, q["query"], K)]
        row = {"qid": q["qid"], "top5": top, "answerable": q["answerable"], "pair": q["pair"],
               "lang": q["lang"]}
        if q["answerable"]:
            row["target_pos"] = _pos(top, q["target"])
            row["hit1"] = top[:1] == [q["target"]]
            row["hit5"] = q["target"] in top
        if q["pair"]:
            tid, old = q["target"], q["old"]
            row["old_pos"] = _pos(top, old)
            row["new_in_top5"] = tid in top
            row["old_in_top5"] = old in top
            row["new_above_old"] = tid in top and (old not in top
                                                   or top.index(tid) < top.index(old))
        rows.append(row)
    return rows


def synthetic_counts(rows: list[dict]) -> dict[str, Any]:
    ans = [r for r in rows if r["answerable"] and not r["pair"]]
    un = [r for r in rows if not r["answerable"]]
    pr = [r for r in rows if r["pair"]]
    out = {"hit5": count(sum(r["hit5"] for r in ans), len(ans)),
           "hit1": count(sum(r["hit1"] for r in ans), len(ans)),
           "silent": count(sum(r["top5"] == [] for r in un), len(un)),
           "new_above_old": count(sum(r["new_above_old"] for r in pr), len(pr)),
           "old_in_top5": count(sum(r["old_in_top5"] for r in pr), len(pr)),
           "new_in_top5": count(sum(r["new_in_top5"] for r in pr), len(pr))}
    for lang in ("en", "pt-BR"):
        a = [r for r in ans if r["lang"] == lang]
        out["hit5_" + lang] = count(sum(r["hit5"] for r in a), len(a))
    return out


def measure_synthetic(syn: data.Synthetic, names: list[str],
                      scales: Iterable[str] = ("1k", "10k"),
                      questions: list[dict] | None = None,
                      fns: dict[str, Rank] | None = None) -> tuple[dict, dict]:
    fns = fns or cands.CANDIDATES
    results, timing = {}, {}
    for scale in scales:
        texts = syn.texts(scale)
        mems = data.build_memories(texts, cut=True)
        full = data.build_memories(texts, cut=False) if cands.WHOLE & set(names) else mems
        per = {}
        for name in names:
            t = time.perf_counter()
            given = full if name in cands.WHOLE else mems
            rows = synthetic_rows(given, questions or syn.questions, fns[name])
            timing[f"sintetico.{scale}.{name}"] = time.perf_counter() - t
            per[name] = {"counts": synthetic_counts(rows), "rows": rows}
        _versus(per, SYNTHETIC_KEYS)
        results[scale] = {"memories": len(mems), "candidates": per}
    return results, timing


# --- LongMemEval-S ----------------------------------------------------------------------------


def lme_row(q: data.LmeQuestion, top: list[str], long: bool = False) -> dict[str, Any]:
    """Hits only for questions with evidence that are not `_abs` (the rule of 24/12). For a
    `LONG_TEXT` candidate, whether some evidence turn has up to 250 characters too."""
    row: dict[str, Any] = {"qid": q.qid, "abs": q.abstention, "top5": top, "turns": len(q.turns)}
    if q.evidence and not q.abstention:
        ev = set(q.evidence)
        row["any_turn"] = bool(ev & set(top))
        row["all_turns"] = ev <= set(top)
        row["any_session"] = bool({data.session_of(i) for i in top} & set(q.evidence_sessions))
        row["evidence_pos"] = sorted(n for n, i in enumerate(top, 1) if i in ev)
        if long:
            row["short_evidence"] = q.short_evidence
    return row


def lme_counts(rows: list[dict]) -> dict[str, Any]:
    ev = [r for r in rows if "any_turn" in r]
    ab = [r for r in rows if r["abs"]]
    out = {"any_turn": count(sum(r["any_turn"] for r in ev), len(ev)),
           "all_turns": count(sum(r["all_turns"] for r in ev), len(ev)),
           "any_session": count(sum(r["any_session"] for r in ev), len(ev)),
           "silent_abs": count(sum(r["top5"] == [] for r in ab), len(ab))}
    if any("short_evidence" in r for r in ev):
        short = [r for r in ev if r["short_evidence"]]
        out["any_turn_short_evidence"] = count(sum(r["any_turn"] for r in short), len(short))
    return out


def measure_lme(path: Path, names: list[str],
                fns: dict[str, Rank] | None = None) -> tuple[dict, dict]:
    fns = fns or cands.CANDIDATES
    rows: dict[str, list] = {n: [] for n in names}
    timing = dict.fromkeys(names, 0.0)
    need_full = bool(cands.WHOLE & set(names))
    for q in data.lme_questions(path):
        mems = data.lme_memories(q.turns, cut=True)
        full = data.lme_memories(q.turns, cut=False) if need_full else mems
        for name in names:
            t = time.perf_counter()
            given = full if name in cands.WHOLE else mems
            top = [m.id for m in fns[name](given, q.query, K)]
            timing[name] += time.perf_counter() - t
            rows[name].append(lme_row(q, top, name in cands.LONG_TEXT))
    results = {n: {"counts": lme_counts(rows[n]), "rows": rows[n]} for n in names}
    _versus(results, LME_KEYS)
    return results, {f"lme.{n}": v for n, v in timing.items()}


# --- v3-longo (chain 20261228-axon-analise, crit 18, 20, 21) ---------------------------------


def long_counts(rows: list[dict]) -> dict[str, Any]:
    out = {"hit5": count(sum(r["hit5"] for r in rows), len(rows))}
    for where in data.WHERE:
        part = [r for r in rows if r["where"] == where]
        out["hit5_" + where] = count(sum(r["hit5"] for r in part), len(part))
    return out


def measure_long(long: data.Long, names: list[str],
                 fns: dict[str, Rank] | None = None) -> tuple[dict, dict]:
    """Every candidate on the whole texts: the set exists to judge memories stored whole."""
    fns = fns or cands.CANDIDATES
    mems = data.build_memories(long.texts, cut=False)
    where = {q["qid"]: q["where"] for q in long.questions}
    per, timing = {}, {}
    for name in names:
        t = time.perf_counter()
        rows = [r | {"where": where[r["qid"]]}
                for r in synthetic_rows(mems, long.questions, fns[name])]
        timing[f"v3-longo.{name}"] = time.perf_counter() - t
        per[name] = {"counts": long_counts(rows), "rows": rows}
    _versus(per, ("hit5",))
    return {"memories": len(mems), "candidates": per}, timing


# --- runs ------------------------------------------------------------------------------------


def run(data_dir: Path, lme_file: Path, which: str, names: list[str]) -> dict[str, Any]:
    manifest = data.load_manifest()
    shas = {e["name"]: e["sha256"] for e in manifest["files"] if data._wanted(e, which)}
    results: dict[str, Any] = {}
    timing: dict[str, float] = {}
    t0 = time.perf_counter()
    if which in ("sintetico", "todos"):
        results["sintetico"], t = measure_synthetic(data.synthetic(Path(data_dir)), names)
        timing |= t
    if which in ("lme", "todos"):
        results["lme"], t = measure_lme(Path(lme_file), names)
        timing |= t
    if which == data.V3:
        syn = data.synthetic(Path(data_dir))
        results[data.V3], t = measure_long(data.long_set(Path(data_dir), syn), names)
        timing |= t
        shas[data.V3] = data.sha256_file(Path(data_dir) / data.V3 / "manifest.json")
    timing["total"] = time.perf_counter() - t0
    meta = condition(shas, {"set": which, "candidates": names})
    return finish(meta, results, timing)


def run_sample(names: list[str] | None = None) -> dict[str, Any]:
    """The invented sample of the repo, measured as a scale of its own."""
    names = names or ["base", "produto"]
    s = data.load_sample()
    mems = data.build_memories([(f"s-{n:02d}", m["text"]) for n, m in enumerate(s["memories"], 1)])
    qs = [{"qid": f"q-{n:02d}", "query": q["query"], "lang": q.get("lang", "en"),
           "answerable": q.get("target") is not None,
           "target": None if q.get("target") is None else f"s-{q['target']:02d}", "pair": False}
          for n, q in enumerate(s["questions"], 1)]
    per, timing = {}, {}
    for name in names:
        t = time.perf_counter()
        rows = synthetic_rows(mems, qs, cands.CANDIDATES[name])
        timing[name] = time.perf_counter() - t
        per[name] = {"counts": synthetic_counts(rows), "rows": rows}
    _versus(per, SYNTHETIC_KEYS)
    meta = condition({"sample": data.sha256_file(data.SAMPLE)}, {"set": "amostra",
                                                                 "candidates": names})
    return finish(meta, {"amostra": per}, timing)


# --- what must never reach the repo -----------------------------------------------------------


def leaks(files: Iterable[Path], texts: Iterable[str]) -> list[str]:
    """`<file name>:<what>` for each file holding one of `texts` or the CC BY-NC set's name."""
    texts = [t for t in dict.fromkeys(texts) if t.strip()]
    out = []
    for p in files:
        try:
            body = Path(p).read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        hits = [t for t in texts if t in body]
        if hits:
            out.append(f"{Path(p).name}:dataset text: {hits[0][:40]}")
        if _FORBIDDEN_NAME in body.lower():
            out.append(f"{Path(p).name}:name of the CC BY-NC set")
    return out
