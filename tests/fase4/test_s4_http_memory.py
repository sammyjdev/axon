"""Fase 4, S4 (crit 12-19) without a database: the HTTP door, the four memory tools, the
closed error codes, the trace and the timeouts. The store is a stand-in here; the
Postgres side is in test_s4_memory_pg.py."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from axon.mcp import http
from axon.store.memory import Memory, MemoryError, rank, words

TOKEN = "t0k3n-" + "x" * 40  # a test value, never a real secret
CANARY = "canary-7f3a9c"
PORT = 8766


# --- the token and the host (crit 12) -----------------------------------------------------


@pytest.mark.parametrize("host", ["127.0.0.1", "127.0.0.2", "::1", "localhost"])
def test_loopback_hosts(host):
    assert http.is_loopback(host)


@pytest.mark.parametrize("host", ["0.0.0.0", "10.0.0.5", "::", "example.com", ""])  # noqa: S104
def test_other_hosts(host):
    assert not http.is_loopback(host)


def _token_file(tmp_path: Path, content: str) -> Path:
    path = tmp_path / "token"
    path.write_text(content, encoding="utf-8")
    return path


def test_the_token_is_the_file_without_surrounding_whitespace(tmp_path, monkeypatch):
    monkeypatch.setenv(http.TOKEN_FILE_ENV, str(_token_file(tmp_path, f"  {TOKEN}\n")))
    assert http.load_token() == TOKEN


@pytest.mark.parametrize("case", ["unset", "missing", "short", "binary"])
def test_a_missing_or_short_token_is_refused(tmp_path, monkeypatch, case):
    if case == "unset":
        monkeypatch.delenv(http.TOKEN_FILE_ENV, raising=False)
    elif case == "missing":
        monkeypatch.setenv(http.TOKEN_FILE_ENV, str(tmp_path / "nothing"))
    elif case == "short":
        monkeypatch.setenv(http.TOKEN_FILE_ENV, str(_token_file(tmp_path, "x" * 31)))
    else:
        path = tmp_path / "token"
        path.write_bytes(b"\xff\xfe" * 40)
        monkeypatch.setenv(http.TOKEN_FILE_ENV, str(path))
    with pytest.raises(http.ServeRefused, match="^mcp_token_missing"):
        http.load_token()


def _no_serving(monkeypatch):
    import uvicorn

    def refuse(*_a, **_kw):
        raise AssertionError("bound a port")

    monkeypatch.setattr(uvicorn, "run", refuse)


def test_serve_refuses_a_non_loopback_host_before_binding(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from axon.__main__ import app

    _no_serving(monkeypatch)
    monkeypatch.setenv(http.TOKEN_FILE_ENV, str(_token_file(tmp_path, TOKEN)))
    result = CliRunner().invoke(
        app, ["serve", "--transport", "http", "--host", "0.0.0.0", "--port", "1"])  # noqa: S104
    assert result.exit_code == 1
    assert "refusing non-loopback host" in result.output
    assert TOKEN not in result.output


def test_serve_refuses_without_a_token_before_binding(monkeypatch):
    from typer.testing import CliRunner

    from axon.__main__ import app

    _no_serving(monkeypatch)
    monkeypatch.delenv(http.TOKEN_FILE_ENV, raising=False)
    result = CliRunner().invoke(app, ["serve", "--transport", "http", "--port", "1"])
    assert result.exit_code == 1
    assert "mcp_token_missing" in result.output


def test_serve_with_no_transport_stays_stdio(monkeypatch):
    from typer.testing import CliRunner

    import axon.mcp.server as full
    from axon.__main__ import app

    ran = []
    monkeypatch.setattr(full, "main", lambda: ran.append("stdio"))
    _no_serving(monkeypatch)
    assert CliRunner().invoke(app, ["serve"]).exit_code == 0
    assert ran == ["stdio"]


# --- the app: bearer, host, origin, the four tools (crit 13, 14) --------------------------


class FakeMemories:
    """The store's memory part, in memory. `fail` makes every call raise it."""

    def __init__(self) -> None:
        self.items: dict[str, Memory] = {}
        self.fail: BaseException | None = None
        self.delay = 0.0

    async def _maybe(self) -> None:
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail is not None:
            raise self.fail

    async def all_of(self, project: str) -> list[Memory]:
        await self._maybe()
        return list(self.items.values())

    async def remember(self, project: str, text: str) -> tuple[bool, str]:
        await self._maybe()
        if not text.strip():
            raise MemoryError("empty_text")
        for m in self.items.values():
            if m.text == text:
                return False, m.id
        memory_id = f"dec-{len(self.items) + 1:03d}"
        self.items[memory_id] = Memory(memory_id, text, datetime.now(UTC), "test-agent")
        return True, memory_id

    async def forget(self, project: str, memory_id: str) -> None:
        await self._maybe()
        if self.items.pop(memory_id, None) is None:
            raise MemoryError("not_found")


@pytest.fixture
def memories(monkeypatch):
    import axon.mcp.server as full
    from axon.mcp import memory_tools

    async def nothing() -> None:
        return None

    monkeypatch.setattr(full, "open_process_store", nothing)
    monkeypatch.setattr(full, "close_process_store", nothing)
    fake = FakeMemories()
    monkeypatch.setattr(memory_tools, "_store", lambda: fake)
    return fake


@pytest.fixture
def traces(tmp_path, monkeypatch):
    import axon.mcp.server as full
    from axon.observability.trace_store import TraceStore

    store = TraceStore(runtime=SimpleNamespace(data_root=tmp_path / "trace_data"))
    monkeypatch.setattr(full, "_TRACE_STORE", store)
    return store


@pytest.fixture
def client(memories, traces):
    from starlette.testclient import TestClient

    from axon.mcp.memory_tools import MemoryServer
    from axon.mcp.memory_tools import mcp as server

    assert isinstance(server, MemoryServer)
    # A new session manager per test: the SDK runs one only once.
    server._session_manager = None  # noqa: SLF001
    app = http.build_app(server, TOKEN, PORT)
    with TestClient(app, base_url=f"http://127.0.0.1:{PORT}") as c:
        yield c


_HEADERS = {"Accept": "application/json, text/event-stream",
            "Content-Type": "application/json"}


def _rpc(client, method: str, params: dict | None = None, *, token: str | None = TOKEN,
         headers: dict | None = None):
    sent = dict(_HEADERS)
    if token is not None:
        sent["Authorization"] = f"Bearer {token}"
    sent.update(headers or {})
    return client.post("/mcp", headers=sent, content=json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}))


def _call(client, name: str, arguments: dict) -> tuple[bool, str]:
    response = _rpc(client, "tools/call", {"name": name, "arguments": arguments})
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    return bool(result.get("isError")), result["content"][0]["text"]


@pytest.mark.parametrize("token", [None, "", "x" * 46, TOKEN + "x", TOKEN[:-1]])
def test_a_request_without_the_token_is_401_and_runs_no_tool(client, memories, token):
    response = _rpc(client, "tools/call",
                    {"name": "axon_remember", "arguments": {"text": "never stored"}},
                    token=token)
    assert response.status_code == 401
    assert response.json() == {"error": "unauthorized"}
    assert memories.items == {}


def test_a_basic_or_lowercase_scheme(client):
    assert _rpc(client, "tools/list", token=None,
                headers={"Authorization": f"Basic {TOKEN}"}).status_code == 401
    assert _rpc(client, "tools/list", token=None,
                headers={"Authorization": f"bearer {TOKEN}"}).status_code == 200


def test_another_host_is_421_and_another_origin_403(client):
    assert _rpc(client, "tools/list", headers={"Host": "evil.example:8766"}).status_code == 421
    assert _rpc(client, "tools/list",
                headers={"Origin": "http://evil.example"}).status_code == 403
    assert _rpc(client, "tools/list",
                headers={"Origin": f"http://localhost:{PORT}"}).status_code == 200


def test_the_memory_profile_lists_exactly_four_tools(client):
    response = _rpc(client, "tools/list")
    assert response.status_code == 200
    names = sorted(t["name"] for t in response.json()["result"]["tools"])
    assert names == sorted(["axon_recall", "axon_remember", "axon_forget", "axon_health"])


def test_another_tool_name_is_unknown_tool(client):
    assert _call(client, "axon_capture", {"summary": "x"}) == (True, "unknown_tool")


def test_no_session_is_kept_between_requests(client):
    response = _rpc(client, "tools/list")
    assert "mcp-session-id" not in {k.lower() for k in response.headers}


DIGEST = "Digest diário às 09:00 (horário de Brasília)"


def test_remember_recall_forget_over_http(client):
    assert _call(client, "axon_remember", {"text": DIGEST}) == (False, "remembered dec-001")
    assert _call(client, "axon_remember", {"text": DIGEST}) \
        == (False, "already remembered dec-001")
    assert _call(client, "axon_remember", {"text": "   "}) == (True, "empty_text")
    error, text = _call(client, "axon_recall", {"query": "horario digest"})
    assert not error
    assert text.startswith("- dec-001 (") and text.endswith(DIGEST)
    assert _call(client, "axon_recall", {"query": "nada"}) == (False, "no memories matching")
    for limit in (0, 21):
        assert _call(client, "axon_recall", {"query": "digest", "limit": limit}) \
            == (True, "invalid_limit")
    assert _call(client, "axon_forget", {"id": "dec-001"}) == (False, "forgotten dec-001")
    assert _call(client, "axon_forget", {"id": "dec-001"}) == (True, "not_found")
    assert _call(client, "axon_recall", {"query": "digest"}) == (False, "no memories matching")


def test_health_over_http_tells_no_database_message_or_vault_path(client, monkeypatch):
    """Rita F4: the memory profile reports codes, never the probe's text or a path."""
    import axon.mcp.server as full

    class Refused(Exception):
        sqlstate = "28P01"

    async def down() -> None:
        raise Refused(f"password authentication failed for user {CANARY}")

    monkeypatch.setattr(full, "_probe_postgres", down)
    monkeypatch.setattr(full, "discover_vault", lambda: f"/srv/{CANARY}/vault")
    error, text = _call(client, "axon_health", {})
    assert not error and CANARY not in text and "/srv" not in text
    assert "- postgres: down (sqlstate_28P01)" in text and "- vault: found" in text

    async def up() -> None:
        return None

    monkeypatch.setattr(full, "_probe_postgres", up)
    monkeypatch.setattr(full, "discover_vault", lambda: None)
    text = _call(client, "axon_health", {})[1]
    assert "- postgres: ok" in text and "- vault: not found" in text


def test_a_bad_argument_is_invalid_arguments_without_the_value(client):
    error, text = _call(client, "axon_recall", {"query": CANARY, "limit": CANARY})
    assert (error, text) == (True, "invalid_arguments")


# --- the trace and the error texts (crit 13, 18) -----------------------------------------


def _trace_text(traces) -> str:
    return json.dumps([r.model_dump(mode="json") for r in traces.load_all()], default=str)


def test_no_canary_in_the_trace_or_an_error_text(client, memories, traces, caplog, capsys):
    caplog.set_level("DEBUG")
    assert _call(client, "axon_remember", {"text": f"fato {CANARY}"})[0] is False
    assert _call(client, "axon_recall", {"query": f"fato {CANARY}"})[0] is False
    memories.fail = RuntimeError(f"database said {CANARY}")
    assert _call(client, "axon_recall", {"query": CANARY}) == (True, "error")
    assert _call(client, "axon_forget", {"id": CANARY}) == (True, "error")

    lines = _trace_text(traces)
    assert lines and CANARY not in lines
    assert "error_msg" not in lines
    records = traces.load_all()
    errors = [r.payload for r in records if r.stage == "error"]
    assert errors and all(p["error_code"] == "error" for p in errors)
    assert all(p["error_type"] == "RuntimeError" for p in errors)
    results = [r.payload for r in records if r.stage == "result"]
    assert {"ids": "dec-001", "count": 1} in results
    invoked = [r.payload for r in records if r.stage == "invoke"]
    assert any("text_sha8" in p and p.get("text_len") == len(f"fato {CANARY}") for p in invoked)

    seen = caplog.text + "".join(capsys.readouterr())
    assert CANARY not in seen
    assert TOKEN not in seen and TOKEN not in lines


def test_a_closed_code_of_the_store_is_the_error_text(client, memories):
    from axon.store.errors import StoreSchemaBehind

    memories.fail = StoreSchemaBehind(["0099_x"])
    assert _call(client, "axon_remember", {"text": "x"}) == (True, "schema_behind")


# --- the timeouts (crit 19) ---------------------------------------------------------------


def test_a_tool_past_its_limit_ends_with_timeout(client, memories, traces, monkeypatch):
    monkeypatch.setenv("AXON_TOOL_TIMEOUT_S", "0.2")
    memories.delay = 2.0
    assert _call(client, "axon_recall", {"query": "digest"}) == (True, "timeout")
    errors = [r.payload for r in traces.load_all() if r.stage == "error"]
    assert errors[-1]["error_code"] == "timeout"


def test_without_the_limit_a_slow_tool_finishes(client, memories, monkeypatch):
    monkeypatch.delenv("AXON_TOOL_TIMEOUT_S", raising=False)
    memories.delay = 0.3
    assert _call(client, "axon_recall", {"query": "digest"}) == (False, "no memories matching")


def test_a_cancelled_statement_is_the_code_timeout():
    from axon.observability.traced_tool import error_code

    class Cancelled(Exception):
        sqlstate = "57014"

    class Other(Exception):
        sqlstate = "23505"

    assert error_code(Cancelled(CANARY)) == "timeout"
    assert error_code(TimeoutError()) == "timeout"
    assert error_code(Other(CANARY)) == "sqlstate_23505"
    assert error_code(RuntimeError(CANARY)) == "error"


@pytest.mark.parametrize("raw", ["0", "-1", "abc"])
def test_a_bad_limit_is_refused(monkeypatch, raw):
    from axon.observability.traced_tool import tool_timeout_s
    from axon.store.pool import statement_timeout_ms

    monkeypatch.setenv("AXON_TOOL_TIMEOUT_S", raw)
    monkeypatch.setenv("AXON_STATEMENT_TIMEOUT_MS", raw)
    with pytest.raises(ValueError):
        tool_timeout_s()
    with pytest.raises(ValueError):
        statement_timeout_ms()


def test_the_pool_sets_the_statement_timeout_only_when_asked(monkeypatch):
    import asyncpg

    from axon.store import pool

    seen = []

    async def fake_pool(dsn, **kwargs):
        seen.append(kwargs)
        return "pool"

    monkeypatch.setattr(asyncpg, "create_pool", fake_pool)
    monkeypatch.delenv("AXON_STATEMENT_TIMEOUT_MS", raising=False)
    asyncio.run(pool.create_pool("postgresql://unused", min_size=1))
    monkeypatch.setenv("AXON_STATEMENT_TIMEOUT_MS", "500")
    asyncio.run(pool.create_pool("postgresql://unused", server_settings={"a": "b"}))
    assert seen[0] == {"min_size": 1}
    assert seen[1]["server_settings"] == {"a": "b", "statement_timeout": "500"}


class _Pool:
    def __init__(self, errors: list[BaseException | None]) -> None:
        self.errors = errors
        self.expired = 0
        self.calls = 0

    def acquire(self):
        pool = self

        class _Acquired:
            async def __aenter__(self):
                return pool

            async def __aexit__(self, *_exc):
                return False

        return _Acquired()

    async def expire_connections(self) -> None:
        self.expired += 1


def test_a_dead_connection_is_retried_once_on_a_new_one():
    import asyncpg

    from axon.store.pool import run_on

    pool = _Pool([])

    async def call(con):
        pool.calls += 1
        if pool.calls == 1:
            raise asyncpg.ConnectionDoesNotExistError("gone")
        return "ok"

    assert asyncio.run(run_on(pool, call)) == "ok"
    assert (pool.calls, pool.expired) == (2, 1)


def test_another_error_or_a_second_death_is_not_retried():
    import asyncpg

    from axon.store.pool import run_on

    pool = _Pool([])

    async def always_dead(con):
        pool.calls += 1
        raise asyncpg.InterfaceError("gone")

    with pytest.raises(asyncpg.InterfaceError):
        asyncio.run(run_on(pool, always_dead))
    assert pool.calls == 2

    pool = _Pool([])

    async def refused(con):
        pool.calls += 1
        raise ValueError("no")

    with pytest.raises(ValueError):
        asyncio.run(run_on(pool, refused))
    assert (pool.calls, pool.expired) == (1, 0)


# --- recall's order (crit 16) -------------------------------------------------------------


def _m(memory_id: str, text: str, days_ago: int) -> Memory:
    return Memory(memory_id, text, datetime(2026, 12, 1, tzinfo=UTC) - timedelta(days=days_ago),
                  "test-agent")


def test_horario_digest_finds_the_digest():
    found = rank([_m("dec-001", "Digest diário às 09:00 (horário de Brasília)", 3),
                  _m("dec-002", "Prefiro respostas curtas", 1)], "horario digest", 5)
    assert [m.id for m in found] == ["dec-001"]


def test_more_shared_words_then_newer_then_id():
    memories = [
        _m("dec-001", "deploy de sexta", 1),
        _m("dec-002", "deploy de sexta à noite", 5),
        _m("dec-003", "deploy cedo", 1),
        _m("dec-004", "deploy tarde", 1),
        _m("dec-005", "nada a ver", 0),
    ]
    found = rank(memories, "deploy sexta noite", 10)
    assert [m.id for m in found] == ["dec-002", "dec-001", "dec-003", "dec-004"]
    assert rank(memories, "deploy sexta noite", 10) == found
    assert [m.id for m in rank(memories, "deploy sexta noite", 2)] == ["dec-002", "dec-001"]


def test_words_of_fewer_than_three_characters_match_nothing():
    assert words("às 9h de BR") == set()
    assert rank([_m("dec-001", "às 9h de BR", 0)], "de as", 5) == []
