"""Characterization of the failure and outcome tag filters on Postgres (F1.1a [r4 1] c).

It pins today's `LIKE` over the JSON text of the tags, read at 096c0ef9 (P3 3.8). It is
not a specification.
"""

from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.pg

pytest.importorskip("testcontainers.postgres")

from axon.store.failure_store import FailureRecord, FailureStore  # noqa: E402
from axon.store.outcome_store import OutcomeRecord, OutcomeStore  # noqa: E402

_ROWS = (["db", "dbx"], ["x-db"])


async def test_failures_by_tag():
    store = FailureStore(dsn=os.environ["AXON_PG_URL"])
    await store.init()
    for tags in _ROWS:
        await store.save_failure(
            FailureRecord(
                project="p", operation="op", error_message="m", probable_cause="c", tags=tags
            )
        )

    found = await store.find_failures_by_tag("db")

    assert [f.tags for f in found] == [["db", "dbx"]]


async def test_outcomes_by_tag():
    store = OutcomeStore(dsn=os.environ["AXON_PG_URL"])
    await store.init()
    for tags in _ROWS:
        await store.save_outcome(
            OutcomeRecord(project="p", context="ship", summary="s", outcome="o", tags=tags)
        )

    found = await store.find_outcomes_by_tag("db")

    assert [o.tags for o in found] == [["db", "dbx"]]
