"""The orderings the ruler measures. Each is `(memories, query, limit) -> memories`, pure.

`base` is a frozen copy of `axon.store.memory.rank` at master 718d087: it stays the
reference even after the product changes, so every run can measure before and after.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from functools import lru_cache

from axon.core.decision import SUMMARY_MAX_LEN
from axon.provenance import ORIGIN_UNKNOWN
from axon.store.memory import Memory, words

_PREFIX = ORIGIN_UNKNOWN + " "


def base(memories: list[Memory], query: str, limit: int) -> list[Memory]:
    """More distinct shared words of 3+ characters first, then newer, then id; 0 dropped."""
    wanted = words(query)
    scored = []
    for m in memories:
        shared = len(wanted & words(m.text))
        if shared:
            scored.append((shared, m))
    scored.sort(key=lambda pair: (-pair[0], -pair[1].created_at.timestamp(), pair[1].id))
    return [m for _, m in scored[:limit]]


def produto(memories: list[Memory], query: str, limit: int) -> list[Memory]:
    """The rank of the product as it is in this tree."""
    from axon.store.memory import rank

    return rank(memories, query, limit)


def stored(text: str) -> str:
    """What the store keeps of a whole text with its mark: the mark and 250 characters."""
    body = text.removeprefix(_PREFIX)
    return text[: len(text) - len(body)] + body[:SUMMARY_MAX_LEN]


def texto_inteiro(memories: list[Memory], query: str, limit: int) -> list[Memory]:
    """S1: the order of `base` scored on the whole text; each memory comes back with the
    text the store would keep, cut at 250, as `axon_recall` shows it today."""
    return [replace(m, text=stored(m.text)) for m in base(memories, query, limit)]


# --- S2: the ladder A1..A4 ---------------------------------------------------------------------

K1 = 1.2
MIN_TO_ABSTAIN = 100


@lru_cache(maxsize=1 << 17)
def cached_words(text: str) -> frozenset[str]:
    """`words`, kept per text: the ruler asks the same 10.000 texts many times."""
    return frozenset(words(text))


@dataclass(frozen=True)
class Order:
    """One step of the ladder, pure, called like `rank`.

    weight: `count` (the base: number of distinct shared words), `idf` (A1, sum of
    ln(1 + (N - n + 0.5) / (n + 0.5)) over the distinct shared words, `math.fsum`)
    or `bm25` (A2: A1 with the BM25 length discount for presence,
    k1 = 1.2, document length = its distinct words of 3+ characters). band (A3): scores in
    one `floor(score / (band * top))` count as a tie, newest first. t (A4): nothing when the
    best A1 cover is below t of the A1 weight of all the query's words, with N >= 100.
    Ties: newer, then id. A memory with no shared word is never returned.
    """

    weight: str = "idf"
    b: float = 0.0
    band: float = 0.0
    t: float | None = None
    word_fn: Callable[[str], frozenset[str] | set[str]] = field(default=cached_words,
                                                                 compare=False, repr=False)

    def _idf(self, memories: list[Memory], wanted: set[str]) -> tuple[dict[str, float], list]:
        sets = [self.word_fn(m.text) for m in memories]
        n_total = len(memories)
        df = dict.fromkeys(wanted, 0)
        for ws in sets:
            for w in wanted & ws:
                df[w] += 1
        idf = {w: math.log(1 + (n_total - n + 0.5) / (n + 0.5)) for w, n in df.items()}
        return idf, sets

    def scores(self, memories: list[Memory], query: str) -> dict[str, float]:
        """id -> score of every memory with a shared word."""
        return {m.id: s for m, s in self._scored(memories, query)[0]}

    def _scored(self, memories: list[Memory], query: str):
        wanted = set(self.word_fn(query))
        idf, sets = self._idf(memories, wanted)
        avgdl = (math.fsum(len(ws) for ws in sets) / len(sets)) if sets else 0.0
        out, cover = [], 0.0
        for m, ws in zip(memories, sets, strict=True):
            shared = sorted(wanted & ws)
            if not shared:
                continue
            a1 = math.fsum(idf[w] for w in shared)
            cover = max(cover, a1)
            if self.weight == "count":
                score = float(len(shared))
            elif self.weight == "bm25":
                norm = 1 - self.b + (self.b * len(ws) / avgdl if avgdl else 0.0)
                score = math.fsum(idf[w] * (K1 + 1) / (1 + K1 * norm) for w in shared)
            else:
                score = a1
            out.append((m, score))
        total = math.fsum(idf[w] for w in sorted(wanted))
        return out, cover, total

    def question_weight(self, memories: list[Memory], query: str) -> float:
        """The A1 weight of all the query's words, the bar of A4."""
        return self._scored(memories, query)[2]

    def bands(self, memories: list[Memory], query: str) -> dict[str, int]:
        scored = self._scored(memories, query)[0]
        top = max((s for _, s in scored), default=0.0)
        return {m.id: self._band(s, top) for m, s in scored}

    def _band(self, score: float, top: float) -> float:
        if self.band <= 0 or top <= 0:
            return score
        return math.floor(score / (self.band * top))

    def __call__(self, memories: list[Memory], query: str, limit: int) -> list[Memory]:
        scored, cover, total = self._scored(memories, query)
        if (self.t is not None and len(memories) >= MIN_TO_ABSTAIN
                and cover < self.t * total):
            return []
        top = max((s for _, s in scored), default=0.0)
        scored.sort(key=lambda p: (-self._band(p[1], top), -p[0].created_at.timestamp(),
                                   p[0].id))
        return [m for m, _ in scored[:limit]]

    def uncached(self) -> Order:
        """The same order computing `words` every time, as the product does (for timing)."""
        return replace(self, word_fn=words)


# --- chain 20261228-axon-analise: memories stored whole up to 2000 characters ----------------


def _head(m: Memory) -> str:
    """The mark, when there is one, plus the first 250 characters of the text."""
    body = m.text.removeprefix(_PREFIX) if not m.origin_agent else m.text
    return m.text[: len(m.text) - len(body)] + body[:SUMMARY_MAX_LEN]


def cabeca(memories: list[Memory], query: str, limit: int) -> list[Memory]:
    """Crit 16, frozen: the shared words in the head; a memory with a shared word only past
    character 250 stays in the list, after the others. Ties: newer, then id."""
    wanted = words(query)
    scored = [(len(wanted & words(_head(m))), m) for m in memories if wanted & words(m.text)]
    scored.sort(key=lambda pair: (-pair[0], -pair[1].created_at.timestamp(), pair[1].id))
    return [m for _, m in scored[:limit]]


def cabeca_janela(memories: list[Memory], query: str, limit: int) -> list[Memory]:
    """Crit 19, frozen: `max(C, J - 1)`, C the head words and J the most query words in one
    250-character stretch of the folded text without the mark."""
    from axon.store.memory import window_words

    wanted = words(query)
    scored = []
    for m in memories:
        if not wanted & words(m.text):
            continue
        head = len(wanted & words(_head(m)))
        body = m.text.removeprefix(_PREFIX) if not m.origin_agent else m.text
        score = head if len(body) <= SUMMARY_MAX_LEN else max(
            head, window_words(wanted, body) - 1)
        scored.append((score, m))
    scored.sort(key=lambda pair: (-pair[0], -pair[1].created_at.timestamp(), pair[1].id))
    return [m for _, m in scored[:limit]]


CANDIDATES = {"base": base, "produto": produto, "texto-inteiro": texto_inteiro,
              "cabeca": cabeca, "cabeca-janela": cabeca_janela}
#: The candidates that read memories with the whole text; the others read the stored one.
FULL_TEXT = {"texto-inteiro"}
#: The candidates of memories stored whole (crit 20): they read the whole text too, and the
#: ruler adds the counts of the LongMemEval-S questions with a short evidence for them only.
LONG_TEXT = {"cabeca", "cabeca-janela"}
WHOLE = FULL_TEXT | LONG_TEXT
