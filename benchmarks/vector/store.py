"""The store interface of the vector test: `put` vectors under ids, `query` the top k.

Every arm (L local, P Pinecone, S Amazon S3 Vectors) implements `VectorStore` with cosine
similarity, so the ruler measures only the store: the vectors are the same frozen files.
Arm L is `LocalStore`: exact search in memory with numpy, no index, no network.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

import numpy as np


@runtime_checkable
class VectorStore(Protocol):
    """A vector store as the ruler uses it. Scores are cosine similarity, higher first;
    ties go by id, so two stores with the same scores give the same order."""

    name: str

    def put(self, ids: Sequence[str], vectors: np.ndarray) -> None: ...

    def query(self, vector: np.ndarray, k: int) -> list[tuple[str, float]]: ...


def normalized(mat: np.ndarray) -> np.ndarray:
    """Rows scaled to length 1, as float32; a zero row is refused."""
    m = np.asarray(mat, dtype=np.float32)
    if m.ndim != 2:
        raise ValueError("vectors must be a 2-D array")
    norms = np.linalg.norm(m, axis=1, keepdims=True)
    if not np.all(norms > 0):
        raise ValueError("zero vector")
    return m / norms


class LocalStore:
    """Arm L: every vector in one float32 matrix, exact cosine by one matrix product."""

    name = "local"

    def __init__(self) -> None:
        self._ids: list[str] = []
        self._seen: set[str] = set()
        self._mat = np.zeros((0, 0), dtype=np.float32)

    def __len__(self) -> int:
        return len(self._ids)

    @property
    def nbytes(self) -> int:
        return int(self._mat.nbytes)

    def put(self, ids: Sequence[str], vectors: np.ndarray) -> None:
        ids = list(ids)
        m = normalized(vectors)
        if len(ids) != m.shape[0]:
            raise ValueError("ids and vectors differ in number")
        if len(set(ids)) != len(ids) or self._seen & set(ids):
            raise ValueError("duplicate id")
        if self._ids and m.shape[1] != self._mat.shape[1]:
            raise ValueError("another dimension")
        self._mat = m.copy() if not self._ids else np.vstack([self._mat, m])
        self._ids += ids
        self._seen |= set(ids)

    def query(self, vector: np.ndarray, k: int) -> list[tuple[str, float]]:
        if not self._ids or k <= 0:
            return []
        q = normalized(np.asarray(vector, dtype=np.float32).reshape(1, -1))[0]
        scores = self._mat @ q
        k = min(k, len(self._ids))
        # the k best, plus every row tied with the k-th, then (score desc, id asc)
        kth = np.partition(scores, len(scores) - k)[len(scores) - k]
        cand = np.flatnonzero(scores >= kth)
        best = sorted(cand.tolist(), key=lambda i: (-float(scores[i]), self._ids[i]))[:k]
        return [(self._ids[i], float(scores[i])) for i in best]


STORES: dict[str, type] = {"local": LocalStore}
