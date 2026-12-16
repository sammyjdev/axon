"""Chain 20261216-axon-uso-3-agentes, S1 on Postgres (crit 1, 2, 4): the four memory tools
of one `axon-mcp-<agent>` process over real rows of `openbot-<agent>` projects. Runs in
CI, each test on a database of its own."""

from __future__ import annotations

import asyncio
import re
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.pg

import asyncpg  # noqa: E402,F401 - a pg test needs the driver

from axon import provenance  # noqa: E402
from axon.store.memory import project_of  # noqa: E402
from tests._store_helpers import fetch, fresh_database  # noqa: E402

LINE = re.compile(r"^- (dec-\d+) \((\d{4}-\d{2}-\d{2})\): \[owner: ([a-z0-9._-]+)\] (.*)$")
AGENTS = ("parker", "jay", "scout", "dani")


@pytest.fixture
def dsn(monkeypatch, tmp_path):
    import axon.mcp.server as full
    from axon.observability.trace_store import TraceStore

    monkeypatch.setattr(full, "_TRACE_STORE",
                        TraceStore(runtime=SimpleNamespace(data_root=tmp_path / "trace")))
    with fresh_database() as url:
        monkeypatch.setenv("AXON_PG_URL", url)
        yield url


def _as(monkeypatch, agent: str, read_also: str | None = None) -> None:
    """The environment of one process, read afresh: `AXON_AGENT` and `AXON_READ_ALSO`."""
    monkeypatch.setenv("AXON_AGENT", agent)
    if read_also is None:
        monkeypatch.delenv("AXON_READ_ALSO", raising=False)
    else:
        monkeypatch.setenv("AXON_READ_ALSO", read_also)
    provenance.reset_for_tests()


async def _on_store(call):
    from axon.store import open_store

    async with open_store("default") as store:
        return await call(store.memory)


def _remember_as(monkeypatch, agent: str, text: str) -> str:
    """One memory written by the process of `agent`, in its own project."""
    _as(monkeypatch, agent)
    stored, memory_id = asyncio.run(_on_store(lambda m: m.remember(project_of(agent), text)))
    assert stored
    return memory_id


def _tool(monkeypatch, name: str, arguments: dict) -> tuple[bool, str]:
    """`name` called through the memory profile's MCP server, as a client would: the
    library checks the arguments, the server maps a failure to its closed code."""
    from axon.mcp import memory_tools

    async def run() -> tuple[bool, str]:
        from axon.store import open_store

        async with open_store("default") as store:
            monkeypatch.setattr(memory_tools, "_store", lambda: store.memory)
            try:
                result = await memory_tools.mcp.call_tool(name, arguments)
            except memory_tools.CodedToolError as exc:
                return True, exc.code
            return False, result.content[0].text

    return asyncio.run(run())


def _rows(dsn: str, memory_id: str) -> list[dict]:
    return asyncio.run(fetch(
        dsn, "SELECT id, frontmatter->>'repo' AS repo, origin_agent FROM decisions"
        " WHERE id = $1", memory_id))


# --- crit 1 -------------------------------------------------------------------------------


def test_an_imported_memory_of_openbot_jay_has_owner_jay(dsn, monkeypatch):
    _as(monkeypatch, "import-openbot")
    stored, memory_id = asyncio.run(_on_store(lambda m: m.import_item(
        project_of("jay"), "m-1", "o digest do jay roda cedo", None)))
    assert stored
    assert _rows(dsn, memory_id)[0]["origin_agent"] == "import-openbot"

    _as(monkeypatch, "jay")
    error, text = _tool(monkeypatch, "axon_recall", {"query": "digest"})
    assert not error
    [line] = text.splitlines()
    found = LINE.match(line)
    assert found and found.group(1) == memory_id
    assert (found.group(3), found.group(4)) == ("jay", "o digest do jay roda cedo")


# --- crit 2 -------------------------------------------------------------------------------


def test_four_projects_parker_reads_all_and_the_others_their_own(dsn, monkeypatch):
    ids = {a: _remember_as(monkeypatch, a, f"rota de entrega do {a}") for a in AGENTS}

    _as(monkeypatch, "parker", "jay,scout,dani")
    error, text = _tool(monkeypatch, "axon_recall", {"query": "rota entrega", "limit": 20})
    assert not error
    found = {LINE.match(line).group(3): LINE.match(line).group(1)
             for line in text.splitlines()}
    assert found == ids

    for agent in ("parker", "jay", "scout", "dani"):
        _as(monkeypatch, agent)
        _, text = _tool(monkeypatch, "axon_recall", {"query": "rota entrega", "limit": 20})
        lines = text.splitlines()
        assert len(lines) == 1, (agent, text)
        assert LINE.match(lines[0]).group(1, 3) == (ids[agent], agent)


def test_another_partition_is_not_read_through_read_also(dsn, monkeypatch):
    _remember_as(monkeypatch, "jay", "rota pessoal do jay")
    monkeypatch.setenv("AXON_PARTITION", "employer")
    _as(monkeypatch, "parker", "jay")
    assert _tool(monkeypatch, "axon_recall", {"query": "rota"}) \
        == (False, "no memories matching")


# --- crit 3 -------------------------------------------------------------------------------


def test_a_bad_name_is_invalid_read_scope(dsn, monkeypatch):
    _remember_as(monkeypatch, "parker", "rota do parker")
    _as(monkeypatch, "parker", "jay,Scout")
    assert _tool(monkeypatch, "axon_recall", {"query": "rota"}) == (True, "invalid_read_scope")


# --- crit 4 -------------------------------------------------------------------------------

JAY_TEXT = "a fila de deploy do jay fecha as 18h"


@pytest.mark.parametrize(("agent", "read_also"), [("scout", None), ("parker", "jay")])
def test_forget_and_remember_never_touch_the_jay_memory(dsn, monkeypatch, agent, read_also):
    jay_id = _remember_as(monkeypatch, "jay", JAY_TEXT)
    _as(monkeypatch, agent, read_also)

    assert _tool(monkeypatch, "axon_forget", {"id": jay_id}) == (True, "not_found")
    assert _tool(monkeypatch, "axon_forget",
                 {"id": jay_id, "project": "openbot-jay", "agent": "jay"}) \
        == (True, "not_found")
    assert _rows(dsn, jay_id) == [
        {"id": jay_id, "repo": project_of("jay"), "origin_agent": "jay"}]

    error, answer = _tool(monkeypatch, "axon_remember", {"text": JAY_TEXT})
    assert not error
    assert answer != f"already remembered {jay_id}"
    verb, new_id = answer.split(" ")
    assert verb == "remembered" and new_id != jay_id
    assert _rows(dsn, new_id) == [
        {"id": new_id, "repo": project_of(agent), "origin_agent": agent}]


def test_on_scout_extra_arguments_are_dropped(dsn, monkeypatch):
    jay_id = _remember_as(monkeypatch, "jay", JAY_TEXT)
    _as(monkeypatch, "scout")

    error, text = _tool(monkeypatch, "axon_recall",
                        {"query": "fila deploy jay", "agent": "jay", "project": "openbot-jay"})
    assert not error
    assert jay_id not in text and "[owner: jay]" not in text
    assert text == "no memories matching"

    error, answer = _tool(monkeypatch, "axon_remember",
                          {"text": "o scout le a fila", "agent": "jay"})
    assert not error and answer.startswith("remembered ")
    new_id = answer.split(" ")[1]
    assert _rows(dsn, new_id) == [
        {"id": new_id, "repo": project_of("scout"), "origin_agent": "scout"}]

    for name in ("axon_search", "axon_get_context"):
        assert _tool(monkeypatch, name, {"query": "fila", "project": "openbot-jay"}) \
            == (True, "unknown_tool")
