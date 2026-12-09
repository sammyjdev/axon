"""Root-level test configuration.

Test isolation guarantee: AXON_ENGINE is redirected to a per-test
temporary directory so module-level singletons like the TraceStore in
axon/mcp/server.py and axon/hooks/git_event.py never write into the
developer's real ~/.axon data root during tests.
"""

from __future__ import annotations

import ast
import asyncio
import atexit
import hashlib
import importlib.util
import os
import shutil
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import pytest

# Door 17 (F1.1a): a variable of the guard's self-tests that reached this session from a
# shell would quietly change what is guarded or counted. An inner session of a self-test
# is told apart by its parent's count file, which exists only while the parent runs.
_PARENT_SESSION = os.environ.get("AXON_NETGUARD_PARENT_SESSION")
if not (_PARENT_SESSION and os.path.exists(_PARENT_SESSION)):
    for _name in ("AXON_NETGUARD_TEST_PORT", "AXON_NETGUARD_COUNT_FILE"):
        if _name in os.environ:
            raise pytest.UsageError(
                f"inherited {_name}: only the guard's self-tests set it; unset it"
            )

# Set before anything imports axon: the suite must never decrypt the operator's
# credential store, which would hand real provider keys to every test.
os.environ["AXON_CREDENTIALS_FILE"] = os.devnull

#: The scope every test runs with (Fase 3, criterion 10): a partition and a declared agent,
#: never the operator's. Set here for the session fixtures and the hooks a test spawns,
#: and again per test by `_test_scope`; a test that needs none unsets it on purpose.
TEST_PARTITION = "personal"
TEST_AGENT = "test-agent"
os.environ["AXON_PARTITION"] = TEST_PARTITION
os.environ["AXON_AGENT"] = TEST_AGENT
os.environ.pop("AXON_SESSION_ID", None)

# Every AXON-owned relational/vector table, truncated between tests so the
# shared Postgres container gives each test a clean slate (the isolation that
# the retired per-test SQLite files used to provide - dec-121 Phase 3).
_AXON_TABLES = (
    "nodes", "edges", "decisions", "adr", "sessions", "session_memory",
    "session_note", "code_change", "file_index", "symbol_deps",
    "failure_record", "outcome_record", "embeddings", "repo_state",
    "activity_sessions", "activity_events", "activity_cursors", "activity_evidence_links",
)


#: Deliberately unroutable: port 1 on loopback, and a database name that says
#: why if it ever surfaces in an error. Used when no test container is
#: available, so a missing docker degrades to a clear connection failure rather
#: than silently borrowing the operator's database.
_UNREACHABLE_PG_URL = "postgresql://axon:axon@127.0.0.1:1/axon_tests_have_no_database"

#: The operator's real DSN as it looked before any fixture touched it. Kept so
#: a test can assert the suite never points back at it.
_OPERATOR_PG_URL = os.environ.get("AXON_PG_URL")

# Door 17: in force before pytest imports any test module, and inherited by every child.
# No default URL reaches a database, and a connect to the live port is refused and counted.
os.environ["AXON_TEST_NETGUARD"] = "1"
os.environ.pop("AXON_PG_URL", None)
os.environ.pop("AXON_LESSONS_PG_URL", None)
_SESSION_DIR = Path(tempfile.mkdtemp(prefix="axon-netguard-"))
atexit.register(shutil.rmtree, _SESSION_DIR, ignore_errors=True)
#: One line per refused connect of this session. It exists before its path is exported.
_SESSION_COUNT = _SESSION_DIR / "refusals"
_SESSION_COUNT.touch()
os.environ["AXON_NETGUARD_COUNT_FILE"] = str(_SESSION_COUNT)
os.environ["AXON_NETGUARD_PARENT_SESSION"] = str(_SESSION_COUNT)

# By path: a nested pytest session loads this file with no `tests` package to import.
_NETGUARD_SPEC = importlib.util.spec_from_file_location(
    "axon_netguard", Path(__file__).resolve().parent / "_netguard" / "__init__.py"
)
_netguard = importlib.util.module_from_spec(_NETGUARD_SPEC)
_NETGUARD_SPEC.loader.exec_module(_netguard)
_netguard.install()
os.environ["PYTHONPATH"] = _netguard.guard_path(os.environ.get("PYTHONPATH"))

#: The operator's real vault and engine root, captured at import for the same
#: reason. The DSN guard below was written after the suite was caught writing to
#: the live database; it covers only AXON_PG_URL, so the suite went on writing
#: FILES into the operator's environment unnoticed - 120 of the 121 handoff briefs
#: in ~/vault/knowledge/handoffs/ were test output, committed and pushed hourly.
_OPERATOR_VAULT = os.environ.get("AXON_VAULT")
_OPERATOR_ENGINE = os.environ.get("AXON_ENGINE")

#: Paths THIS pytest process opened for writing, recorded by the audit hook
#: below so teardown can tell a suite write from an external writer's.
_suite_write_opens: set[str] = set()

#: Open flags that indicate write intent; OR-ed mask, tested with `&`.
_WRITE_OPEN_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
_WRITE_MODE_CHARS = frozenset("wax+")


def _safe_record_suite_path(arg: object) -> None:
    if isinstance(arg, (str, bytes, os.PathLike)):
        _suite_write_opens.add(os.path.abspath(os.fsdecode(arg)))


def _record_write_opens(event: str, args: tuple[object, ...]) -> None:
    # CPython's "open" audit event args are (path, mode_or_None, flags_int):
    # mode is None for os.open (a flags-only API) and a str like "w" for
    # builtins.open / Path.open. args[2] is always real open flags, never a
    # permission mode such as 0o666, whose O_RDWR bit would mark every read
    # as a write. Other raisers of this event exist, so stay defensive.
    # We also record removal and truncation events (os.remove, os.rename,
    # os.replace, os.truncate) so suite deletions, moves, and truncations
    # are attributed to the suite.
    try:
        if not args:
            return
        if event == "open":
            mode = args[1] if len(args) > 1 else None
            flags = args[2] if len(args) > 2 else None
            by_flags = isinstance(flags, int) and bool(flags & _WRITE_OPEN_FLAGS)
            by_mode = isinstance(mode, str) and bool(_WRITE_MODE_CHARS.intersection(mode))
            if by_flags or by_mode:
                _safe_record_suite_path(args[0])
        elif event == "os.remove":
            _safe_record_suite_path(args[0])
        elif event in ("os.rename", "os.replace"):
            _safe_record_suite_path(args[0])
            if len(args) > 1:
                _safe_record_suite_path(args[1])
        elif event == "os.truncate":
            _safe_record_suite_path(args[0])
    except Exception:  # noqa: S110 - an audit hook must never break the audited call
        pass


def _live_file_fingerprint() -> dict[str, tuple[int, int, bytes]]:
    """(path -> (size, mtime_ns, sha256)) for the operator's own files a test must never touch.

    Size, not just presence: `data/compression/stats.jsonl` is appended to rather
    than created, so a path-set comparison would miss it (issue #203).
    Mtime and sha256 catch same-size overwrites; comparing over the union of
    before and after paths catches deletions.
    """
    roots: list[Path] = []
    if _OPERATOR_VAULT:
        roots.append(
            Path(os.path.abspath(os.path.expanduser(_OPERATOR_VAULT)))
            / "knowledge"
            / "handoffs"
        )
    if _OPERATOR_ENGINE:
        data = Path(os.path.abspath(os.path.expanduser(_OPERATOR_ENGINE))) / "data"
        roots.extend([data / "compression", data / "recall", data / "trace"])
    # The checkout the suite runs in is an onboarded repo too: its `.axon/context.md`
    # is what the SessionStart hook prints, and a test that resolves the repo root
    # from the working directory rewrites it from an empty test store.
    roots.append(Path(__file__).resolve().parents[1] / ".axon")

    fingerprint: dict[str, tuple[int, int, bytes]] = {}
    for root in roots:
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            try:
                if path.is_file():
                    st = path.stat()
                    content_hash = hashlib.sha256(path.read_bytes()).digest()
                    fingerprint[str(path)] = (st.st_size, st.st_mtime_ns, content_hash)
            except OSError:
                continue
    return fingerprint


def _session_refusals() -> int:
    try:
        return len(_SESSION_COUNT.read_text(encoding="utf-8").splitlines())
    except OSError:
        return 1  # the count is gone, so nothing shows that there was no refusal


def pytest_sessionstart(session: pytest.Session) -> None:
    if not sys.platform.startswith("linux"):
        return
    state = getattr(sys, "_axon_netguard", None)
    missing = state.missing() if state is not None else ["audit hook"]
    if missing:
        raise pytest.UsageError(f"door 17 guard not installed: {', '.join(missing)}")


def pytest_sessionfinish(session: pytest.Session) -> None:
    if _session_refusals():
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    terminalreporter.write_line(
        f"door 17: {_session_refusals()} refused connection attempt(s) in this session"
    )


# Under CI a `pg` or `http` test that would skip fails instead: a missing extra or a
# missing Docker must not look like a green run.
_CI_MARKERS = {"pg", "http"}


def _in_ci() -> bool:
    return os.environ.get("CI") in ("1", "true")


def _module_markers(path: Path) -> set[str]:
    """The marker names of the file's `pytestmark`, read without importing it."""
    try:
        body = ast.parse(path.read_text(encoding="utf-8")).body
    except (OSError, SyntaxError, UnicodeDecodeError):
        return set()
    return {
        node.attr
        for statement in body
        if isinstance(statement, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "pytestmark" for t in statement.targets)
        for node in ast.walk(statement)
        if isinstance(node, ast.Attribute)
    }


def _fail_the_skip(report) -> None:
    reason = report.longrepr[2] if isinstance(report.longrepr, tuple) else report.longrepr
    report.outcome = "failed"
    report.longrepr = f"a pg or http test may not skip under CI: {reason}"


@pytest.hookimpl(hookwrapper=True)
def pytest_make_collect_report(collector: pytest.Collector):
    outcome = yield
    report = outcome.get_result()
    if report.skipped and _in_ci() and isinstance(collector, pytest.Module):
        if _module_markers(collector.path) & _CI_MARKERS:
            _fail_the_skip(report)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item):
    outcome = yield
    report = outcome.get_result()
    if report.skipped and _in_ci() and not hasattr(report, "wasxfail"):
        if any(item.get_closest_marker(name) for name in _CI_MARKERS):
            _fail_the_skip(report)


@pytest.fixture(scope="session", autouse=True)
def _the_suite_never_writes_to_the_operators_files(
    request: pytest.FixtureRequest,
):
    """Fail the run if any test created or grew a file the operator owns.

    Teardown-scoped on purpose: the point is to catch a write nobody predicted, so
    there is nothing to assert until every test has run. It names the offending
    paths rather than the test, because the write usually comes from a module-level
    singleton bound at import, not from the test that happened to trigger it.

    Only writes made by THIS process fail the run (attributed via an audit
    hook); a concurrent external writer - the operator's MCP server or git
    hooks - is reported on stderr without failing, so an agent loop running
    alongside the suite cannot turn a green run red.
    """
    sys.addaudithook(_record_write_opens)
    before = _live_file_fingerprint()
    yield
    after = _live_file_fingerprint()
    all_paths = set(before.keys()) | set(after.keys())
    touched = sorted(
        path for path in all_paths if before.get(path) != after.get(path)
    )
    ours = [p for p in touched if os.path.abspath(p) in _suite_write_opens]
    external = [p for p in touched if os.path.abspath(p) not in _suite_write_opens]
    if external:
        listed = "\n  ".join(external[:10])
        more = f"\n  ... and {len(external) - 10} more" if len(external) > 10 else ""
        note = (
            "note: these operator files were changed by an external writer, "
            f"not by the suite:\n  {listed}{more}\n"
        )
        # Session-fixture teardown runs under pytest's global capture, which
        # discards stderr on a green run; suspend it so the note reaches the
        # real stderr (no-op under -s, where nothing is captured).
        capman = request.config.pluginmanager.get_plugin("capturemanager")
        if capman is not None:
            capman.suspend_global_capture()
        try:
            print(note, file=sys.stderr, end="")
        finally:
            if capman is not None:
                capman.resume_global_capture()
    if ours:
        listed = "\n  ".join(ours[:10])
        more = f"\n  ... and {len(ours) - 10} more" if len(ours) > 10 else ""
        raise AssertionError(
            "the suite wrote into the operator's own files - isolate the fixture "
            f"that resolves these paths:\n  {listed}{more}"
        )


def _check_every_postgres_container() -> None:
    """Make every PostgresContainer check its mapped port inside `start`.

    `DbContainer.start` connects right after `DockerContainer.start`, so the check
    belongs to the latter: nothing has connected or read the URL by then.
    """
    from testcontainers.core.container import DockerContainer
    from testcontainers.postgres import PostgresContainer

    if hasattr(DockerContainer.start, "_axon_netguard_original"):
        return

    def start(self, *args, **kwargs):
        started = start._axon_netguard_original(self, *args, **kwargs)
        if isinstance(self, PostgresContainer):
            _netguard.check_container_port(self)
        return started

    start._axon_netguard_original = DockerContainer.start
    DockerContainer.start = start


@pytest.fixture(scope="session")
def _shared_pg():
    """One Postgres container for the whole test session (or None if unavailable).

    Returns the dsn; tests are isolated by the per-test TRUNCATE in
    _isolate_axon_engine. Degrades to None (no isolation override) when
    testcontainers/docker is absent, so non-Postgres environments still run.
    """
    try:
        from testcontainers.postgres import PostgresContainer

        _check_every_postgres_container()
    except Exception:
        yield None
        return
    try:
        with PostgresContainer(
            "pgvector/pgvector:pg16", username="axon", password="axon", dbname="axon"  # noqa: S106
        ) as pg:
            yield pg.get_connection_url().replace("postgresql+psycopg2://", "postgresql://")
    except Exception:
        yield None


class GuardedTruncateRefused(RuntimeError):
    """`_truncate_all` was given a database it must never empty."""


async def _truncate_all(dsn: str) -> None:
    # On its own, before any driver: it must not depend on the hooks of door 17.
    target = urlsplit(dsn)
    host, port = target.hostname or "", target.port or 5432
    found = (host, port) if _netguard.is_guarded(host, port) else None
    # The URL's own port says nothing about `?port=` or PGPORT: the libpq parser does.
    found = found or _netguard.install().guarded_libpq_target((dsn,), {})
    if found is not None:
        raise GuardedTruncateRefused(f"refusing to truncate {found[0]}:{found[1]} (door 17)")

    import asyncpg

    con = await asyncpg.connect(dsn)
    try:
        for table in _AXON_TABLES:
            try:
                await con.execute(f"TRUNCATE {table} CASCADE")
            except asyncpg.UndefinedTableError:
                pass  # created lazily on first use
    finally:
        await con.close()


@pytest.fixture(autouse=True)
def _isolate_global_git_config(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the developer's global/system git config out of temp repos (#115).

    Tests that `git init` a temp directory sit outside this repo's local
    `commit.gpgsign=false` override and inherit the global one. With signing on
    and the key unavailable, every `git commit` in the suite fails. CI never saw
    it because CI has no signing config at all.
    """
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)


@pytest.fixture(autouse=True)
def _embedder_live_probe_stays_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the ``embedder.live`` doctor check offline under the suite.

    The check does one real embed round trip, and about ten existing tests call
    ``run_all_checks()`` with no stub. None may open a socket or decrypt the
    operator's store, so the per-provider probe is replaced by one that just
    succeeds (EK-16).
    """
    try:
        from axon.doctor.checks import embedder_live
    except ImportError:
        # The module does not exist yet on this branch; keep the suite importable
        # and green until the executor creates it.
        return
    monkeypatch.setattr(embedder_live, "_probe", lambda config, timeout: None)


@pytest.fixture(autouse=True)
def _identity_declared(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """Give every test its own identity declaration (F0.4), never the developer's.

    All the places the identity can live are pointed at temp dirs, the two gate
    variables are cleared, and a valid file with both gates declared open is
    written. Returns the identity file's path; `no_identity` removes it.
    """
    config_dir = tmp_path_factory.mktemp("axon_identity")
    monkeypatch.setenv("AXON_CONFIG", str(config_dir / "axon.toml"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path_factory.mktemp("xdg_config")))
    monkeypatch.setenv("APPDATA", str(tmp_path_factory.mktemp("appdata")))
    monkeypatch.delenv("AXON_RESTRICTED_ROOT", raising=False)
    monkeypatch.delenv("AXON_WORK_PROJECTS", raising=False)
    path = config_dir / "identity.toml"
    path.write_text(
        'version = 1\nstore = "default"\ndeclared_at = "2026-01-01T00:00:00Z"\n\n'
        '[gates]\nrestricted_root = "none"\nwork_projects = []\n',
        encoding="utf-8",
    )
    return path


@pytest.fixture(autouse=True)
def _test_scope(monkeypatch: pytest.MonkeyPatch):
    """Every test writes and reads as `personal`, declared by `test-agent`, in a process
    scope read afresh: a process reads its scope once, a test is a new process."""
    monkeypatch.setenv("AXON_PARTITION", TEST_PARTITION)
    monkeypatch.setenv("AXON_AGENT", TEST_AGENT)
    monkeypatch.delenv("AXON_SESSION_ID", raising=False)
    from axon import provenance

    provenance.reset_for_tests()
    yield
    provenance.reset_for_tests()


@pytest.fixture
def no_identity(_identity_declared: Path) -> Path:
    """The same isolation with no identity file: capture must refuse."""
    _identity_declared.unlink()
    return _identity_declared


@pytest.fixture(autouse=True)
def _isolate_axon_engine(
    _shared_pg, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """Point AXON_ENGINE at a fresh tmp dir for each test.

    The module-level _TRACE_STORE singletons were captured at import time,
    so we also redirect their on-disk path via monkeypatch when the
    relevant modules are already loaded. New trace records appended after
    redirection land under tmp_path; reads of pre-existing records (none
    in a fresh test) are not a concern.
    """
    engine_dir = tmp_path_factory.mktemp("axon_engine")
    monkeypatch.setenv("AXON_ENGINE", str(engine_dir))
    # data_root() falls back to `.axon` under the working directory, which is the
    # checkout the suite runs in: the activity spool wrote .axon/.gitignore and
    # .axon/activity-pending/ there. Tests that need their own root still set it.
    monkeypatch.setenv("AXON_DATA_ROOT", str(engine_dir / "data-root"))
    # The test suite must never load a real cross-encoder; tests wanting
    # rerank set it to "1" in their body.
    monkeypatch.setenv("AXON_RERANK", "0")

    # dec-121 Phase 3: AXON is Postgres-only. Point every test at an isolated
    # shared container and wipe AXON tables before each test for per-test
    # isolation. Tests that need their own container override AXON_PG_URL.
    if _shared_pg is not None:
        monkeypatch.setenv("AXON_PG_URL", _shared_pg)
        asyncio.run(_truncate_all(_shared_pg))
    else:
        # No container: without this the operator's own AXON_PG_URL survives and
        # the suite writes into the live decision store. It did - a 2026-08-29
        # audit found rows keyed `myrepo`, `other`, `edgesrepo`, `linkrepo` and
        # `openrouter_deepseek_deepseek-v4-flash-r2` in the real database, all
        # fixture names. Point at a DSN that cannot resolve instead: tests that
        # need Postgres fail loudly, tests that do not keep running, which is
        # what the "non-Postgres environments still run" note above intends.
        monkeypatch.setenv("AXON_PG_URL", _UNREACHABLE_PG_URL)

    # A store is resolved from AXON_PG_URL on each open, but one test's process store
    # must not serve the next (F1.1a).
    if "axon.store.opening" in sys.modules:
        process = sys.modules["axon.store.opening"]._Process
        for name in ("store", "loop", "open_error"):
            monkeypatch.setattr(process, name, None)

    # Best-effort redirect of the two module-level TraceStore singletons.
    # Import lazily so this conftest doesn't force a load when a test only
    # needs unrelated subsystems.
    if "axon.mcp.server" in sys.modules:
        from axon.observability.trace_store import TraceStore as _TS

        srv = sys.modules["axon.mcp.server"]
        if hasattr(srv, "_TRACE_STORE"):
            from types import SimpleNamespace

            monkeypatch.setattr(
                srv, "_TRACE_STORE", _TS(runtime=SimpleNamespace(data_root=engine_dir / "data"))
            )

        # Same import-time binding, same fix: _COMPRESSION_TELEMETRY resolved
        # data_root when the module loaded, so the per-test AXON_ENGINE below
        # never reached it and every run appended to the operator's own
        # data/compression/stats.jsonl - the records `axon doctor` and
        # `axon gain` read, and the ones issue #168 is investigating.
        if hasattr(srv, "_COMPRESSION_TELEMETRY"):
            from types import SimpleNamespace

            from axon.observability.compression_telemetry import (
                CompressionTelemetryStore as _CTS,
            )

            monkeypatch.setattr(
                srv,
                "_COMPRESSION_TELEMETRY",
                _CTS(SimpleNamespace(data_root=engine_dir / "data")),
            )

        # Replace the whole RuntimeConfig, never mutate it: it is frozen.
        if hasattr(srv, "_RUNTIME"):
            import dataclasses as _dc

            monkeypatch.setattr(
                srv, "_RUNTIME", _dc.replace(srv._RUNTIME, pg_url=os.environ["AXON_PG_URL"])
            )
        # What `axon serve` learned from one test's environment must not decide
        # the next test's writes (F0.4b door 5).
        if hasattr(srv, "_SESSION_ROOT"):
            monkeypatch.setattr(srv, "_SESSION_ROOT", None)

    # `axon.cli.pb` binds its own `_RUNTIME` at import (pb.py:50) and builds a
    # TraceStore from it per search, so CLI tests appended to the operator's real
    # data/trace/records.jsonl. Third module with this shape, and the session
    # guard above is what turned it from invisible into a failing run.
    #
    # Replace the whole object, never mutate it: RuntimeConfig is a frozen
    # dataclass whose `data_root` is a property derived from `engine_root`, so
    # setattr on the shared instance raises and takes every test with it.
    if "axon.cli.pb" in sys.modules:
        import dataclasses

        pb = sys.modules["axon.cli.pb"]
        if hasattr(pb, "_RUNTIME"):
            monkeypatch.setattr(
                pb, "_RUNTIME", dataclasses.replace(pb._RUNTIME, engine_root=engine_dir)
            )

    if "axon.hooks.git_event" in sys.modules:
        from types import SimpleNamespace

        from axon.observability.trace_store import TraceStore as _TS

        hooks = sys.modules["axon.hooks.git_event"]
        if hasattr(hooks, "_TRACE_STORE"):
            monkeypatch.setattr(
                hooks, "_TRACE_STORE", _TS(runtime=SimpleNamespace(data_root=engine_dir / "data"))
            )

    return engine_dir
