"""The orderings the ruler measures. Each is `(memories, query, limit) -> memories`, pure.

`base` is a frozen copy of `axon.store.memory.rank` at master 718d087: it stays the
reference even after the product changes, so every run can measure before and after.
"""

from __future__ import annotations

from dataclasses import replace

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


CANDIDATES = {"base": base, "produto": produto, "texto-inteiro": texto_inteiro}
#: The candidates that read memories with the whole text; the others read the stored one.
FULL_TEXT = {"texto-inteiro"}
