"""Door 17 (F1.1a): no test, and no Python child of a test, reaches the live database.

The guard's own tests connect only to a throwaway listener on a random port, which
they name in AXON_NETGUARD_TEST_PORT, and count their refusals in their own file.
Nothing here opens, binds, maps or fakes the real port.
"""

from __future__ import annotations

import ast
import asyncio
import json
import os
import re
import socket
import subprocess
import sys
import threading
import warnings
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from tests._inner_session import INI, REAL_CONFTEST, conftest_source

pytest_plugins = ("pytester",)

_TESTS = Path(__file__).resolve().parent
_REPO = _TESTS.parent
_GUARD = _TESTS / "_netguard"
_UNREACHABLE = "postgresql://axon:axon@127.0.0.1:1/axon_tests_have_no_database"
_ERROR = "LiveDatabaseGuardError"
_TEST_PORT = "AXON_NETGUARD_TEST_PORT"
_COUNT_FILE = "AXON_NETGUARD_COUNT_FILE"
_PARENT = "AXON_NETGUARD_PARENT_SESSION"
_POSTGRES_FILES = (
    "scripts/test_rekey_sessions.py",
    "scripts/test_purge_test_artifacts.py",
    "observability/test_traced_tool_failure_persists.py",
    "cli/test_session_note_repo_key.py",
    "mcp/test_repo_resolution.py",
    "activity/test_backfill_cli.py",
    "activity/test_importer.py",
    "integration/test_activity_history_restore.py",
)


class _StandIn:
    """A throwaway listener that accepts, reads what comes and closes."""

    def __init__(self, count_file: Path) -> None:
        self.count_file = count_file
        self.accepted = 0
        self.received = 0
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._socket.bind(("127.0.0.1", 0))
        self._socket.listen(16)
        self._socket.settimeout(0.05)
        self.port: int = self._socket.getsockname()[1]
        self._stop = threading.Event()
        self._idle = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                client, _ = self._socket.accept()
            except TimeoutError:
                self._idle.set()
                continue
            except OSError:
                return
            self.accepted += 1
            with client:
                client.settimeout(0.2)
                try:
                    self.received += len(client.recv(4096))
                except OSError:
                    pass

    def settle(self) -> tuple[int, int]:
        """(accepted, received) once nothing is waiting to be accepted."""
        self._idle.clear()
        self._idle.wait(2)
        return self.accepted, self.received

    def refusals(self) -> int:
        if not self.count_file.exists():
            return 0
        return len(self.count_file.read_text(encoding="utf-8").splitlines())

    def close(self) -> None:
        self._stop.set()
        self._thread.join(2)
        self._socket.close()


@pytest.fixture
def stand_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[_StandIn]:
    listener = _StandIn(tmp_path / "self-test-refusals")
    monkeypatch.setenv(_TEST_PORT, str(listener.port))
    monkeypatch.setenv(_COUNT_FILE, str(listener.count_file))
    yield listener
    listener.close()


def _attempt(call: Callable[[], object]) -> str | None:
    """The name of what the call raised, so a missing guard class is not an import error."""
    try:
        call()
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException as exc:  # noqa: BLE001 - the guard's error is a BaseException
        return type(exc).__name__
    return None


def _child(code: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    # S603: argv list, no shell; the code is a constant of this file
    # https://docs.astral.sh/ruff/rules/subprocess-without-shell-equals-true/
    return subprocess.run(  # noqa: S603
        [sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60
    )


def _inner(pytester: pytest.Pytester, source: str, extra: str = ""):
    pytester.makeini(INI)
    pytester.makeconftest(conftest_source(extra))
    pytester.makepyfile(test_inner=source)
    return pytester.runpytest_subprocess("-q", "-p", "no:cacheprovider")


def _output(result) -> str:
    return result.stdout.str() + result.stderr.str()


# ── the default URL ──────────────────────────────────────────────────────────


def test_default_url_is_unreachable_under_pytest(monkeypatch: pytest.MonkeyPatch):
    from axon.config.runtime import load_runtime_config

    monkeypatch.delenv("AXON_PG_URL", raising=False)

    assert load_runtime_config().pg_url == _UNREACHABLE


def test_default_in_force_at_collection(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
):
    source = f"""\
from axon.cli import pb
from axon.config.runtime import load_runtime_config

CONFIG, PB = load_runtime_config().pg_url, pb._RUNTIME.pg_url


def test_it():
    assert (CONFIG, PB) == ({_UNREACHABLE!r}, {_UNREACHABLE!r})
"""
    for value in ("postgresql://operator@127.0.0.1:2/sentinel", None):
        monkeypatch.delenv("AXON_PG_URL", raising=False)
        if value:
            monkeypatch.setenv("AXON_PG_URL", value)
        result = _inner(pytester, source)
        assert result.ret == 0, _output(result)


# ── the guarded set ──────────────────────────────────────────────────────────


def test_5433_is_always_guarded(monkeypatch: pytest.MonkeyPatch):
    from tests._netguard import guarded_ports
    from tests._netguard.ports import REAL_DB_PORT

    published = re.search(r'"(\d+):5432"', (_REPO / "docker-compose.yml").read_text())
    assert published and REAL_DB_PORT == int(published[1])
    monkeypatch.delenv(_TEST_PORT, raising=False)
    assert REAL_DB_PORT in guarded_ports()
    monkeypatch.setenv(_TEST_PORT, "6543")
    assert REAL_DB_PORT in guarded_ports()


def test_stand_in_port_is_test_only(monkeypatch: pytest.MonkeyPatch):
    from tests._netguard import guarded_ports
    from tests._netguard.ports import REAL_DB_PORT

    monkeypatch.delenv(_TEST_PORT, raising=False)
    assert guarded_ports() == {REAL_DB_PORT}
    monkeypatch.setenv(_TEST_PORT, "6543")
    assert guarded_ports() == {REAL_DB_PORT, 6543}
    monkeypatch.delenv("AXON_TEST_NETGUARD")
    assert guarded_ports() == {REAL_DB_PORT}


# ── every connect path ───────────────────────────────────────────────────────


def _blocking(port: int, how: str) -> None:
    if how == "create_connection":
        socket.create_connection(("localhost", port), timeout=5).close()
        return
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as client:
        client.settimeout(5)
        getattr(client, how)(("127.0.0.1", port))


def _selector(work: Callable) -> None:
    loop = asyncio.SelectorEventLoop()
    try:
        loop.run_until_complete(work(loop))
    finally:
        loop.close()


async def _loop_connection(loop, port: int) -> None:
    transport, _ = await loop.create_connection(asyncio.Protocol, "localhost", port)
    transport.close()


async def _loop_sock_connect(loop, port: int) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as client:
        client.setblocking(False)
        await loop.sock_connect(client, ("127.0.0.1", port))


async def _asyncpg(port: int, how: str) -> None:
    import asyncpg

    dsn = f"postgresql://axon:axon@127.0.0.1:{port}/axon"
    if how == "connect":
        await asyncpg.connect(dsn, timeout=5)
    else:
        # min_size=0: with more, the pool also dials on its own, beside this call
        pool = await asyncpg.create_pool(dsn, min_size=0, max_size=1, timeout=5)
        await pool.acquire()


def _driver(name: str, entry: str, port: int) -> None:
    module = pytest.importorskip(name)
    target = f"host=localhost port={port} dbname=axon connect_timeout=5"
    if entry == "connect":
        module.connect(target)
    elif entry == "Connection":
        module.Connection.connect(target)
    else:
        _selector(lambda _loop: module.AsyncConnection.connect(target))


_PATHS: dict[str, Callable[[int], None]] = {
    "socket_connect": lambda port: _blocking(port, "connect"),
    "socket_connect_ex": lambda port: _blocking(port, "connect_ex"),
    "create_connection": lambda port: _blocking(port, "create_connection"),
    "selector_create_connection": lambda port: _selector(lambda x: _loop_connection(x, port)),
    "selector_sock_connect": lambda port: _selector(lambda x: _loop_sock_connect(x, port)),
    "asyncpg_connect": lambda port: asyncio.run(_asyncpg(port, "connect")),
    "asyncpg_create_pool": lambda port: asyncio.run(_asyncpg(port, "create_pool")),
    "psycopg_connect": lambda port: _driver("psycopg", "connect", port),
    "psycopg_connection_connect": lambda port: _driver("psycopg", "Connection", port),
    "psycopg_async_connect": lambda port: _driver("psycopg", "AsyncConnection", port),
    "psycopg2_connect": lambda port: _driver("psycopg2", "connect", port),
}


@pytest.mark.parametrize(
    "path",
    [pytest.param(p, marks=pytest.mark.pg if p.startswith("asyncpg") else ()) for p in _PATHS],
)
def test_every_connect_path_is_refused(path: str, stand_in: _StandIn):
    raised = _attempt(lambda: _PATHS[path](stand_in.port))
    if raised == "Skipped":
        pytest.skip(f"{path}: the driver is not installed")

    assert (stand_in.settle()[0], raised, stand_in.refusals()) == (0, _ERROR, 1)


def test_another_port_and_another_host_are_untouched(
    stand_in: _StandIn, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.delenv(_TEST_PORT)

    assert _attempt(lambda: _blocking(stand_in.port, "connect")) is None
    assert stand_in.settle()[0] == 1
    assert stand_in.refusals() == 0


def test_uvloop_is_blocked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A module of that name is importable, and still refused."""
    (tmp_path / "uvloop.py").write_text("", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, "uvloop", raising=False)

    with pytest.raises(ImportError):
        import uvloop  # noqa: F401


# ── a refusal fails the run ──────────────────────────────────────────────────

_SWALLOWS = """\
import asyncio
import os

import asyncpg
import pytest

PORT = int(os.environ["AXON_NETGUARD_TEST_PORT"])


async def _open():
    con = await asyncpg.connect(f"postgresql://a:a@127.0.0.1:{{PORT}}/a", timeout=5)
    await con.close()


def test_it():
    try:
        asyncio.run(_open())
    except {caught}:
        pass
"""


def test_refused_connect_fails_the_run(pytester: pytest.Pytester, stand_in: _StandIn):
    result = _inner(pytester, _SWALLOWS.format(caught="(OSError, asyncpg.PostgresError)"))

    assert stand_in.settle()[0] == 0
    assert result.ret != 0, _output(result)
    assert _ERROR in _output(result)


def test_refusal_outside_self_tests_still_fails_the_run(
    pytester: pytest.Pytester, stand_in: _StandIn
):
    """Swallowed whole, so only the session count can fail the run."""
    result = _inner(pytester, _SWALLOWS.format(caught="BaseException"))

    assert stand_in.settle()[0] == 0
    result.assert_outcomes(passed=1)
    assert result.ret != 0, _output(result)
    assert "door 17: 1 refused connection attempt(s) in this session" in _output(result)
    # the inner session counted it in its own file, never in this test's
    assert stand_in.refusals() == 0


def test_self_tests_leave_session_count_unchanged():
    chosen = "socket_connect or selector or test_child_process or test_child_with_custom"
    # S603: argv list, no shell; every argument is a constant
    # https://docs.astral.sh/ruff/rules/subprocess-without-shell-equals-true/
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
         str(Path(__file__).resolve()), "-k", chosen],
        cwd=_REPO, capture_output=True, text=True, timeout=300,
    )

    assert done.returncode == 0, done.stdout + done.stderr
    assert " passed" in done.stdout
    assert "door 17: 0 refused connection attempt(s) in this session" in done.stdout


# ── children ─────────────────────────────────────────────────────────────────


def _connect_code(port: int, host: str = "127.0.0.1") -> str:
    return f"import socket; socket.create_connection(({host!r}, {port}), timeout=5).close()"


def test_child_process_is_guarded(stand_in: _StandIn):
    from_child = _child(
        "from axon.config.runtime import load_runtime_config as load; print(load().pg_url)",
        {k: v for k, v in os.environ.items() if k != "AXON_PG_URL"},
    )
    v4 = _child(_connect_code(stand_in.port))
    v6 = _child(_connect_code(stand_in.port, "::1"))

    assert stand_in.settle()[0] == 0
    assert (v4.returncode != 0, _ERROR in v4.stderr) == (True, True), v4.stderr
    assert (v6.returncode != 0, _ERROR in v6.stderr) == (True, True), v6.stderr
    assert stand_in.refusals() == 2
    assert from_child.stdout.strip() == _UNREACHABLE, from_child.stderr


def test_child_with_custom_pythonpath_is_guarded(stand_in: _StandIn):
    """The environment shape of tests/cli/test_startup_never_decrypts.py."""
    inherited = os.environ.get("PYTHONPATH", "")
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(p for p in (str(_REPO / "src"), inherited) if p),
    }

    done = _child(_connect_code(stand_in.port), env)

    assert stand_in.settle()[0] == 0
    assert (done.returncode != 0, _ERROR in done.stderr) == (True, True), done.stderr
    assert stand_in.refusals() == 1


def test_child_env_carries_the_guard(stand_in: _StandIn):
    from tests._netguard import child_env

    done = _child(_connect_code(stand_in.port), child_env({"PATH": os.environ["PATH"]}))

    assert (stand_in.settle()[0], stand_in.refusals()) == (0, 1), done.stderr
    assert _ERROR in done.stderr


def test_guard_is_lazy():
    where = _child("import sitecustomize; print(sitecustomize.__file__)")
    # S603: argv list, no shell; every argument is a constant
    # https://docs.astral.sh/ruff/rules/subprocess-without-shell-equals-true/
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-X", "importtime", "-c", "pass"],
        capture_output=True, text=True, timeout=60,
    )
    rows = [line.split("|") for line in done.stderr.splitlines() if line.count("|") == 2]
    names = {row[2].strip() for row in rows}

    assert Path(where.stdout.strip()).parent == _GUARD, where.stdout + where.stderr
    assert done.returncode == 0, done.stderr
    assert "sitecustomize" in names
    assert not {n.split(".")[0] for n in names} & {"asyncio", "psycopg", "psycopg2", "uvloop"}
    spent = next(row[1].strip() for row in rows if row[2].strip() == "sitecustomize")
    warnings.warn(f"door 17: sitecustomize took {spent} us at child startup", stacklevel=1)


#: A driver stand-in whose original bodies count themselves before any socket call, so
#: a refusal by the audit hook alone cannot pass for a wrapped entry point.
_SYNTHETIC = '''\
import re
import socket

BODIES = []


def _open(conninfo):
    BODIES.append(conninfo)
    host, port = re.search(r"host=(\\S+) port=(\\d+)", conninfo).groups()
    socket.create_connection((host, int(port)), timeout=5).close()


class Connection:
    @classmethod
    def connect(cls, conninfo="", **kwargs):
        _open(conninfo)


class AsyncConnection:
    @classmethod
    async def connect(cls, conninfo="", **kwargs):
        _open(conninfo)


def _drive(module, port):
    def run(result):
        if hasattr(result, "send"):
            try:
                result.send(None)
            except StopIteration:
                pass

    target = f"host=127.0.0.1 port={port}"
    entries = [("connect", lambda: module.connect(target))]
    if hasattr(module, "Connection"):
        entries.append(("Connection", lambda: run(module.Connection.connect(target))))
        entries.append(("AsyncConnection", lambda: run(module.AsyncConnection.connect(target))))
    seen = {}
    for name, call in entries:
        before = len(module.BODIES)
        try:
            call()
        except BaseException as exc:
            raised = type(exc).__name__
        else:
            raised = None
        seen[name] = [raised, len(module.BODIES) - before]
    return seen
'''
_SYNTHETIC_BY_NAME = {
    "psycopg": _SYNTHETIC + "\n\nconnect = Connection.connect\n",
    "psycopg2": _SYNTHETIC + "\n\ndel Connection, AsyncConnection\n\n\n"
    "def connect(dsn=None, **kwargs):\n    _open(dsn)\n",
}

_PRELOADED = """\
import importlib.util
import json
import sys
import types
from pathlib import Path

name, source, guard, port = sys.argv[1:]
module = types.ModuleType(name)
exec(compile(Path(source).read_text(), source, "exec"), module.__dict__)
sys.modules[name] = module
if Path(guard).exists():
    spec = importlib.util.spec_from_file_location("preloaded_guard", guard)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    loaded.install()
print(json.dumps(module._drive(module, int(port))))
"""


@pytest.mark.parametrize("name", ["psycopg", "psycopg2"])
def test_preloaded_modules_are_wrapped(name: str, stand_in: _StandIn, tmp_path: Path):
    """Synthetic drivers, so the two cases need no driver and never skip."""
    source = tmp_path / "synthetic.py"
    source.write_text(_SYNTHETIC_BY_NAME[name], encoding="utf-8")
    script = tmp_path / "preloaded.py"
    script.write_text(_PRELOADED, encoding="utf-8")
    # -S: no site, so sitecustomize has not installed the guard before the driver exists
    # S603: argv list, no shell; every argument comes from this test
    # https://docs.astral.sh/ruff/rules/subprocess-without-shell-equals-true/
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-S", str(script), name, str(source),
         str(_GUARD / "sitecustomize.py"), str(stand_in.port)],
        capture_output=True, text=True, timeout=60,
    )

    assert done.returncode == 0, done.stderr
    seen = json.loads(done.stdout)
    entries = ["connect"] if name == "psycopg2" else ["connect", "Connection", "AsyncConnection"]
    assert seen == {entry: [_ERROR, 0] for entry in entries}
    assert stand_in.settle() == (0, 0)
    assert stand_in.refusals() == len(entries)


def test_both_preloaded_cases_always_run():
    """Nothing in CI else enforces that the two synthetic ids run (Ines A8-1)."""
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    case = next(
        node for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "test_preloaded_modules_are_wrapped"
    )
    [mark] = case.decorator_list
    assert ast.literal_eval(mark.args[0]) == "name"
    assert ast.literal_eval(mark.args[1]) == ["psycopg", "psycopg2"]
    used = {n.attr for n in ast.walk(case) if isinstance(n, ast.Attribute)}
    assert not used & {"skip", "skipif", "xfail", "importorskip"}
    marks = [n for n in tree.body if isinstance(n, ast.Assign) and any(
        isinstance(t, ast.Name) and t.id == "pytestmark" for t in n.targets)]
    assert marks == []


def test_wrappers_install_on_first_import(stand_in: _StandIn, tmp_path: Path):
    for name, source in _SYNTHETIC_BY_NAME.items():
        (tmp_path / f"{name}.py").write_text(source, encoding="utf-8")
    (tmp_path / "uvloop.py").write_text("", encoding="utf-8")
    code = (
        "import json, sys\n"
        "early = [n for n in ('psycopg', 'psycopg2', 'asyncio') if n in sys.modules]\n"
        "import psycopg, psycopg2\n"
        "try:\n    import uvloop\n    blocked = False\n"
        "except ImportError:\n    blocked = True\n"
        f"drive = lambda m: m._drive(m, {stand_in.port})\n"
        "print(json.dumps([early, blocked, drive(psycopg), drive(psycopg2)]))\n"
    )
    inherited = os.environ.get("PYTHONPATH", "")
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(p for p in (inherited, str(tmp_path)) if p),
    }

    done = _child(code, env)

    assert done.returncode == 0, done.stderr
    refused = [_ERROR, 0]
    assert json.loads(done.stdout) == [
        [], True,
        {"connect": refused, "Connection": refused, "AsyncConnection": refused},
        {"connect": refused},
    ]
    assert stand_in.settle() == (0, 0)
    assert stand_in.refusals() == 4


@pytest.mark.parametrize(
    "conninfo,guarded",
    [
        ("host=localhost port={p}", True),
        ("host = '127.0.0.1' port = '{p}'", True),
        ("postgresql://u:p%40@127.0.0.1:{p}/db", True),
        ("postgres://u@db.example.invalid:1,[::1]:{p}/db", True),
        ("postgresql:///db?host=127.0.0.1&port={p}", True),
        ("hostaddr=127.0.0.1 port={p}", True),
        ("host=/var/run/postgresql port={p}", True),
        ("port={p}", True),
        ("host=192.0.2.7 port={p}", False),
        ("host=localhost port=6", False),
        ("postgresql://u@127.0.0.1:6/db", False),
    ],
)
def test_libpq_targets_are_read_before_libpq(conninfo: str, guarded: bool, stand_in: _StandIn):
    from tests._netguard import libpq_target_is_guarded

    assert libpq_target_is_guarded((conninfo.format(p=stand_in.port),), {}) is guarded


def test_libpq_environment_is_read(stand_in: _StandIn, monkeypatch: pytest.MonkeyPatch):
    from tests._netguard import libpq_target_is_guarded

    monkeypatch.setenv("PGPORT", str(stand_in.port))
    assert libpq_target_is_guarded(("host=127.0.0.1",), {}) is True
    assert libpq_target_is_guarded((), {"host": "localhost"}) is True
    assert libpq_target_is_guarded((), {"host": "localhost", "port": 6}) is False


# ── containers, truncation ───────────────────────────────────────────────────


class _MappedTo:
    def __init__(self, port: int) -> None:
        self.mapped = port
        self.asked: list[object] = []

    def get_exposed_port(self, port: int) -> str:
        self.asked.append(port)
        return str(self.mapped)

    def get_connection_url(self) -> str:
        raise AssertionError("the URL was read before the port check")


def test_container_on_guarded_port_fails_setup(stand_in: _StandIn):
    from tests._netguard import check_container_port

    container = _MappedTo(stand_in.port)

    assert _attempt(lambda: check_container_port(container)) == _ERROR
    assert container.asked == [5432]
    assert stand_in.settle()[0] == 0
    assert _attempt(lambda: check_container_port(_MappedTo(6))) is None


@pytest.mark.pg
def test_every_postgres_container_start_is_checked(
    stand_in: _StandIn, monkeypatch: pytest.MonkeyPatch
):
    """The check runs inside `start`, before testcontainers connects to the port."""
    pytest.importorskip("testcontainers.postgres")
    from testcontainers.core.container import DockerContainer
    from testcontainers.postgres import PostgresContainer

    started: list[str] = []
    original = getattr(DockerContainer.start, "_axon_netguard_original", None)
    assert original is not None, "DockerContainer.start is not checked"
    monkeypatch.setattr(
        PostgresContainer, "get_exposed_port", lambda self, port: str(stand_in.port)
    )
    monkeypatch.setattr(
        PostgresContainer, "_connect", lambda self: started.append("connected")
    )
    monkeypatch.setattr(DockerContainer.start, "_axon_netguard_original", lambda self: self)
    container = PostgresContainer.__new__(PostgresContainer)

    assert _attempt(lambda: DockerContainer.start(container)) == _ERROR
    assert started == []


def test_truncate_all_refuses_guarded_port(stand_in: _StandIn):
    from tests import conftest

    dsn = f"postgresql://axon:s3cret@127.0.0.1:{stand_in.port}/axon"
    raised: list[BaseException] = []

    def call() -> None:
        try:
            asyncio.run(conftest._truncate_all(dsn))
        except BaseException as exc:  # noqa: BLE001 - read below
            raised.append(exc)

    call()

    assert stand_in.settle() == (0, 0)
    assert [type(e).__name__ for e in raised] == ["GuardedTruncateRefused"]
    assert f"127.0.0.1:{stand_in.port}" in str(raised[0])
    assert "s3cret" not in str(raised[0])


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "[::1]", "0.0.0.0"])  # noqa: S104
def test_truncate_refusal_is_independent_of_hooks(
    host: str, stand_in: _StandIn, monkeypatch: pytest.MonkeyPatch
):
    from tests import conftest

    class _NoSocket:
        def __init__(self, *_a: object, **_k: object) -> None:
            raise AssertionError("a socket was opened before the refusal")

    monkeypatch.setattr(socket, "socket", _NoSocket)
    monkeypatch.setitem(sys.modules, "asyncpg", None)
    coroutine = conftest._truncate_all(f"postgresql://axon@{host}:{stand_in.port}/axon")

    assert _attempt(lambda: coroutine.send(None)) == "GuardedTruncateRefused"


@pytest.mark.parametrize("form", ["query", "pgport"])
def test_truncate_all_refuses_a_port_given_outside_the_authority(
    form: str, stand_in: _StandIn, monkeypatch: pytest.MonkeyPatch
):
    """The `port` query parameter and PGPORT, which the URL's own port does not show."""
    from tests import conftest

    if form == "query":
        dsn = f"postgresql:///axon?host=127.0.0.1&port={stand_in.port}&password=s3cret"
    else:
        dsn = "postgresql://axon:s3cret@127.0.0.1/axon"
        monkeypatch.setenv("PGPORT", str(stand_in.port))
    raised: list[BaseException] = []

    def call() -> None:
        try:
            asyncio.run(conftest._truncate_all(dsn))
        except BaseException as exc:  # noqa: BLE001 - read below
            raised.append(exc)

    call()

    outcome = ([type(e).__name__ for e in raised], stand_in.settle(), stand_in.refusals())
    assert outcome == (["GuardedTruncateRefused"], (0, 0), 0)
    assert f"127.0.0.1:{stand_in.port}" in str(raised[0])
    assert "s3cret" not in str(raised[0])
    # refused before the driver is imported
    monkeypatch.setitem(sys.modules, "asyncpg", None)
    coroutine = conftest._truncate_all(dsn)
    assert _attempt(lambda: coroutine.send(None)) == "GuardedTruncateRefused"


# ── the session itself ───────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "target,tamper",
    [
        ("uvloop finder",
         "sys.meta_path[:] = [f for f in sys.meta_path"
         " if not getattr(f, '_axon_netguard_finder', False)]\n"),
        ("audit hook", "if hasattr(sys, '_axon_netguard'):\n    del sys._axon_netguard\n"),
    ],
)
def test_session_start_asserts_guard(pytester: pytest.Pytester, target: str, tamper: str):
    result = _inner(pytester, "def test_it():\n    pass\n", extra=tamper)

    assert result.ret != 0, _output(result)
    assert f"door 17 guard not installed: {target}" in _output(result)


def _fresh_session(tmp_path: Path, **inherited: str) -> subprocess.CompletedProcess[str]:
    (tmp_path / "conftest.py").write_text(conftest_source(), encoding="utf-8")
    (tmp_path / "test_inner.py").write_text("def test_it():\n    pass\n", encoding="utf-8")
    own = (_TEST_PORT, _COUNT_FILE, _PARENT)
    env = {k: v for k, v in os.environ.items() if k not in own}
    # S603: argv list, no shell; every argument comes from this test
    # https://docs.astral.sh/ruff/rules/subprocess-without-shell-equals-true/
    return subprocess.run(  # noqa: S603
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
        cwd=tmp_path, env={**env, **inherited}, capture_output=True, text=True, timeout=120,
    )


def _refused(name: str) -> str:
    return f"inherited {name}: only the guard's self-tests set it; unset it"


def test_inherited_test_port_fails_the_session(tmp_path: Path):
    done = _fresh_session(tmp_path, **{_TEST_PORT: "6543"})

    assert done.returncode != 0, done.stdout
    assert _refused(_TEST_PORT) in done.stderr


def test_inherited_count_file_fails_the_session(tmp_path: Path):
    done = _fresh_session(tmp_path, **{_COUNT_FILE: str(tmp_path / "x")})

    assert done.returncode != 0, done.stdout
    assert _refused(_COUNT_FILE) in done.stderr


def test_inner_sessions_may_inherit(tmp_path: Path):
    marker = tmp_path / "parent-count"
    marker.touch()
    both = {_TEST_PORT: "6543", _COUNT_FILE: str(tmp_path / "x"), _PARENT: str(marker)}

    inner = _fresh_session(tmp_path, **both)
    assert inner.returncode == 0, inner.stdout + inner.stderr

    marker.unlink()
    stale = _fresh_session(tmp_path, **both)
    assert stale.returncode != 0, stale.stdout
    assert "only the guard's self-tests set it; unset it" in stale.stderr


# ── static checks over tests/ ────────────────────────────────────────────────


def _sources() -> dict[str, ast.Module]:
    return {
        path.relative_to(_TESTS).as_posix(): ast.parse(path.read_text(encoding="utf-8"))
        for path in sorted(_TESTS.rglob("*.py"))
    }


def _published_port() -> int:
    """The port the shipped compose file publishes, so this file holds no copy of it."""
    found = re.search(r'"(\d+):5432"', (_REPO / "docker-compose.yml").read_text(encoding="utf-8"))
    assert found
    return int(found[1])


def _literals(tree: ast.Module, number: int) -> list[int]:
    """Lines with the number as an integer, or whole inside any string or bytes."""
    whole = re.compile(rf"(?<!\d){number}(?!\d)")
    lines = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant):
            continue
        value = node.value
        if isinstance(value, bytes):
            value = value.decode("latin-1")
        hit = (type(value) is int and value == number) or (
            isinstance(value, str) and whole.search(value)
        )
        if hit:
            lines.append(node.lineno)
    return lines


def test_no_literal_5433_in_tests():
    number = _published_port()
    planted = (
        f"a = {number}", f"b = 'x:{number}/y'", f"c = '{number}:1'", f"d = '{number}'",
        f"e = f'{{a}}:{number}'", f"f = b'{number}'", f"g(lambda *_: {number})",
        f"'''{number}'''",
    )
    assert [p for p in planted if not _literals(ast.parse(p), number)] == []
    assert _literals(ast.parse(f"a = '1{number}'; b = {number}1"), number) == []

    found = {
        rel: lines for rel, tree in _sources().items() if (lines := _literals(tree, number))
    }

    assert list(found) == ["_netguard/ports.py"], found
    assert len(found["_netguard/ports.py"]) == 1


_CONNECTS = {"connect", "connect_ex", "create_connection", "open_connection", "bind",
             "create_pool", "sock_connect", "start_server", "create_server"}


def _targets(tree: ast.Module, number: int) -> list[int]:
    """Lines of a connect or bind call whose argument holds the number or REAL_DB_PORT."""
    lines = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "attr", getattr(node.func, "id", ""))
        if name not in _CONNECTS:
            continue
        for arg in [*node.args, *(k.value for k in node.keywords)]:
            holder = ast.Module(body=[ast.Expr(arg)], type_ignores=[])
            named = any(
                getattr(n, "id", getattr(n, "attr", "")) == "REAL_DB_PORT"
                for n in ast.walk(arg)
            )
            if named or _literals(holder, number):
                lines.append(node.lineno)
    return lines


def _setters(tree: ast.Module, name: str) -> list[int]:
    """Lines that set an environment variable: item store, setenv, dict key, keyword."""
    aliases = {name}
    names = {
        t.id for node in tree.body if isinstance(node, ast.Assign)
        and isinstance(node.value, ast.Constant) and node.value.value == name
        for t in node.targets if isinstance(t, ast.Name)
    }

    def means(node: ast.AST | None) -> bool:
        return (isinstance(node, ast.Constant) and node.value in aliases) or (
            isinstance(node, ast.Name) and node.id in names
        )

    lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store):
            hit = means(node.slice)
        elif isinstance(node, ast.Call):
            func = getattr(node.func, "attr", "")
            hit = func in ("setenv", "putenv", "setdefault") and any(means(a) for a in node.args)
            hit = hit or any(k.arg == name for k in node.keywords)
        elif isinstance(node, ast.Dict):
            hit = any(means(k) for k in node.keys)
        else:
            continue
        if hit:
            lines.append(node.lineno)
    return lines


def test_no_test_targets_the_real_port():
    number = _published_port()
    planted = (
        f"s.connect(('127.0.0.1', {number}))", f"socket.create_connection(('x', {number}))",
        f"asyncpg.connect('postgresql://a@x:{number}/d')", f"s.bind(('', {number}))",
        f"asyncio.open_connection('x', {number})", f"psycopg.connect(port={number})",
        "s.connect(('127.0.0.1', REAL_DB_PORT))", "psycopg.connect(port=ports.REAL_DB_PORT)",
    )
    assert [p for p in planted if not _targets(ast.parse(p), number)] == []
    for source in (
        f"os.environ['{_TEST_PORT}'] = '1'", f"monkeypatch.setenv('{_TEST_PORT}', '1')",
        f"env = {{'{_TEST_PORT}': '1'}}", f"dict({_TEST_PORT}='1')",
    ):
        assert _setters(ast.parse(source), _TEST_PORT), source

    trees = _sources()
    assert {r: x for r, t in trees.items() if (x := _targets(t, number))} == {}
    assert [r for r, t in trees.items() if _setters(t, _TEST_PORT)] == ["test_no_live_database.py"]


def test_count_file_allow_list():
    setters = {rel for rel, tree in _sources().items() if _setters(tree, _COUNT_FILE)}
    allowed = {"test_no_live_database.py", "conftest.py"}

    assert "conftest.py" in setters
    assert {s for s in setters if s not in allowed and not s.startswith("_netguard/")} == set()


def _mentions(node: ast.AST, *words: str) -> bool:
    text = ast.unparse(node)
    return any(word in text for word in words)


def _inherits(node: ast.AST, tree: ast.Module, depth: int = 0) -> bool:
    """True when an environment expression starts from the inherited one or `child_env`."""
    if depth > 5:
        return False
    if isinstance(node, ast.Dict):
        unpacked = [v for k, v in zip(node.keys, node.values, strict=True) if k is None]
        return any(_inherits(v, tree, depth + 1) for v in unpacked)
    if isinstance(node, ast.DictComp):
        return _mentions(node, "os.environ")
    if isinstance(node, ast.Call):
        return _mentions(node, "os.environ", "child_env")
    if isinstance(node, ast.Attribute):
        return ast.unparse(node) == "os.environ"
    if isinstance(node, ast.Name):
        values = [
            n.value for n in ast.walk(tree)
            if isinstance(n, ast.Assign | ast.AnnAssign) and n.value is not None
            and any(
                isinstance(t, ast.Name) and t.id == node.id
                for t in (n.targets if isinstance(n, ast.Assign) else [n.target])
            )
        ]
        # a parameter, or a fixture's value: judged where its dict is written
        return all(_inherits(v, tree, depth + 1) for v in values)
    return True


def _drops(tree: ast.Module) -> list[int]:
    keeps = ("_netguard", "child_env", "PYTHONPATH", "inherited")
    lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=True):
                if isinstance(key, ast.Constant) and key.value == "PYTHONPATH":
                    if not _mentions(value, *keeps):
                        lines.append(value.lineno)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant):
                    if target.slice.value == "PYTHONPATH" and not _mentions(node.value, *keeps):
                        lines.append(node.lineno)
        elif isinstance(node, ast.Call):
            func = getattr(node.func, "attr", "")
            first = node.args[0] if node.args else None
            if func == "setenv" and isinstance(first, ast.Constant) and first.value == "PYTHONPATH":
                prepends = any(k.arg == "prepend" for k in node.keywords)
                if not prepends and not _mentions(node.args[1], *keeps):
                    lines.append(node.lineno)
            if func == "delenv" and isinstance(first, ast.Constant) and first.value in (
                "PYTHONPATH", "AXON_TEST_NETGUARD"
            ):
                lines.append(node.lineno)
            for keyword in node.keywords:
                if keyword.arg == "env" and not _inherits(keyword.value, tree):
                    lines.append(node.lineno)
    return lines


def test_no_test_drops_the_guard_path():
    bad = (
        'env["PYTHONPATH"] = "src"', 'env = {**os.environ, "PYTHONPATH": str(_SRC)}',
        'run(x, env={"PATH": os.environ["PATH"]})', 'run(x, env={})',
        'env = {"PATH": "x"}\nrun(x, env=env)', 'monkeypatch.setenv("PYTHONPATH", "src")',
        'env: dict = {"A": "b"}\nrun(x, env={**env, "C": "d"})',
        'monkeypatch.delenv("PYTHONPATH")', 'monkeypatch.delenv("AXON_TEST_NETGUARD")',
    )
    good = (
        'run(x, env={**os.environ, "A": "b"})', "run(x, env=os.environ.copy())",
        'env = {k: v for k, v in os.environ.items() if k != "A"}\nrun(x, env=env)',
        'run(x, env=child_env({"PATH": "x"}))', "run(x, env=None)",
        'env = {**os.environ, "PYTHONPATH": os.pathsep.join([s, os.environ["PYTHONPATH"]])}',
    )
    assert [b for b in bad if not _drops(ast.parse(b))] == []
    assert [g for g in good if _drops(ast.parse(g))] == []

    # this file removes the switch on purpose, in test_stand_in_port_is_test_only
    found = {
        rel: lines for rel, tree in _sources().items()
        if rel != "test_no_live_database.py" and (lines := _drops(tree))
    }
    assert found == {}


def test_postgres_files_are_marked():
    wrong = []
    for rel in _POSTGRES_FILES:
        tree = ast.parse((_TESTS / rel).read_text(encoding="utf-8"))
        marks = [
            node.lineno for node in tree.body
            if isinstance(node, ast.Assign) and _mentions(node, "pytest.mark.pg")
            and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "pytestmark"
        ]
        database = [
            node.lineno for node in ast.walk(tree)
            if (isinstance(node, ast.Import | ast.ImportFrom))
            and re.search(r"\b(asyncpg|testcontainers|axon\.store|axon\.activity)\b",
                          ast.unparse(node))
        ]
        if not marks or marks[0] > min(database):
            wrong.append(rel)

    assert wrong == []


def test_the_real_conftest_is_the_one_under_test():
    assert REAL_CONFTEST == _TESTS / "conftest.py"
