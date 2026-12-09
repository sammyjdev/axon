"""AXON git event handlers.

Invoked by the installed git hooks as ``python -m axon.hooks.git_event <event>``
where ``<event>`` is ``commit`` or ``post-merge``. Every handler fails silently
— a hook must never block a git operation. An unknown event, including the
``push`` and ``post-checkout`` that hooks installed by older versions still
send, does nothing.

Only a commit that carries a signal is captured, and no handler calls an LLM:
``arch:`` / ``decision:`` subjects and the ``ADR-Decision:`` trailer become a
draft Decision, a ``Lesson:`` trailer becomes a lesson draft. A plain commit
touches nothing (dec-138). Under the restricted root nothing is captured: every
capture handler asks `hook_capture_allowed` first (F0.4b). A repository with a
working tree that contains the restricted root is skipped as a whole.
"""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from axon import provenance
from axon.adr.signal import Signal, SignalKind, detect, detect_lesson
from axon.core.decision import SUMMARY_MAX_LEN, Decision
from axon.core.repo_identity import repo_identity
from axon.hooks.file_bridge import update_context_file
from axon.identity import (
    Containment,
    IdentityMissingError,
    containment,
    hosting_repository_verdict,
    require_identity,
    unclear_reason,
    workspace_verdict,
)
from axon.store.privacy_skips import record_privacy_skip
from axon.store.session_store import SessionStore

# not __name__: git runs this module as `__main__`, outside the `axon` logger that
# `main` keeps off the terminal
logger = logging.getLogger(f"{__package__}.git_event")

_AGENTS = {"claude-code", "codex", "cursor", "manual"}


def _git(args: list[str], cwd: Path | None = None) -> str:
    # stderr: the hook's own reaches the terminal now, and git's is not for it
    return subprocess.check_output(  # noqa: S603
        ["git", *args],  # noqa: S607
        cwd=cwd,
        text=True,
        stderr=subprocess.DEVNULL,
    ).strip()


def _repo_root(cwd: Path | None = None) -> Path:
    return Path(_git(["rev-parse", "--show-toplevel"], cwd))


def _detect_agent() -> str:
    """The harness type a draft decision records (`Decision.agent`). The agent itself is
    the declared origin, `AXON_AGENT`, with no default: without it the hook refuses
    (`origin_missing`) before this runs."""
    agent = provenance.require_scope().agent
    return agent if agent in _AGENTS else "manual"


def _default_store() -> SessionStore:
    from axon.store import open_store

    return open_store("default").sessions


# git exports these to a hook; each is a location too. GIT_PREFIX is the folder the
# command was run in, relative to the top level, where git moves the hook's cwd.
_INHERITED_LOCATIONS = ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_PREFIX")


def _hook_verdict(cwd: Path | None) -> tuple[Containment, str]:
    where = cwd or Path.cwd()
    worst, reason = workspace_verdict(where), unclear_reason()
    for name in _INHERITED_LOCATIONS:
        value = os.environ.get(name)
        if not value or worst is Containment.IN:
            continue
        verdict = containment(value, base=where)
        if verdict is Containment.IN:
            worst = verdict
        elif verdict is Containment.UNCLEAR and worst is Containment.OUT:
            worst, reason = verdict, unclear_reason()
    if worst is not Containment.IN:
        # a repository that holds the restricted root is skipped as a whole: git
        # does not always say which folder the command was run in
        verdict = hosting_repository_verdict(
            where,
            git_dirs=[v for n in ("GIT_DIR", "GIT_COMMON_DIR") if (v := os.environ.get(n))],
            work_tree=os.environ.get("GIT_WORK_TREE"),
        )
        if verdict is Containment.IN:
            worst = verdict
        elif verdict is Containment.UNCLEAR and worst is Containment.OUT:
            worst, reason = verdict, unclear_reason()
    return worst, reason


def hook_capture_allowed(event: str, cwd: Path | None) -> bool:
    """False, after one line and one count, unless the work is shown to be outside
    the restricted tree. The first statement of every capture handler; never raises."""
    try:
        verdict, reason = _hook_verdict(cwd)
    except Exception as exc:  # unproven is restricted
        verdict, reason = Containment.UNCLEAR, type(exc).__name__
    if verdict is Containment.OUT:
        return True
    if verdict is Containment.IN:
        line, outcome = "restricted tree, skipped", "skipped"
    else:
        line, outcome = f"restricted tree check unclear, skipped ({reason})", "unclear"
    print(f"[axon] git hook: {line}", file=sys.stderr)
    record_privacy_skip(event, outcome)
    return False


async def on_commit(
    *,
    store: SessionStore | None = None,
    cwd: Path | None = None,
) -> str | None:
    """Capture the most recent commit if it carries a signal.

    Returns the decision id, or None when the commit carries no decision signal.
    """
    if not hook_capture_allowed("git_commit", cwd):
        return None
    root = _repo_root(cwd)
    message = _git(["log", "-1", "--pretty=%B"], root)
    signal = detect(message)
    lesson = detect_lesson(message)
    if signal is None and lesson is None:
        return None

    commit_hash = _git(["log", "-1", "--pretty=%H"], root)
    files = _git(["log", "-1", "--name-only", "--format=", "HEAD"], root).splitlines()
    if lesson is not None:
        _write_lesson_draft(commit_hash, lesson.title, files)
    if signal is None:
        return None

    owns_store = store is None
    store = store or _default_store()
    try:
        await store.init()
        repo = repo_identity(root)
        existing = await store.find_decision_by_git_hash(commit_hash, repo=repo)
        if existing is not None:
            current_agent = _detect_agent()
            if existing.agent != current_agent:
                existing = existing.model_copy(update={"agent": current_agent})
                await store.save_decision(existing)
            decision_id = existing.id
            logger.info(
                "idempotent skip: decision %s already captured for commit %s",
                existing.id,
                commit_hash[:8],
            )
        else:
            decision = Decision(
                id=await store.next_decision_id(),
                timestamp=datetime.now(UTC),
                agent=_detect_agent(),
                repo=repo,
                files=[Path(f) for f in files if f],
                summary=_summary(signal, _git(["log", "-1", "--pretty=%s"], root)),
                git_hash=commit_hash,
                status="draft",
            )
            decision = await store.add_decision(decision)
            decision_id = decision.id
            logger.info("captured draft decision %s from commit %s", decision_id, commit_hash[:8])
        try:
            await update_context_file(root, store=store)
        except Exception as exc:  # the .md mirror is a convenience, never fatal
            logger.warning("context.md update skipped: %s", exc)
        return decision_id
    finally:
        if owns_store:
            await store.close()


def _summary(signal: Signal, subject: str) -> str:
    """An ADR-Decision: trailer names the decision; a prefixed subject is the decision."""
    text = signal.title if signal.kind is SignalKind.TRAILER else subject
    return text[:SUMMARY_MAX_LEN]


def _write_lesson_draft(commit_hash: str, title: str, files: list[str]) -> None:
    """Queue a lesson draft for a human to flesh out; never overwrite an edited one."""
    try:
        from axon.adr.lesson_pool import LessonDraftRecord, _draft_dir, write_draft

        if (_draft_dir() / f"{commit_hash}.md").exists():
            return
        write_draft(
            LessonDraftRecord(commit_hash=commit_hash, title=title, context="\n".join(files))
        )
        logger.info("captured lesson draft: %s", title)
    except Exception as exc:  # best-effort; never block git
        logger.warning("lesson capture skipped: %s", exc)


_PULL_SCAN_CAP = 50  # ponytail: bounds pathological pulls; raise if a legit sync exceeds it


async def _scan_pulled_range(
    *, store: SessionStore | None = None, cwd: Path | None = None
) -> None:
    """Capture the signal commits of the just-pulled range (cloud-arm bridge).

    Only commits carrying a signal are captured, the same as on_commit - a
    pull may contain dozens of mechanical commits and capturing them all
    would be noise.
    """
    if not hook_capture_allowed("git_post_merge", cwd):
        return
    root = _repo_root(cwd)
    repo = repo_identity(root)
    try:
        hashes = _git(["rev-list", "--reverse", "ORIG_HEAD..HEAD"], root).splitlines()
    except Exception:
        return  # no ORIG_HEAD (fresh clone / first merge) - nothing pulled
    # Keep the NEWEST cap-window (chronological order preserved): on a
    # pathological pull the recent signal commits matter more than the tail.
    hashes = [h for h in hashes if h][-_PULL_SCAN_CAP:]
    if not hashes:
        return

    owns_store = store is None
    store = store or _default_store()
    try:
        await store.init()
        for commit_hash in hashes:
            message = _git(["log", "-1", commit_hash, "--pretty=%B"], root)
            signal = detect(message)
            lesson = detect_lesson(message)
            if signal is None and lesson is None:
                continue
            files = _git(
                ["log", "-1", commit_hash, "--name-only", "--format="], root
            ).splitlines()
            if lesson is not None:
                _write_lesson_draft(commit_hash, lesson.title, files)
            if signal is None:
                continue
            existing = await store.find_decision_by_git_hash(
                commit_hash, repo=repo
            )
            if existing is not None:
                continue
            subject = _git(["log", "-1", commit_hash, "--pretty=%s"], root)
            decision = Decision(
                id=await store.next_decision_id(),
                timestamp=datetime.now(UTC),
                agent="remote",
                repo=repo,
                files=[Path(f) for f in files if f],
                summary=_summary(signal, subject),
                git_hash=commit_hash,
                status="draft",
            )
            await store.add_decision(decision)
    finally:
        if owns_store:
            await store.close()


async def on_post_merge(
    *, store: SessionStore | None = None, cwd: Path | None = None
) -> None:
    """post-merge: capture the signal commits a pull brought in."""
    try:
        await _scan_pulled_range(store=store, cwd=cwd)
    except Exception as exc:  # never block git
        logger.warning("pulled-range scan failed: %s", exc)


_HANDLERS = {
    "commit": on_commit,
    "post-merge": on_post_merge,
}


def _refused() -> bool:
    """True after reporting that this machine may not capture. The partition, from the
    hook's own block, and the declared origin come first (Fase 3)."""
    try:
        where: Path | None = _repo_root()
    except Exception:  # not in a repository: the record takes the cwd
        where = None
    try:
        provenance.require_scope()
    except provenance.ScopeRefused as refusal:
        provenance.report_hook_refusal(
            refusal, kind="git_hook", where=None if where is None else str(where)
        )
        return True
    try:
        require_identity(where=where)
    except IdentityMissingError as exc:
        print(f"[axon] {exc}", file=sys.stderr)
        return True
    return False


def main(argv: list[str] | None = None) -> int:
    """Dispatch a git event. Always returns 0 — a hook must never block git."""
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] not in _HANDLERS:
        return 0
    event = argv[0]
    provenance.set_process_kind("git-hook")
    if _refused():
        return 0
    # the hook's stderr is shown: only AXON's own lines may reach it, no log record
    axon_logger = logging.getLogger("axon")
    if not any(isinstance(h, logging.NullHandler) for h in axon_logger.handlers):
        axon_logger.addHandler(logging.NullHandler())
    try:
        asyncio.run(_HANDLERS[event]())
    except provenance.ScopeRefused as refusal:  # e.g. a work project outside employer
        provenance.report_hook_refusal(refusal, kind="git_hook")
    except Exception as exc:  # top-level guard — never block git
        logger.warning("git event %s failed: %s", event, exc)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
