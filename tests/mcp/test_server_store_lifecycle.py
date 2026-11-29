"""`axon serve` opens its store once and migrates once (F1.1a [r4 31])."""

from __future__ import annotations

import ast
import contextlib
import inspect

import pytest

pytestmark = pytest.mark.pg

pytest.importorskip("testcontainers.postgres")

from axon.mcp import server  # noqa: E402
from tests._store_helpers import count_opens  # noqa: E402

_CALLS = (
    ("axon_search_conversations", {"query": "q"}),
    ("get_session_memory", {"project": "p"}),
    ("get_adrs", {"project": "p", "ctx": "work"}),
    ("axon_health", {}),
)


async def test_one_open_per_process(monkeypatch: pytest.MonkeyPatch):
    counts = count_opens(monkeypatch)
    lifespan = getattr(server, "store_lifespan", None)

    async with lifespan(server.mcp) if lifespan else contextlib.nullcontext():
        for _ in range(5):
            for name, args in _CALLS:
                await server.mcp.call_tool(name, args)

    assert counts == {"migrations": 1, "open_store": 1}


async def test_the_server_is_built_with_the_lifespan():
    tree = ast.parse(inspect.getsource(server))
    [call] = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call) and ast.unparse(node.func) == "MCPServer"
    ]

    assert {k.arg: ast.unparse(k.value) for k in call.keywords} == {"lifespan": "store_lifespan"}


async def test_a_database_that_is_down_does_not_stop_the_server(monkeypatch: pytest.MonkeyPatch):
    """Today's behaviour: the server starts and its health tool reports the database."""
    monkeypatch.setenv(
        "AXON_PG_URL", "postgresql://axon:axon@127.0.0.1:1/axon_tests_have_no_database"
    )

    async with server.store_lifespan(server.mcp):
        report = await server.axon_health()

    assert "- postgres: down (" in report
