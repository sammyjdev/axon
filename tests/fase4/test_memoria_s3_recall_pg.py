"""Chain 20261228-axon-analise, S3 on Postgres (crit 24): `axon_recall` gives a memory of up
to 2,000 characters whole, on one line, and reads only today's projects and partition.
Invented texts only."""

from __future__ import annotations

import asyncio
import re
import subprocess
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.pg

import asyncpg  # noqa: E402,F401 - a pg test needs the driver

from axon import provenance  # noqa: E402
from axon.store.memory import project_of  # noqa: E402
from tests._store_helpers import fresh_database  # noqa: E402

LINE = re.compile(r"^- (dec-\d+) \((\d{4}-\d{2}-\d{2})\): \[owner: ([a-z0-9._-]+)\] (.*)$")


@pytest.fixture
def dsn(monkeypatch, tmp_path):
    import axon.mcp.server as full
    from axon.observability.trace_store import TraceStore

    monkeypatch.setattr(full, "_TRACE_STORE",
                        TraceStore(runtime=SimpleNamespace(data_root=tmp_path / "trace")))
    monkeypatch.setenv("AXON_PARTITION", "personal")
    monkeypatch.delenv("AXON_MEMORY_MAX_CHARS", raising=False)
    with fresh_database() as url:
        monkeypatch.setenv("AXON_PG_URL", url)
        yield url


def _as(monkeypatch, agent: str, read_also: str | None = None) -> None:
    monkeypatch.setenv("AXON_AGENT", agent)
    if read_also is None:
        monkeypatch.delenv("AXON_READ_ALSO", raising=False)
    else:
        monkeypatch.setenv("AXON_READ_ALSO", read_also)
    provenance.reset_for_tests()


def _remember_as(monkeypatch, agent: str, text: str) -> str:
    from axon.store import open_store

    _as(monkeypatch, agent)

    async def run():
        async with open_store("default") as store:
            return await store.memory.remember(project_of(agent), text)

    stored, memory_id = asyncio.run(run())
    assert stored
    return memory_id


def _tool(monkeypatch, name: str, arguments: dict) -> tuple[bool, str]:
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


def _long(n: int, marker: str) -> str:
    """Exactly 2,000 invented characters: the marker in the head, a line break, filler."""
    head = f"nota {marker} sobre a rota longa do armazem\n"
    filler = f"trecho {n:04d} da descricao inventada; "
    body = head + filler * (2000 // len(filler) + 1)
    return body[:1990] + "fim-marca."


def test_a_2000_character_memory_with_a_line_break_comes_back_whole_on_one_line(
        dsn, monkeypatch):
    text = _long(1, "kappa")
    assert len(text) == 2000 and "\n" in text
    memory_id = _remember_as(monkeypatch, "jay", text)
    error, out = _tool(monkeypatch, "axon_recall", {"query": "kappa armazem"})
    assert not error
    lines = out.splitlines()
    assert len(lines) == 1
    m = LINE.match(lines[0])
    assert m.group(1, 3) == (memory_id, "jay")
    assert m.group(4) == text.replace("\n", " ")
    assert m.group(4).endswith("fim-marca.") and "…" not in m.group(4)


def test_limit_20_with_2000_character_texts_gives_20_whole_lines(dsn, monkeypatch):
    texts = {_remember_as(monkeypatch, "jay", _long(n, "lambda")): _long(n, "lambda")
             for n in range(22)}
    _as(monkeypatch, "jay")
    error, out = _tool(monkeypatch, "axon_recall", {"query": "lambda armazem", "limit": 20})
    assert not error
    lines = out.splitlines()
    assert len(lines) == 20
    for line in lines:
        m = LINE.match(line)
        assert m.group(4) == texts[m.group(1)].replace("\n", " ")


def test_a_long_memory_of_another_partition_does_not_appear(dsn, monkeypatch):
    _remember_as(monkeypatch, "jay", _long(2, "sigma"))
    monkeypatch.setenv("AXON_PARTITION", "employer")
    _as(monkeypatch, "parker", "jay")
    assert _tool(monkeypatch, "axon_recall", {"query": "sigma armazem"}) \
        == (False, "no memories matching")


def test_a_long_memory_of_an_agent_outside_read_also_does_not_appear(dsn, monkeypatch):
    _remember_as(monkeypatch, "scout", _long(3, "omega"))
    jay = _remember_as(monkeypatch, "jay", _long(4, "omega"))
    _as(monkeypatch, "parker", "jay")
    _, out = _tool(monkeypatch, "axon_recall", {"query": "omega armazem", "limit": 20})
    assert [LINE.match(line).group(1, 3) for line in out.splitlines()] == [(jay, "jay")]


def test_the_branch_touches_no_provenance_partition_or_migration_file():
    names = subprocess.run(["git", "diff", "--name-only", "34626ea", "--"],  # noqa: S607
                           capture_output=True, text=True, check=True).stdout.split()
    assert names, "the diff against 34626ea must be readable"
    bad = [n for n in names if "provenance" in n or "partition" in n or "/migrations/" in n]
    assert bad == []
