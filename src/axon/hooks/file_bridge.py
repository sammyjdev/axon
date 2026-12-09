"""File-based context bridge — maintains ``<repo>/.axon/context.md``.

Agents without MCP (e.g. Cursor) read this file directly. It is refreshed on
git events and on session end. Writes are atomic (temp file + rename).
"""

from __future__ import annotations

import logging
import os
import subprocess
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from axon.activity.models import RecentSession
from axon.config.runtime import recall_validity_labels
from axon.context.brief_budget import BRIEF_BUDGET, pack_items
from axon.context.fence import escape_untrusted, fence
from axon.core.decision import Decision
from axon.core.repo_identity import repo_identity
from axon.provenance import partition_line, read_partition
from axon.recall.validity_labels import decision_labels
from axon.store.lessons import LessonHandle
from axon.store.protocols import ActivityRepository
from axon.store.session_store import SessionStore

if TYPE_CHECKING:
    from axon.store.opening import Store

logger = logging.getLogger(__name__)

# One line, the session that just closed. Prompts, touched files and commit subjects
# are derivable from the transcript and from git, so they are not copied in (CTX-05).
_SESSION_LIMIT = 1


def _session_pointer(session: RecentSession) -> str:
    """One stable line for the newest session. No prompt, path, or commit text."""
    last = session.last_at
    if last.tzinfo is None:
        last = last.replace(tzinfo=UTC)
    else:
        last = last.astimezone(UTC)
    mark = f" · {session.origin}" if session.origin else ""
    return (
        f"Last session: {last:%Y-%m-%d %H:%M} UTC · {session.harness} · "
        f"`{session.session_id[:8]}`{mark}"
    )


def _decision_line(decision: Decision, label: str | None = None) -> str:
    summary = " ".join(decision.summary.split())
    if label:
        summary = f"{label} {summary}"
    return f"- `{decision.id}` ({decision.status}) — {summary}"


def _lesson_line(handle: LessonHandle) -> str:
    return f"- {handle.kind}: {', '.join(handle.triggers)}"


def _header(
    repo: str,
    active: list[Decision],
    draft_count: int,
    sessions: Sequence[RecentSession] = (),
) -> str:
    """Fixed lines. The session pointer lives here so the packer cannot drop it."""
    lines = [f"# AXON context — {repo}"]
    if active:
        # The id is stable store state. A wall clock would break prompt caching (CTX-07).
        lines.append(f"Newest decision: {active[0].id}")
    else:
        lines.append("No active decisions.")
    if draft_count > 0:
        lines.append(f"{draft_count} drafts - axon adr list")
    if sessions:
        lines.append(_session_pointer(sessions[0]))
    return "\n".join(lines) + "\n"


def _brief_items(
    active: Sequence[Decision],
    lessons: Sequence[LessonHandle],
    labels: dict[str, str] | None = None,
) -> list[str]:
    labels = labels or {}
    items = [_decision_line(decision, labels.get(decision.id)) for decision in active]
    if lessons:
        # Handles only. The call is named because a list with no way to read one is inert.
        items.append("Triggers only. Call axon_search_lessons.")
        items.extend(_lesson_line(handle) for handle in lessons)
    return items


def _render(
    repo: str,
    decisions: list[Decision],
    lessons: Sequence[LessonHandle] = (),
    sessions: Sequence[RecentSession] = (),
    *,
    draft_count: int = 0,
    labels: dict[str, str] | None = None,
    first_line: str = "",
) -> str:
    """Render the fenced brief. Only ``active`` decisions are admitted (CTX-01).

    ``labels`` (I-01, flag ``[recall] validity_labels``) prefixes a decision's summary with its
    validity label; no decision is dropped for it. ``first_line`` (the partition, Fase 3)
    goes before the fence and counts in the byte budget.
    """
    active = [decision for decision in decisions if decision.status == "active"]
    fixed = escape_untrusted(_header(repo, active, draft_count, sessions))
    items = [escape_untrusted(item) for item in _brief_items(active, lessons, labels)]
    room = BRIEF_BUDGET - len((first_line + fence(fixed)).encode("utf-8"))
    packed = pack_items(items, room) if room > 0 else ""
    return first_line + fence(fixed + packed)


async def _lesson_catalog(bound: Store | None = None) -> list[LessonHandle]:
    """The catalogue, or nothing at all - never an exception.

    It comes from `bound`, the store the caller already holds, or from the process's store.

    `resolve_lessons_dsn()` raises RuntimeError when `AXON_LESSONS_PG_URL` is unset, with no
    fallback and for a good reason: silently reusing the shared DSN would put one client's
    lessons in the database every other store writes to. That refusal is right where it
    lives and fatal here. This file is what a SessionStart hook cats, so letting the
    exception out trades "no lesson catalogue" for "no context file", on every machine that
    never set the variable.

    The lessons database is also a second server, reachable independently of the session
    store, so `except Exception` and not just the RuntimeError: a context file that fails to
    write because a database the OTHER sections do not need was down is the same bad trade.
    """
    try:
        if bound is not None:
            return await bound.lessons.catalog()
        from axon.store import process_store

        return await process_store().lessons.catalog()
    except Exception as exc:  # noqa: BLE001 - the catalogue is the optional section
        logger.debug("lesson catalogue omitted: %s", exc)
        return []


async def _recent_sessions(
    repo: str, store: SessionStore, activity: ActivityRepository | None
) -> list[RecentSession]:
    if activity is None and isinstance(store, SessionStore) and store.bound_store is not None:
        activity = store.bound_store.activity
    if activity is not None:
        return await activity.recent_sessions(repo, limit=_SESSION_LIMIT)
    from axon.store import open_store

    async with open_store("default") as opened:
        return await opened.activity.recent_sessions(repo, limit=_SESSION_LIMIT)


async def update_context_file(
    repo_root: Path | str,
    *,
    store: SessionStore,
    activity: ActivityRepository | None = None,
) -> Path:
    """Write ``<repo_root>/.axon/context.md`` from the repo's recent sessions and decisions.

    Everything is read before anything is written, so a database that is down raises here
    and the previous file stays in place. The write is atomic. Returns the path written.
    """
    root = Path(repo_root)
    repo = repo_identity(root)
    partition = read_partition()  # no partition: no file, the previous one stays
    injectable = await store.find_injectable(repo)
    sessions = await _recent_sessions(repo, store, activity)
    bound = getattr(store, "bound_store", None)
    lessons = await (_lesson_catalog() if bound is None else _lesson_catalog(bound))
    labels = None
    if recall_validity_labels():
        # The pool holds the repo's drafts too: a draft never supersedes, but it puts a listed
        # active decision in conflict (I-01, criterion 4).
        pool = [*injectable.active, *await store.find_decisions_by_repo(repo, limit=200)]
        labels = decision_labels(pool, repo, datetime.now(UTC))
    content = _render(
        repo,
        injectable.active,
        lessons,
        sessions,
        draft_count=injectable.draft_count,
        labels=labels,
        first_line=partition_line(partition),
    )

    axon_dir = root / ".axon"
    axon_dir.mkdir(parents=True, exist_ok=True)
    target = axon_dir / "context.md"
    tmp = axon_dir / "context.md.tmp"
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, target)
    return target


async def refresh_context_for_cwd(cwd: Path | str) -> Path | None:
    """Regenerate the context file of the repo holding `cwd`; quiet no-op outside a repo.

    Never raises: it runs at session end, where a failure must not reach the agent.
    """
    try:
        top = subprocess.run(  # noqa: S603
            ["git", "rev-parse", "--show-toplevel"],  # noqa: S607
            cwd=cwd, capture_output=True, text=True, timeout=5, check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    from axon.store import open_store

    try:
        async with open_store("default") as opened:
            return await update_context_file(Path(top), store=opened.sessions)
    except Exception as exc:  # noqa: BLE001 - the previous file stays, the session ends
        logger.warning("context.md refresh skipped: %s", exc)
        return None
