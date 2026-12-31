"""The frozen inputs of the recall ruler: the manifest, its check, and how memories and
questions are built from the files. Nothing here opens a database or the network.

The rules are the ones of the 24/12/2026 measurement, so the base repeats its numbers:
- a synthetic item becomes one text (`text_of`); the items of a scale are sorted by id and
  shuffled with a fixed seed; the old item of a superseded pair is written before the new;
- a stored memory is `[origin unknown] ` and the first 250 characters of the text, one
  second newer than the previous one;
- a LongMemEval-S turn with content is one memory, dated by its session plus its position.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from axon.core.decision import SUMMARY_MAX_LEN
from axon.provenance import ORIGIN_UNKNOWN
from axon.store.memory import Memory

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "manifest.json"
SAMPLE = HERE / "sample.json"
SEED_PREFIX = "20261224-axon-recall-benchmark|"
PAIR_QIDS = ("dev-01", "dev-02", "dev-03", "dev-05", "dev-06", "dev-07",
             "fin-01", "fin-02", "fin-03", "fin-08", "fin-09", "fin-10")
PREFIX = ORIGIN_UNKNOWN + " "
T0 = datetime(2026, 12, 24, tzinfo=UTC)
SETS = ("sintetico", "lme", "todos", "v3-longo")
V3 = "v3-longo"
V3_FILES = ("memories.jsonl", "questions.jsonl")
WHERE = ("head", "middle", "tail")


def sha256_bytes(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def load_manifest() -> dict[str, Any]:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def load_sample() -> dict[str, Any]:
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def _path_of(entry: dict[str, Any], data_dir: Path, lme_file: Path) -> Path:
    return lme_file if entry["name"] == "longmemeval-s" else data_dir / entry["path"]


def _wanted(entry: dict[str, Any], which: str) -> bool:
    if which == "todos":
        return True
    return (entry["name"] == "longmemeval-s") == (which == "lme")


def verify(data_dir: Path, lme_file: Path, which: str,
           manifest: dict[str, Any] | None = None) -> list[str]:
    """One line per file of the chosen set that is missing or has another size or sha256."""
    manifest = manifest or load_manifest()
    problems = []
    for e in manifest["files"]:
        if not _wanted(e, which):
            continue
        p = _path_of(e, Path(data_dir), Path(lme_file))
        if not p.is_file():
            problems.append(f"missing: {e['name']}")
        elif p.stat().st_size != int(e["bytes"]) or sha256_file(p) != e["sha256"]:
            problems.append(f"sha256 differs: {e['name']}")
    return problems


def verify_v3(data_dir: Path) -> list[str]:
    """The long set of chain 20261228-axon-analise is frozen by its own manifest, written
    after the rule it judges was committed: one line per file missing or changed."""
    folder = Path(data_dir) / V3
    manifest = folder / "manifest.json"
    if not manifest.is_file():
        return [f"missing: {V3}/manifest"]
    files = {e["path"]: e for e in json.loads(manifest.read_text(encoding="utf-8"))["files"]}
    problems = []
    for name in V3_FILES:
        p, e = folder / name, files.get(name)
        if e is None or not p.is_file():
            problems.append(f"missing: {V3}/{name}")
        elif p.stat().st_size != int(e["bytes"]) or sha256_file(p) != e["sha256"]:
            problems.append(f"sha256 differs: {V3}/{name}")
    return problems


# --- synthetic set ---------------------------------------------------------------------------


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def text_of(item: dict[str, Any]) -> str:
    t = item["type"]
    if t == "lesson":
        return " | ".join([item["mistake"], item["fix"], item["tell"], ", ".join(item["triggers"])])
    if t == "decision":
        return item["summary"]
    if t == "conversation":
        return item["text"]
    raise ValueError("unknown type " + str(t))


def write_order(scale: str, ids: list[str], pairs: list[tuple[str, str]]) -> list[str]:
    """`ids` sorted, shuffled with the seed of the scale; a pair's old one before its new."""
    out = sorted(ids)
    random.Random(SEED_PREFIX + scale).shuffle(out)  # noqa: S311 - fixed order, no secret
    pos = {x: n for n, x in enumerate(out)}
    for old, new in pairs:
        if pos[new] < pos[old]:
            out[pos[new]], out[pos[old]] = old, new
            pos[old], pos[new] = pos[new], pos[old]
    return out


def build_memories(ids_texts: list[tuple[str, str]], cut: bool = True) -> list[Memory]:
    """[(id, text)] in write order -> memories as the store delivers them, one second apart."""
    return [Memory(id=i, text=PREFIX + (t[:SUMMARY_MAX_LEN] if cut else t),
                   created_at=T0 + timedelta(seconds=n), origin_agent=None)
            for n, (i, t) in enumerate(ids_texts)]


@dataclass(frozen=True)
class Synthetic:
    corpus: list[dict[str, Any]]
    distractors: list[dict[str, Any]]
    pairs: list[tuple[str, str]]
    questions: list[dict[str, Any]]  # the 107 of 24/12: 95 final + 12 pair questions
    dev: list[dict[str, Any]]  # v1/dev (24) + v2/questions-dev (20): only to choose rules

    def items(self, scale: str) -> list[dict[str, Any]]:
        tiers = {"1k": ("1k",), "10k": ("1k", "10k")}[scale]
        return list(self.corpus) + [d for d in self.distractors if d["tier"] in tiers]

    def texts(self, scale: str) -> list[tuple[str, str]]:
        """(id, text) of the scale in write order."""
        by_id = {i["item_id"]: i for i in self.items(scale)}
        return [(i, text_of(by_id[i])) for i in write_order(scale, list(by_id), self.pairs)]


def synthetic(data_dir: Path) -> Synthetic:
    d = Path(data_dir)
    corpus = load_jsonl(d / "v1/corpus.jsonl")
    distractors = load_jsonl(d / "v2/distractors.jsonl")
    v1dev = load_jsonl(d / "v1/dev.jsonl")
    v1fin = load_jsonl(d / "v1/final.jsonl")
    pairs = [(i["item_id"], i["superseded_by"]) for i in corpus if i.get("superseded_by")]
    new_to_old = {new: old for old, new in pairs}
    by_qid = {q["id"]: q for q in v1dev + v1fin}

    def v1(q: dict[str, Any], pair: bool) -> dict[str, Any]:
        out = {"qid": q["id"], "lang": q["lang"], "query": q["query"],
               "answerable": q.get("item_id") is not None, "target": q.get("item_id"),
               "pair": pair}
        if pair:
            out["old"] = new_to_old[q["item_id"]]
        return out

    def v2(q: dict[str, Any]) -> dict[str, Any]:
        return {"qid": q["qid"], "lang": q["lang"], "query": q["query"],
                "answerable": bool(q["answerable"]), "target": q["item_id"], "pair": False}

    questions = ([v2(q) for q in load_jsonl(d / "v2/questions-final.jsonl")]
                 + [v1(by_qid[i], True) for i in PAIR_QIDS])
    dev = ([v1(q, q.get("item_id") in new_to_old) for q in v1dev]
           + [v2(q) for q in load_jsonl(d / "v2/questions-dev.jsonl")])
    return Synthetic(corpus, distractors, pairs, questions, dev)


@dataclass(frozen=True)
class Long:
    """v3-longo: 300 long memories, written among the `1k` level, and 60 questions whose
    answer sits in the head, the middle or the tail of one of them."""

    texts: list[tuple[str, str]]  # (id, whole text) in write order, the 1k level included
    questions: list[dict[str, Any]]


def long_set(data_dir: Path, syn: Synthetic) -> Long:
    folder = Path(data_dir) / V3
    longs = [(i["item_id"], i["text"]) for i in load_jsonl(folder / "memories.jsonl")]
    by_id = dict(syn.texts("1k")) | dict(longs)
    order = sorted(by_id)
    random.Random(SEED_PREFIX + V3).shuffle(order)  # noqa: S311 - fixed order, no secret
    questions = [{"qid": q["qid"], "lang": q["lang"], "query": q["query"],
                  "answerable": True, "target": q["item_id"], "pair": False,
                  "where": q["where"]} for q in load_jsonl(folder / "questions.jsonl")]
    return Long([(i, by_id[i]) for i in order], questions)


# --- LongMemEval-S ----------------------------------------------------------------------------


def stream_json_array(path: Path, chunk: int = 1 << 20) -> Iterator[dict[str, Any]]:
    """The objects of a top-level JSON array, one by one, without loading the whole file."""
    dec = json.JSONDecoder()
    with open(path, encoding="utf-8") as f:
        buf, pos, started, eof = "", 0, False, False
        while True:
            if not eof and len(buf) - pos < 2 * chunk:
                more = f.read(chunk)
                eof = not more
                buf, pos = buf[pos:] + more, 0
            while pos < len(buf) and buf[pos] in " \r\n\t,":
                pos += 1
            if not started and pos < len(buf) and buf[pos] == "[":
                started, pos = True, pos + 1
                continue
            if pos < len(buf) and buf[pos] == "]":
                return
            if pos >= len(buf):
                if eof:
                    return
                continue
            try:
                obj, end = dec.raw_decode(buf, pos)
            except json.JSONDecodeError:
                if eof:
                    raise
                more = f.read(chunk)
                eof = not more
                buf, pos = buf[pos:] + more, 0
                continue
            pos = end
            yield obj


_LME_DT = re.compile(r"(\d{4})/(\d{2})/(\d{2}) \(\w+\) (\d{2}):(\d{2})")


def lme_date(s: str) -> datetime:
    y, mo, d, h, mi = map(int, _LME_DT.match(s).groups())  # type: ignore[union-attr]
    return datetime(y, mo, d, h, mi, tzinfo=UTC)


@dataclass(frozen=True)
class LmeQuestion:
    qid: str
    abstention: bool
    query: str
    turns: list[tuple[str, str, datetime]]  # (turn id, full text, created_at)
    evidence: list[str]
    evidence_sessions: list[str]
    short_evidence: bool = False  # some evidence turn of up to 250 characters


def lme_questions(path: Path) -> Iterator[LmeQuestion]:
    for q in stream_json_array(path):
        turns, ev, evs, short = [], [], set(), False
        for si, sess in enumerate(q["haystack_sessions"]):
            sid = q["haystack_session_ids"][si]
            base = lme_date(q["haystack_dates"][si])
            for pos, t in enumerate(sess):
                if not (t.get("content") or "").strip():
                    continue
                tid = f"{sid}:{pos}"
                turns.append((tid, t["content"], base + timedelta(seconds=pos)))
                if t.get("has_answer"):
                    ev.append(tid)
                    evs.add(sid)
                    short = short or len(t["content"]) <= SUMMARY_MAX_LEN
        yield LmeQuestion(q["question_id"], q["question_id"].endswith("_abs"), q["question"],
                          turns, ev, sorted(evs), short)


def lme_memories(turns: list[tuple[str, str, datetime]], cut: bool = True) -> list[Memory]:
    return [Memory(id=i, text=PREFIX + (t[:SUMMARY_MAX_LEN] if cut else t), created_at=d,
                   origin_agent=None) for i, t, d in turns]


def session_of(turn_id: str) -> str:
    return turn_id.rsplit(":", 1)[0]
