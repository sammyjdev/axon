"""The orderings the ruler measures. Each is `(memories, query, limit) -> memories`, pure.

`base` is a frozen copy of `axon.store.memory.rank` at master 718d087: it stays the
reference even after the product changes, so every run can measure before and after.
"""

from __future__ import annotations

from axon.store.memory import Memory, words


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


CANDIDATES = {"base": base, "produto": produto}
