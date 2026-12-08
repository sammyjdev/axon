"""The identity partition and the declared origin of every item (Fase 3, R7).

A process of AXON belongs to one partition, `client`, `employer` or `personal`. It is
read once, from the environment of the process, and nothing a caller passes (a tool
argument, a CLI option, an HTTP parameter) sets or changes it:

- `AXON_PARTITION`: the partition. Required, with no default.
- `AXON_AGENT`: the agent that declares itself the author. Required for a write.
- `AXON_SESSION_ID`: an external session id, optional, kept as `source_session`.

The origin is declared, not authenticated. It records who said they wrote an item and
which AXON process stored it; no rule of search, abstention, validity or consolidation
reads it, so it never makes an item look more reliable.

Every repository method calls `require_scope` (a write) or `read_partition` (a read)
before its SQL. A refusal is a `ScopeRefused` with a code; the CLI exits 2 on it.
"""

from __future__ import annotations

import contextlib
import functools
import os
import re
import uuid
from collections.abc import Awaitable, Callable, Iterator, Mapping
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any, ParamSpec, TypeVar

import click

_P = ParamSpec("_P")
_R = TypeVar("_R")

PARTITIONS = ("client", "employer", "personal")
EMPLOYER = "employer"
#: What `[origin unknown]` items are: rows written before migration 0013 and adopted.
ORIGIN_UNKNOWN = "[origin unknown]"

_AGENT = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_SESSION_MAX = 200

PARTITION_ENV = "AXON_PARTITION"
AGENT_ENV = "AXON_AGENT"
SESSION_ENV = "AXON_SESSION_ID"

#: The codes a refusal carries.
PARTITION_MISSING = "partition_missing"
PARTITION_UNKNOWN = "partition_unknown"
PARTITION_MISMATCH = "partition_mismatch"
ORIGIN_MISSING = "origin_missing"
PARTITION_CONFLICT = "partition_conflict"
LEGACY_READ_ONLY = "legacy_read_only"
#: The database guard refused to change the origin of a row (a bug: the code never does).
ORIGIN_CHANGED = "origin_changed"

#: The codes the guard of 0013 puts in HINT with SQLSTATE 42501.
GUARD_CODES = frozenset(
    {PARTITION_MISSING, ORIGIN_MISSING, PARTITION_CONFLICT, ORIGIN_CHANGED, LEGACY_READ_ONLY}
)


class ScopeRefused(click.ClickException):
    """A write or a read refused by the partition or the origin. Nothing was stored.

    Exit code 2: the root group of `axon` turns it into one stderr line and exit 2 for
    every command; the MCP server reports it as the tool's error.
    """

    exit_code = 2

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"refused ({code})" + (f": {detail}" if detail else ""))

    def format_message(self) -> str:
        return f"axon: refused ({self.code})" + (f": {self.detail}" if self.detail else "")


@dataclass(frozen=True)
class Scope:
    """What a write is stamped with."""

    partition: str
    agent: str
    #: The id of this AXON process, written once to `provenance.process_session`.
    session: str
    kind: str
    #: `AXON_SESSION_ID`, when the process was given one.
    source_session: str | None
    started_at: datetime


@dataclass(frozen=True)
class _Read:
    """The three variables as the process found them the first time it looked."""

    partition: str | None
    agent: str | None
    source_session: str | None
    session: str
    kind: str
    started_at: datetime


_state: _Read | None = None
_kind = "cli"
#: Set only while `pending drain` replays a payload: the scope the payload was spooled
#: under, already checked against this process's partition.
_replaying: ContextVar[Scope | None] = ContextVar("axon_replaying_scope", default=None)


def set_process_kind(kind: str) -> None:
    """Name the kind of process (serve, serve-http, git-hook, session-hook, importer,
    cli). Has an effect only before the scope is first read."""
    global _kind
    if _state is None:
        _kind = kind


def _read() -> _Read:
    global _state
    if _state is None:
        source = os.environ.get(SESSION_ENV)
        _state = _Read(
            partition=os.environ.get(PARTITION_ENV),
            agent=os.environ.get(AGENT_ENV),
            source_session=source.strip() if source and source.strip() else None,
            session=uuid.uuid4().hex,
            kind=_kind,
            started_at=datetime.now(UTC),
        )
    return _state


def reset_for_tests() -> None:
    """Forget what was read, so the next look reads the environment again. Tests only:
    a process reads its scope once."""
    global _state, _kind
    _state = None
    _kind = "cli"


def check_partition(value: str | None) -> str:
    """`value` as a partition, or ScopeRefused. No value is assumed or normalized."""
    if value is None or not value.strip():
        raise ScopeRefused(PARTITION_MISSING, f"{PARTITION_ENV} is not set")
    if value not in PARTITIONS:
        raise ScopeRefused(PARTITION_UNKNOWN, f"{PARTITION_ENV} must be one of {PARTITIONS}")
    return value


def check_agent(value: str | None) -> str:
    if value is None or value == "unknown" or not _AGENT.fullmatch(value):
        raise ScopeRefused(ORIGIN_MISSING, f"{AGENT_ENV} is not a declared agent name")
    return value


def _check_source(value: str | None) -> str | None:
    if value is None:
        return None
    if len(value) > _SESSION_MAX:
        raise ScopeRefused(ORIGIN_MISSING, f"{SESSION_ENV} is longer than {_SESSION_MAX}")
    return value


def read_partition() -> str:
    """The partition of this process, for a read. ScopeRefused when it has none."""
    replaying = _replaying.get()
    if replaying is not None:
        return replaying.partition
    return check_partition(_read().partition)


#: The mark of an item with no declared origin (a legacy item, adopted): every read
#: puts it before the item's text, so no surface delivers it as one with an origin.
ORIGIN_UNKNOWN = "[origin unknown]"


def marked(text: str, row: Mapping[str, Any]) -> str:
    """`text` as a read delivers it: marked when the row has no declared origin."""
    return text if row["origin_agent"] else f"{ORIGIN_UNKNOWN} {text}"


def partition_line(partition: str | None = None) -> str:
    """The first line of `.axon/context.md` and of a handoff file: the partition it holds,
    as an HTML comment so no renderer shows it."""
    return f"<!-- axon partition: {partition or read_partition()} -->\n"


def _is_work_project(project: str | None) -> bool:
    if not project:
        return False
    from axon.identity import resolve_gates

    names = resolve_gates().work_projects
    return bool(names) and project.strip().lower() in names


def check_project(partition: str, *projects: str | None) -> None:
    """A project of `work_projects` is written only in `employer` (`partition_mismatch`).
    Called after `require_identity`, with the projects the write touches."""
    if partition != EMPLOYER and any(_is_work_project(name) for name in projects):
        raise ScopeRefused(PARTITION_MISMATCH, "a work project is written only in employer")


def require_scope(*, project: str | None = None, projects: tuple[str | None, ...] = ()) -> Scope:
    """The scope a write is stamped with, or ScopeRefused before any SQL.

    `project`/`projects`: the projects the write touches, crossed with `work_projects`.
    """
    replaying = _replaying.get()
    if replaying is not None:
        scope = replaying
    else:
        state = _read()
        scope = Scope(
            partition=check_partition(state.partition),
            agent=check_agent(state.agent),
            session=state.session,
            kind=state.kind,
            source_session=_check_source(state.source_session),
            started_at=state.started_at,
        )
    check_project(scope.partition, project, *projects)
    return scope


def scope_payload(scope: Scope) -> dict[str, str | None]:
    """What a spooled payload carries, so a drain stores it with this origin."""
    return {
        "partition": scope.partition,
        "agent": scope.agent,
        "session": scope.session,
        "kind": scope.kind,
        "source_session": scope.source_session,
        "started_at": scope.started_at.isoformat(),
    }


def scope_from_payload(payload: dict) -> Scope:
    """The scope a spooled payload was written under; ScopeRefused when it has none, or
    when it is not this process's partition. Raises `origin_missing` first."""
    raw = payload.get("scope")
    if not isinstance(raw, dict):
        raise ScopeRefused(ORIGIN_MISSING, "the payload carries no partition or origin")
    try:
        agent = check_agent(raw.get("agent"))
        session = raw.get("session")
        if not isinstance(session, str) or not re.fullmatch(r"[0-9a-f]{32}", session):
            raise ScopeRefused(ORIGIN_MISSING, "the payload carries no AXON session")
        partition = check_partition(raw.get("partition"))
        started = datetime.fromisoformat(str(raw.get("started_at")))
    except (TypeError, ValueError):
        raise ScopeRefused(ORIGIN_MISSING, "the payload's origin is malformed") from None
    if partition != read_partition():
        raise ScopeRefused(PARTITION_MISMATCH, "the payload is of another partition")
    source = raw.get("source_session")
    return Scope(
        partition=partition,
        agent=agent,
        session=session,
        kind=str(raw.get("kind") or "cli"),
        source_session=_check_source(source if isinstance(source, str) and source else None),
        started_at=started,
    )


@contextlib.contextmanager
def replaying(scope: Scope) -> Iterator[None]:
    """Write as `scope` (a spooled payload's), inside `pending drain` only."""
    token = _replaying.set(scope)
    try:
        yield
    finally:
        _replaying.reset(token)


def with_source(scope: Scope, source_session: str | None) -> Scope:
    """`scope` with an external session id, when the write has one."""
    if source_session is None:
        return scope
    return replace(scope, source_session=_check_source(source_session))


def hook_source_session() -> str | None:
    """The harness session id of the running hook, if any."""
    from axon.store.session_id import current_hook_session_id

    return current_hook_session_id.get()


def stamp(
    scope: Scope, *, source_session: str | None = None, commit: str | None = None
) -> tuple[str, str, str, str | None, str | None]:
    """(identity_partition, origin_agent, origin_session, origin_commit, source_session)."""
    source = source_session or hook_source_session() or scope.source_session
    return (scope.partition, scope.agent, scope.session, commit, _check_source(source))


#: The five columns, in the order `stamp` returns them.
COLUMNS = ("identity_partition", "origin_agent", "origin_session", "origin_commit",
           "source_session")
COLUMN_LIST = ", ".join(COLUMNS)


async def register_session(con, scope: Scope) -> None:
    """Write this process's session to `provenance.process_session` of the database
    `con` reaches, once: before the first item it stamps there."""
    await con.execute(
        "INSERT INTO provenance.process_session"
        " (id, origin_agent, identity_partition, process_kind, started_at, source_session)"
        " VALUES ($1, $2, $3, $4, $5, $6) ON CONFLICT (id) DO NOTHING",
        scope.session, scope.agent, scope.partition, scope.kind, scope.started_at,
        scope.source_session,
    )


def refusal_line(code: str) -> str:
    """The one stderr line a hook prints when its capture is refused."""
    return f"axon: capture refused ({code})"


def report_hook_refusal(refusal: ScopeRefused, *, kind: str, where: str | None = None) -> None:
    """A hook refused for its scope: one stderr line, a capture warning and the refusal
    record that `axon doctor` and `axon status` show. Never raises; writes no row."""
    import sys

    print(refusal_line(refusal.code), file=sys.stderr)
    try:
        from axon.store.pending import _warnings_log, emit_capture_warning

        emit_capture_warning(_warnings_log(), kind=kind, commit_hash="", reason=refusal.code)
    except Exception:  # noqa: BLE001, S110 - the line above already told the person
        pass
    try:
        from axon.store.pending import record_spool_refusal

        record_spool_refusal(where or os.getcwd(), refusal.detail or refusal.code,
                             code=refusal.code)
    except Exception:  # noqa: BLE001, S110
        pass


def guard_code(exc: BaseException) -> str | None:
    """The code of a refusal by the database guard (SQLSTATE 42501 with a known HINT)."""
    code = getattr(exc, "hint", None)
    if getattr(exc, "sqlstate", None) == "42501" and code in GUARD_CODES:
        return code
    return None


@contextlib.contextmanager
def guarded() -> Iterator[None]:
    """A refusal of the database guard, raised as the ScopeRefused of its code."""
    try:
        yield
    except ScopeRefused:
        raise
    except Exception as exc:
        code = guard_code(exc)
        if code is None:
            raise
        raise ScopeRefused(code, "refused by the database guard") from exc


def guard_refusals(fn: Callable[_P, Awaitable[_R]]) -> Callable[_P, Awaitable[_R]]:
    """A repository write method whose guard refusals come out as ScopeRefused."""

    @functools.wraps(fn)
    async def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
        with guarded():
            return await fn(*args, **kwargs)

    return wrapper


def check_existing(row, partition: str) -> None:
    """After an insert that stored nothing on its natural key, the row already there
    (`identity_partition`, `origin_agent`): a legacy row is `legacy_read_only`, a row of
    another partition `partition_conflict`. Nothing is merged either way."""
    if row is None:
        return
    if row["origin_agent"] is None:
        raise ScopeRefused(LEGACY_READ_ONLY, "the key belongs to a legacy row")
    if row["identity_partition"] != partition:
        raise ScopeRefused(PARTITION_CONFLICT, "the key belongs to a row of another partition")
