"""Criteria 1, 3, 4 and 5: the closed decision table, partitions and expiry.

Every row of the table has a property test: seed ``i01-prop``, 1,000 draws per row.
"""

from __future__ import annotations

import random
from datetime import date, timedelta

import pytest

from axon.validity import CONFLICT, CURRENT, EXPIRED, SUPERSEDED, Item, classify, label

REF = date(2026, 12, 7)
DRAWS = 1000
SUBJECTS = [
    "the public API",
    "the export job",
    "the search cache",
    "o worker de fila",
    "a fila de e-mail",
]
UNITS = ["requests per minute", "seconds", "dias", "itens", "MB"]


def _rng(row: str) -> random.Random:
    return random.Random(f"i01-prop|{row}")


def _text(
    rng: random.Random, value: int, subject: str | None = None, unit: str | None = None
) -> str:
    return f"Limit {subject or rng.choice(SUBJECTS)} at {value} {unit or rng.choice(UNITS)}"


def _values(rng: random.Random, n: int) -> list[int]:
    return rng.sample(range(1, 10_000), n)


def _days(rng: random.Random, n: int, *, distinct: bool = True) -> list[date]:
    base = date(2026, 1, 1)
    if distinct:
        return [base + timedelta(days=d) for d in rng.sample(range(330), n)]
    return [base + timedelta(days=rng.randrange(330)) for _ in range(n)]


def _group(rng: random.Random, n: int, **kw) -> list[Item]:
    subject, unit = rng.choice(SUBJECTS), rng.choice(UNITS)
    vals = _values(rng, n)
    days = kw.pop("days", None) or _days(rng, n)
    origin = kw.pop("origin", "axon:manual")
    return [
        Item(
            id=f"dec-{1000 + i}",
            text=_text(rng, v, subject, unit),
            day=d,
            origin=origin,
            status="active",
            partition="repo-a",
        )
        for i, (v, d) in enumerate(zip(vals, days, strict=True))
    ]


def _run(items: list[Item]) -> dict:
    return classify(items, partition="repo-a", reference=REF)


# ---- row 1: active, same origin, distinct days, newest current -> newest current, older superseded by it ----------
def test_row1_newest_current_older_superseded() -> None:
    rng = _rng("row1")
    for _ in range(DRAWS):
        items = _group(rng, rng.randint(2, 5))
        rng.shuffle(items)
        got = _run(items)
        newest = max(items, key=lambda i: i.day)
        assert got[newest.id].state == CURRENT
        for it in items:
            if it is not newest:
                assert got[it.id].state == SUPERSEDED
                assert got[it.id].others == (newest.id,)
                assert got[it.id].on == newest.day


# ---- row 2: tie on the newest UTC day -> all in conflict -------------------------------------------------------------
def test_row2_tie_on_newest_day_all_in_conflict() -> None:
    rng = _rng("row2")
    for _ in range(DRAWS):
        n = rng.randint(2, 5)
        days = _days(rng, n - 1)
        days.append(max(days))
        items = _group(rng, n, days=days)
        rng.shuffle(items)
        got = _run(items)
        assert all(got[i.id].state == CONFLICT for i in items)


# ---- row 3: a draft or an unknown origin -> in conflict; a draft never supersedes an active item ---------------------
def test_row3_draft_or_unknown_origin_in_conflict() -> None:
    rng = _rng("row3")
    for _ in range(DRAWS):
        items = _group(rng, rng.randint(2, 5))
        k = rng.randrange(len(items))
        bad = items[k]
        if rng.random() < 0.5:
            items[k] = Item(
                id=bad.id,
                text=bad.text,
                day=bad.day,
                origin=bad.origin,
                status="draft",
                partition=bad.partition,
            )
        else:
            items[k] = Item(
                id=bad.id,
                text=bad.text,
                day=bad.day,
                origin=rng.choice([None, ""]),
                status="active",
                partition=bad.partition,
            )
        got = _run(items)
        assert all(got[i.id].state == CONFLICT for i in items)
        assert not any(v.state == SUPERSEDED for v in got.values())


# ---- row 4: origins differ (AXON item against a caller context item) -> in conflict ---------------------------------
def test_row4_origins_differ_in_conflict() -> None:
    rng = _rng("row4")
    for _ in range(DRAWS):
        items = _group(rng, rng.randint(2, 5))
        k = rng.randrange(len(items))
        o = items[k]
        items[k] = Item(
            id=f"ctx-{k}",
            text=o.text,
            day=o.day,
            origin="openbot-native",
            status="active",
            partition=o.partition,
        )
        got = _run(items)
        assert all(got[i.id].state == CONFLICT for i in items)


# ---- row 5: the would-be replacement is not current -> the older one is in conflict, not superseded ------------------
def test_row5_replacement_not_current_gives_conflict() -> None:
    rng = _rng("row5")
    for _ in range(DRAWS):
        n = rng.randint(2, 5)
        items = _group(rng, n)
        newest = max(items, key=lambda i: i.day)
        # the newest carries an ISO limit already past: it is expired, so it cannot supersede
        limit = REF - timedelta(days=rng.randint(1, 300))
        exp = Item(
            id=newest.id,
            text=f"{newest.text} until {limit.isoformat()}",
            day=newest.day,
            origin=newest.origin,
            status="active",
            partition="repo-a",
        )
        olders = [
            Item(
                id=i.id,
                text=f"{i.text} until {(limit + timedelta(days=rng.randint(-50, 50))).isoformat()}",
                day=i.day,
                origin=i.origin,
                status="active",
                partition="repo-a",
            )
            for i in items
            if i is not newest
        ]
        got = _run([exp, *olders])
        assert got[exp.id].state == EXPIRED
        for o in olders:
            assert got[o.id].state == CONFLICT
            assert exp.id in got[o.id].others


# ---- row 6: the same value -> both current (agreement) -----------------------------------------------------------------
def test_row6_same_value_agreement_current() -> None:
    rng = _rng("row6")
    for _ in range(DRAWS):
        subject, unit, v = rng.choice(SUBJECTS), rng.choice(UNITS), rng.randrange(1, 10_000)
        n = rng.randint(2, 5)
        days = _days(rng, n, distinct=False)
        origins = [
            rng.choice(["axon:manual", "openbot-native", None, "axon:codex"]) for _ in range(n)
        ]
        statuses = [rng.choice(["active", "draft"]) for _ in range(n)]
        items = [
            Item(
                id=f"x-{i}",
                text=_text(rng, v, subject, unit),
                day=d,
                origin=o,
                status=s,
                partition="repo-a",
            )
            for i, (d, o, s) in enumerate(zip(days, origins, statuses, strict=True))
        ]
        got = _run(items)
        assert all(got[i.id].state == CURRENT for i in items)


# ---- fail-closed: older days that tie, even with a distinct newest, are not row 1 -> in conflict --------------------------
def test_unmatched_rows_fail_closed() -> None:
    rng = _rng("unmatched")
    for _ in range(DRAWS):
        n = rng.randint(3, 5)
        days = _days(rng, n)
        newest = max(days)
        older = [d for d in days if d != newest]
        older[1] = older[0]
        items = _group(rng, n, days=[*older, newest])
        got = _run(items)
        assert all(got[i.id].state == CONFLICT for i in items)


# ---- named cases --------------------------------------------------------------------------------------------------------
def test_case_v2_q056_axon_against_native_both_in_conflict() -> None:
    axon = Item(
        id="it-049",
        text="Rate limit the public API at 60 requests per minute per token",
        day=date(2026, 12, 6),
        origin="axon",
        status="active",
        partition="v2",
    )
    native = Item(
        id="mem-q056",
        text="Rate limit the public API at 120 requests per minute per token",
        day=date(2026, 11, 20),
        origin="openbot-native",
        status="active",
        partition="v2",
    )
    got = classify([axon, native], partition="v2", reference=REF)
    assert got["it-049"].state == CONFLICT and got["it-049"].others == ("mem-q056",)
    assert got["mem-q056"].state == CONFLICT and got["mem-q056"].others == ("it-049",)


def test_label_shapes_of_door_1() -> None:
    a = Item(
        id="dec-0031",
        text="cache TTL 60 s",
        day=date(2026, 10, 1),
        origin="axon:manual",
        status="active",
        partition="r",
    )
    b = Item(
        id="dec-0042",
        text="cache TTL 300 s",
        day=date(2026, 11, 14),
        origin="axon:manual",
        status="active",
        partition="r",
    )
    c = Item(
        id="dec-0050",
        text="freeze deploys until 2026-11-30",
        day=date(2026, 11, 1),
        origin="axon:manual",
        status="active",
        partition="r",
    )
    got = classify([a, b, c], partition="r", reference=REF)
    assert label(got["dec-0031"]) == "[superseded by dec-0042 on 2026-11-14]"
    assert label(got["dec-0042"]) == ""
    assert label(got["dec-0050"]) == "[expired 2026-11-30]"
    d = Item(
        id="dec-0057",
        text="cache TTL 5 s",
        day=date(2026, 12, 6),
        origin="axon:manual",
        status="draft",
        partition="r",
    )
    got = classify([a, b, d], partition="r", reference=REF)
    assert label(got["dec-0042"]) == "[in conflict with dec-0031, dec-0057]"
    assert label(got["dec-0057"]) == "[in conflict with dec-0031, dec-0042]"


def test_stored_superseded_status_is_labelled() -> None:
    a = Item(
        id="dec-0001",
        text="anything at all",
        day=date(2026, 1, 1),
        origin="axon:manual",
        status="superseded",
        partition="r",
    )
    got = classify([a], partition="r", reference=REF)
    assert got["dec-0001"].state == SUPERSEDED and label(got["dec-0001"]) == "[superseded]"


# ---- criterion 3: partition -------------------------------------------------------------------------------------------------
def test_missing_partition_raises() -> None:
    a = Item(id="a", text="x 1", day=REF, origin="o", status="active", partition="r")
    for bad in (None, ""):
        with pytest.raises(ValueError):
            classify([a], partition=bad, reference=REF)  # type: ignore[arg-type]


def test_other_partition_never_paired_nor_output() -> None:
    mine = Item(
        id="dec-0001",
        text="cache TTL 60 s",
        day=date(2026, 10, 1),
        origin="axon:manual",
        status="active",
        partition="repo-a",
    )
    other = Item(
        id="dec-9999",
        text="cache TTL 300 s",
        day=date(2026, 11, 14),
        origin="axon:manual",
        status="active",
        partition="repo-b",
    )
    got = classify([mine, other], partition="repo-a", reference=REF)
    assert set(got) == {"dec-0001"}
    assert got["dec-0001"].state == CURRENT
    assert "dec-9999" not in repr(got) and "300" not in repr(got)


# ---- criterion 5: expiry ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "text",
    [
        "Combinado temporário até 2026-11-30: o job roda às 3 horas",
        "Freeze deploys until 2026-11-30",
        "Válido até 2026-11-30: usar o proxy B",
        "Token expira em 2026-11-30",
    ],
)
def test_explicit_iso_limit_before_reference_is_expired(text: str) -> None:
    a = Item(id="m", text=text, day=date(2026, 11, 1), origin="o", status="active", partition="r")
    got = classify([a], partition="r", reference=REF)
    assert got["m"].state == EXPIRED and got["m"].on == date(2026, 11, 30)


@pytest.mark.parametrize(
    "text",
    [
        "Combinado temporário até sexta: o job roda às 3 horas",
        "Freeze deploys until 30/11",
        "Freeze deploys until 2026-12-07",
        "Freeze deploys until 2027-01-31",
        "Released on 2026-11-30",
    ],
)
def test_no_expired_label_without_past_explicit_iso_limit(text: str) -> None:
    a = Item(id="m", text=text, day=date(2026, 11, 1), origin="o", status="active", partition="r")
    assert classify([a], partition="r", reference=REF)["m"].state == CURRENT


def test_classify_never_mutates_items() -> None:
    a = Item(
        id="m",
        text="Freeze until 2026-11-30",
        day=date(2026, 11, 1),
        origin="o",
        status="active",
        partition="r",
    )
    before = repr(a)
    classify([a], partition="r", reference=REF)
    assert repr(a) == before
