"""Validity labels on listed decisions (I-01, criterion 8), behind ``[recall] validity_labels``.

The state comes only from ``axon.validity``, over decisions of ONE repo (the partition). The
label is text in front of the summary; no decision leaves a list and nothing is written.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from axon.core.decision import Decision
from axon.validity import Item, classify, label


def _item(decision: Decision) -> Item:
    # One origin per capturing agent: a decision from another agent never replaces this one,
    # it only puts the pair in conflict (fail closed).
    return Item(
        id=decision.id,
        text=decision.summary,
        day=decision.timestamp,
        origin=f"axon:{decision.agent}",
        status=decision.status,
        partition=decision.repo,
    )


def decision_labels(decisions: Iterable[Decision], repo: str, now: datetime) -> dict[str, str]:
    """Decision id -> label, for the decisions of ``repo`` that are not current.

    Decisions of any other repo are dropped before classification. Duplicates by id keep the
    first one seen.
    """
    seen: dict[str, Decision] = {}
    for d in decisions:
        if d.repo == repo and d.id not in seen:
            seen[d.id] = d
    states = classify((_item(d) for d in seen.values()), partition=repo, reference=now)
    return {i: text for i, v in states.items() if (text := label(v))}


def with_label(text: str, label_text: str | None) -> str:
    """``label_text`` before ``text``, separated by one space; ``text`` unchanged without one."""
    return f"{label_text} {text}" if label_text else text
