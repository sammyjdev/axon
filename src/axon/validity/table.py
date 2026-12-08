"""The closed decision table of I-01 (criterion 4), computed at read time and never stored.

Every item of ONE partition gets a state: ``current``, ``superseded`` (by which item, on which
day), ``expired`` (on which day) or ``in conflict`` (with which items). In doubt the answer is
``in conflict``, never ``current``: a group of the same fact with different values that matches
no row of the table is in conflict.

Rows, for a group of items that are the same fact (facts.fact_of) with two or more values:
  1. all ``active``, one known origin, all on distinct UTC days, and the newest is current
     -> the newest is current; each older item with another value is superseded by it (an
     older item with the newest value agrees with it and stays current)
  2. two items tie on the newest UTC day -> all in conflict
  3. any item is a draft (or has no known status) or an unknown origin -> all in conflict
  4. the origins differ -> all in conflict
  5. the would-be replacement is not current (it is expired) -> the older ones are in conflict
  -  any other shape (two older items on one day, say) -> all in conflict
  6. a group with one value only (agreement) -> every item is current
A stored ``superseded`` status is honoured as a bare ``superseded`` label and the item takes no
part in a group; a stored ``deprecated`` item takes no part and gets no label. The expiry is a
label only (D-A): nothing expires automatically.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime

from axon.validity.facts import fact_of, validity_limit

CURRENT = "current"
SUPERSEDED = "superseded"
EXPIRED = "expired"
CONFLICT = "in conflict"

_KNOWN_STATUS = ("active",)


@dataclass(frozen=True)
class Item:
    """One item of a partition: a decision, or (PoC) a memory already in the caller's context."""

    id: str
    text: str
    day: date | datetime
    origin: str | None
    status: str | None
    partition: str


@dataclass(frozen=True)
class Validity:
    state: str
    others: tuple[str, ...] = ()
    on: date | None = None


def _utc_day(value: date | datetime) -> date:
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.astimezone(UTC)
        return value.date()
    return value


def classify(
    items: Iterable[Item], *, partition: str, reference: date | datetime
) -> dict[str, Validity]:
    """State of every item of ``partition``. Items of any other partition are dropped before
    anything is read."""
    if not partition:
        raise ValueError("axon.validity: a partition is required")
    ref = _utc_day(reference)
    mine = [it for it in items if it.partition == partition]
    out: dict[str, Validity] = {}

    expired: dict[str, date] = {}
    for it in mine:
        limit = validity_limit(it.text)
        if limit is not None and limit < ref:
            expired[it.id] = limit

    groups: dict[str, list[Item]] = {}
    for it in mine:
        if it.status == "superseded":
            out[it.id] = Validity(SUPERSEDED)
            continue
        if it.status == "deprecated":
            continue
        groups.setdefault(fact_of(it.text).key, []).append(it)

    def solo(it: Item) -> Validity:
        return Validity(EXPIRED, on=expired[it.id]) if it.id in expired else Validity(CURRENT)

    for group in groups.values():
        values = {it.id: fact_of(it.text).values for it in group}
        if len(set(values.values())) <= 1:  # row 6 (or a single item)
            for it in group:
                out[it.id] = solo(it)
            continue

        def differing(
            it: Item, group: list[Item] = group, values: dict = values
        ) -> tuple[str, ...]:
            return tuple(
                sorted(o.id for o in group if o.id != it.id and values[o.id] != values[it.id])
            )

        def all_conflict(group: list[Item] = group) -> None:
            for it in group:
                out[it.id] = Validity(CONFLICT, differing(it))

        if any(it.status not in _KNOWN_STATUS or not it.origin for it in group):  # row 3
            all_conflict()
            continue
        if len({it.origin for it in group}) > 1:  # row 4
            all_conflict()
            continue
        days = [_utc_day(it.day) for it in group]
        newest_day = max(days)
        if days.count(newest_day) > 1:  # row 2
            all_conflict()
            continue
        if len(set(days)) != len(days):  # unmatched shape: fail closed
            all_conflict()
            continue
        newest = group[days.index(newest_day)]
        if newest.id in expired:  # row 5
            out[newest.id] = Validity(EXPIRED, on=expired[newest.id])
            for it in group:
                if it is not newest:
                    out[it.id] = Validity(CONFLICT, differing(it))
            continue
        out[newest.id] = Validity(CURRENT)  # row 1
        for it in group:
            if it is newest:
                continue
            if values[it.id] == values[newest.id]:
                out[it.id] = solo(it)
            else:
                out[it.id] = Validity(SUPERSEDED, (newest.id,), newest_day)
    return out


def label(v: Validity | None) -> str:
    """The text of door 1: empty for current, else one bracketed label."""
    if v is None or v.state == CURRENT:
        return ""
    if v.state == SUPERSEDED:
        if not v.others:
            return "[superseded]"
        return f"[superseded by {v.others[0]} on {v.on.isoformat() if v.on else '?'}]"
    if v.state == EXPIRED:
        return f"[expired {v.on.isoformat() if v.on else '?'}]"
    return f"[in conflict with {', '.join(v.others)}]" if v.others else "[in conflict]"
