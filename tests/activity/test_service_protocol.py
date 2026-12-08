"""The activity service holds no SQL and knows no driver (F1.1a [r4 9])."""

from __future__ import annotations

import ast
import os
import re
from pathlib import Path

import pytest

_SERVICE = Path(__file__).resolve().parents[2] / "src" / "axon" / "activity" / "service.py"
_SQL = re.compile(r"\b(SELECT|INSERT)\b")


def _problems(source: str) -> list[str]:
    tree = ast.parse(source)
    found = [
        f"{node.lineno}: SQL" for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
        and (_SQL.search(node.value) or "_ensure_pool" in node.value)
    ]
    found += [
        f"{node.lineno}: _ensure_pool" for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and node.attr == "_ensure_pool"
    ]
    found += [
        f"{node.lineno}: asyncpg" for node in ast.walk(tree)
        if isinstance(node, ast.Import | ast.ImportFrom) and "asyncpg" in ast.unparse(node)
    ]
    return found


def test_service_has_no_sql():
    assert _problems("x = 'SELECT 1'")
    assert _problems("y = self.repo._ensure_pool()")
    assert _problems(_SERVICE.read_text(encoding="utf-8")) == []


@pytest.mark.pg
@pytest.mark.parametrize("backend", ["pg"])
async def test_size_bytes_semantics(backend: str):
    from axon.activity.service import ActivityService
    from axon.store import open_store
    from tests._store_helpers import value

    async with open_store("default") as store:
        report = await ActivityService(store.activity).health()

    # Fase 3: the bytes of this process's partition only, not the table's
    expected = await value(
        os.environ["AXON_PG_URL"],
        "SELECT COALESCE(sum(pg_column_size(e.*)), 0) FROM activity_events e"
        " WHERE identity_partition = 'personal'",
    )
    assert (report.size_bytes, report.size_source) == (expected, "pg_column_size")
    # the name the CLI and the HTTP API print is unchanged
    assert report.stored_bytes == expected


@pytest.mark.pg
async def test_timeline_search_and_export_go_through_the_protocol():
    from axon.activity.models import ActivityFilters
    from axon.activity.service import ActivityService

    calls: list[str] = []

    class Repository:
        async def list_session_events(self, session_id):
            calls.append(f"events {session_id}")
            return []

        async def search_events(self, query, *, filters, limit, offset):
            calls.append(f"search {query} {limit} {offset}")
            return []

        async def get_session(self, session_id):
            calls.append(f"session {session_id}")
            return None

    service = ActivityService(Repository())
    assert await service.get_session_timeline("s") == []
    page = await service.search_activity("q", filters=ActivityFilters(), limit=3, cursor="4")
    assert (page.events, page.next_cursor) == ([], None)
    assert [line async for line in service.export_activity("s")] == []

    assert calls == ["events s", "search q 4 4", "session s", "events s"]
