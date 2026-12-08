"""A read returns only the process's partition: zero leak, with a positive control
(Fase 3, S3 crit 20, 21, 22, 24, 25). Postgres only; runs in CI.

Each of the 12 item tables gets 5, 7 and 11 rows in `client`, `employer` and `personal`,
3 legacy rows (none of the five columns) and 2 rows of partition `other`. The legacy and
`other` rows are written like the others, then rewritten by SQL with the guard off for
that statement alone. Every row carries a marker `mk<group><nn>`; every read surface is
then called from a process of each partition, and its output may hold markers of that
partition only. A surface that returns none of its own markers fails: a surface that
returns nothing would pass a leak test for the wrong reason.
"""

from __future__ import annotations

import asyncio
import re
import warnings
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.pg

pytest.importorskip("testcontainers.postgres")
import asyncpg  # noqa: E402

from axon import provenance  # noqa: E402
from tests._store_helpers import fresh_database  # noqa: E402
from tests.partition import _rows as R  # noqa: E402
from tests.partition import _surfaces as S  # noqa: E402

PARTITIONS = {"client": 5, "employer": 7, "personal": 11}
GROUPS = {**PARTITIONS, "legacy": 3, "other": 2}
#: Where the decision ids of a group start (`dec-NNN`).
_DEC_BASE = {"client": 100, "employer": 200, "personal": 300, "legacy": 400, "other": 500}
_MARK = re.compile(r"mk(client|employer|personal|legacy|other)(\d\d)")
_T0 = datetime(2026, 1, 1, tzinfo=UTC)
PROJECT = "leak"


def tag(group: str, i: int) -> str:
    return f"mk{group}{i:02d}"


def tags(group: str) -> set[str]:
    return {tag(group, i) for i in range(GROUPS[group])}


ALL_TAGS = sorted(t for g in GROUPS for t in tags(g))


def found(output: Any) -> set[str]:
    return {m.group(0) for m in _MARK.finditer(str(output))}


@pytest.fixture
def dsn(monkeypatch, tmp_path):
    with fresh_database() as url:
        monkeypatch.setenv("AXON_PG_URL", url)
        monkeypatch.setenv("AXON_LESSONS_PG_URL", url)
        monkeypatch.delenv("AXON_HTTP_TOKEN", raising=False)
        monkeypatch.delenv("AXON_SESSION_ID", raising=False)
        yield url


def _as(monkeypatch, partition: str | None) -> None:
    if partition is None:
        monkeypatch.delenv("AXON_PARTITION", raising=False)
    else:
        monkeypatch.setenv("AXON_PARTITION", partition)
    provenance.reset_for_tests()


# -- seed ------------------------------------------------------------------------------


async def _write_group(
    group: str, *, project: str = PROJECT, count: int | None = None, dec_base: int | None = None
) -> None:
    """Every item kind of `group`, through the product's write paths: `count` rows of
    each (the group's size by default), with markers `mk<group><nn>`."""
    count = GROUPS[group] if count is None else count
    dec_base = _DEC_BASE[group] if dec_base is None else dec_base
    from axon.activity.models import ActivityEvent, ActivitySession
    from axon.core.decision import Decision
    from axon.models.lesson import LessonRecord
    from axon.store.failure_store import FailureRecord
    from axon.store.opening import open_store
    from axon.store.outcome_store import OutcomeRecord
    from axon.store.session_store import ADR, CodeChange, SessionMemory, SessionNote

    async with open_store("default") as store:
        sessions = store.sessions
        await sessions.init()
        for i in range(count):
            t, at = tag(group, i), _T0 + timedelta(minutes=dec_base + i)
            await sessions.save_decision(Decision(
                id=f"dec-{dec_base + i:03d}", timestamp=at, agent="manual",
                repo=project, files=[Path("leak.py")], symbols=["leak_symbol"],
                summary=f"leak {t}", git_hash=f"g{t}", status="active", judged=True,
                validation_score=4.0))
            # row 0 of a group: a project of its own, so `all_projects` tells them apart
            await sessions.save_adr(ADR(
                project=project if i else f"{project}-{group}", title=f"leak {t}",
                context="c", decision="d", rationale="r", created_at=at))
            await sessions.save_session(t, "codex", project)
            await sessions.save_session_memory(SessionMemory(
                project=project, summary=f"leak {t}", raw_turns=1, created_at=at))
            # and one keyed by its harness session, as the session hooks write it
            await sessions.save_session_memory(SessionMemory(
                project=project, summary=f"keyed {t}", raw_turns=2, created_at=at,
                session_id=f"h-{t}"))
            await sessions.save_note(SessionNote(project=project, body=f"leak {t}", created_at=at))
            await sessions.save_code_change(CodeChange(
                commit_hash=f"h{t}", file_path="leak.py", diff_summary=f"leak {t}",
                changed_at=at))
            await store.failures.save_failure(FailureRecord(
                project=project, operation="o", error_message=f"leak {t}",
                probable_cause=f"cause {t}", tags=["leak"], created_at=at))
            await store.outcomes.save_outcome(OutcomeRecord(
                project=project, context="ship", summary=f"leak {t}", outcome="ok",
                tags=["leak"], created_at=at))
            await store.lessons.insert(LessonRecord(
                kind="agent-error", triggers=["leak", t], mistake=f"leak {t}", tell="t",
                fix="f", source=f"src-{t}", created_at=at))
            await store.activity.upsert_session(ActivitySession(
                session_id=t, harness="codex", source_id=f"/t/{t}::{t}", project=project,
                workspace=None, status="completed", coverage="full"))
            for n, (kind, content) in enumerate((
                ("message", {"role": "user", "text": f"leak {t}"}),
                ("tool_call", {"name": "Edit", "input": {"note": f"leak {t}"}}),
            )):
                await store.activity.upsert_event(ActivityEvent(
                    event_id=f"e{n}-{t}", harness="codex", source_id=f"src-e{n}-{t}",
                    session_id=t, occurred_at=at + timedelta(seconds=n), ingested_at=at,
                    kind=kind, content=content, coverage="full", redactions=[],
                    call_id=f"c-{t}" if kind == "tool_call" else None))
            await store.activity.record_evidence_link(
                target_type="session_note", target_id=t, session_id=t, turn_id=None,
                event_id=None, relation="record-supported")
            await store.activity.add_commit_link(commit=f"c{t}", session_id=t, event_id=None)


async def _rewrite(dsn: str, sessions: dict[str, str]) -> None:
    """The `legacy` rows lose the five columns, the `other` rows get partition `other`;
    the guard is off for that statement alone, then on again, ENABLE ALWAYS."""
    con = await asyncpg.connect(dsn)
    try:
        for table in R.ITEM_TABLES:
            await con.execute(f"ALTER TABLE public.{table} DISABLE TRIGGER provenance_guard")
            try:
                await con.execute(
                    f"UPDATE public.{table} SET identity_partition = NULL,"  # noqa: S608
                    " origin_agent = NULL, origin_session = NULL, origin_commit = NULL,"
                    " source_session = NULL WHERE origin_session = $1", sessions["legacy"])
                await con.execute(
                    f"UPDATE public.{table} SET identity_partition = 'other'"  # noqa: S608
                    " WHERE origin_session = $1", sessions["other"])
            finally:
                await con.execute(
                    f"ALTER TABLE public.{table} ENABLE ALWAYS TRIGGER provenance_guard")
    finally:
        await con.close()


async def _check_seed(dsn: str) -> None:
    con = await asyncpg.connect(dsn)
    try:
        for table in R.ITEM_TABLES:
            counts = dict(await con.fetch(
                f"SELECT COALESCE(identity_partition, 'legacy'), count(*)"  # noqa: S608
                f" FROM public.{table} GROUP BY 1"))
            assert counts, table
            # one row per marker; two events (a message and a tool call), two links (a
            # note and a commit) and two memories (one keyed) per marker
            per = 2 if table in (
                "activity_events", "activity_evidence_links", "session_memory") else 1
            assert counts == {g: n * per for g, n in GROUPS.items()}, (table, counts)
    finally:
        await con.close()


def _seed(dsn: str, monkeypatch) -> None:
    sessions = {}
    for group in GROUPS:
        _as(monkeypatch, group if group in PARTITIONS else "personal")
        asyncio.run(_write_group(group))
        sessions[group] = provenance.require_scope().session
    asyncio.run(_rewrite(dsn, sessions))
    asyncio.run(_check_seed(dsn))


# -- surfaces --------------------------------------------------------------------------


@dataclass
class Outputs:
    """What each surface returned, by name; `topk` surfaces return at least one own."""

    full: dict[str, set[str]] = field(default_factory=dict)
    topk: dict[str, Any] = field(default_factory=dict)
    expect: dict[str, set[str]] = field(default_factory=dict)
    aggregates: dict[str, tuple[Any, Any]] = field(default_factory=dict)


def _own(partition: str, *, skip_first: bool = False, first_only: bool = False) -> set[str]:
    rows = sorted(tags(partition))
    if first_only:
        return {rows[0]}
    return set(rows[1:] if skip_first else rows)


async def _sql(dsn: str, sql: str, *args) -> Any:
    con = await asyncpg.connect(dsn)
    try:
        return await con.fetchval(sql, *args)
    finally:
        await con.close()


async def _repository_reads(dsn: str, partition: str, out: Outputs) -> None:
    """Every read method of the six repositories and of the session rows."""
    from axon.store.opening import open_store

    own = _own(partition)
    async with open_store("default") as store:
        s, d, a = store.session_rows, store.decisions, store.activity
        f, o, les = store.failures, store.outcomes, store.lessons

        def full(name: str, value: Any, expect: set[str] = own) -> None:
            out.full[name] = value
            out.expect[name] = expect

        full("session.get_session_memories", await s.get_session_memories(PROJECT, 100))
        full("session.get_notes", await s.get_notes(PROJECT, 100))
        full("session.get_recent_changes", await s.get_recent_changes("leak.py", 100))
        full("session.all_memories", await s.all_memories())
        full("session.all_notes", await s.all_notes())
        full("session.all_code_changes", await s.all_code_changes())
        full("session.all_sessions", await s.all_sessions())
        out.aggregates["session.duplicate_session_memories"] = (
            await s.duplicate_session_memories(), [])

        full("decision.find_decisions_by_symbol", await d.find_decisions_by_symbol("leak_symbol"))
        full("decision.find_decision_by_git_hash",
             [await d.find_decision_by_git_hash(f"g{t}") for t in ALL_TAGS])
        full("decision.find_decisions_by_git_hash",
             [await d.find_decisions_by_git_hash(f"g{t}") for t in ALL_TAGS])
        full("decision.find_decisions_by_repo", await d.find_decisions_by_repo(PROJECT, 100))
        injectable = await d.find_injectable(PROJECT)
        full("decision.find_injectable", injectable.active)
        full("decision.find_injectable(file)", (await d.find_injectable(PROJECT, "leak.py")).active)
        full("decision.all_decisions", await d.all_decisions())
        full("decision.get_adrs", await d.get_adrs(PROJECT, 100), _own(partition, skip_first=True))
        full("decision.get_adrs(own project)", await d.get_adrs(f"{PROJECT}-{partition}", 100),
             _own(partition, first_only=True))
        for other in GROUPS:
            if other != partition:
                assert await d.get_adrs(f"{PROJECT}-{other}", 100) == [], other
        n = PARTITIONS[partition]
        out.aggregates["decision.find_injectable.draft_count"] = (injectable.draft_count, 0)
        out.aggregates["decision.all_projects"] = (
            await d.all_projects(), sorted([PROJECT, f"{PROJECT}-{partition}"]))
        out.aggregates["decision.latest_decision_ts"] = (
            await d.latest_decision_ts(),
            await _sql(dsn, "SELECT max(created_at) FROM decisions"
                       " WHERE identity_partition = $1", partition))
        out.aggregates["decision.validation_stats"] = (
            await d.validation_stats(repo=PROJECT, threshold=3.5),
            {"n_total": n, "n_scored": n, "n_passed": n})
        out.aggregates["decision.validation_stats(all)"] = (
            await d.validation_stats(threshold=3.5), {"n_total": n, "n_scored": n, "n_passed": n})

        full("activity.get_evidence_links",
             [await a.get_evidence_links(target_type="session_note", target_id=t)
              for t in ALL_TAGS])
        sessions, _ = await a.list_sessions(project=PROJECT, harness=None, limit=100, cursor=None)
        full("activity.list_sessions", sessions)
        out.topk["activity.search_messages"] = await a.search_messages("leak", limit=100)
        out.expect["activity.search_messages"] = own
        full("activity.list_session_events", [await a.list_session_events(t) for t in ALL_TAGS])
        from axon.activity.models import ActivityFilters

        full("activity.search_events",
             await a.search_events("leak", filters=ActivityFilters(), limit=100, offset=0))
        full("activity.get_session", [await a.get_session(t) for t in ALL_TAGS])
        full("activity.session_ids_for_transcript",
             [await a.session_ids_for_transcript(f"/t/{t}") for t in ALL_TAGS])
        full("activity.list_session_ids", await a.list_session_ids())
        full("activity.list_tool_events", [await a.list_tool_events(t) for t in ALL_TAGS])
        full("activity.find_commit_origins",
             [await a.find_commit_origins(f"c{t}") for t in ALL_TAGS])
        full("activity.last_user_prompts",
             [await a.last_user_prompts(t, before=_T0 + timedelta(days=1), limit=10)
              for t in ALL_TAGS])
        full("activity.recent_sessions", await a.recent_sessions(PROJECT, limit=100))
        size = await a.activity_size_bytes()
        out.aggregates["activity.activity_size_bytes"] = (
            size.size_bytes,
            await _sql(dsn, "SELECT COALESCE(sum(pg_column_size(e.*)), 0) FROM activity_events e"
                       " WHERE identity_partition = $1", partition))

        full("failure.get_recent_failures", await f.get_recent_failures(PROJECT, 100))
        full("failure.find_failures_by_tag", await f.find_failures_by_tag("leak", limit=100))
        full("failure.find_failures_by_tag(project)",
             await f.find_failures_by_tag("leak", project=PROJECT, limit=100))
        full("failure.get_repeated_failures",
             await f.get_repeated_failures(PROJECT, min_occurrences=1, limit=100))
        full("outcome.get_outcomes_for_context",
             await o.get_outcomes_for_context(PROJECT, "ship", 100))
        full("outcome.find_outcomes_by_tag", await o.find_outcomes_by_tag("leak", limit=100))

        lesson_ids = await _sql_list(dsn, "SELECT id FROM lessons ORDER BY id")
        full("lessons.get", [await les.get(i) for i in lesson_ids])
        full("lessons.get_by_source", [await les.get_by_source(f"src-{t}") for t in ALL_TAGS])
        full("lessons.search", await les.search("leak", limit=100))
        full("lessons.catalog", await les.catalog())


async def _sql_list(dsn: str, sql: str) -> list:
    con = await asyncpg.connect(dsn)
    try:
        return [r[0] for r in await con.fetch(sql)]
    finally:
        await con.close()


async def _consolidation_reads(dsn: str, out: Outputs) -> None:
    from axon.consolidation import view as V

    out.full["consolidation.view"] = await V.view(dsn, PROJECT)
    out.aggregates["consolidation.drifted"] = (await V.drifted(dsn, PROJECT), [])


async def _mcp_reads(partition: str, out: Outputs, vault: Path, monkeypatch) -> None:
    from axon.mcp import server
    from axon.store.opening import close_process_store, open_process_store

    monkeypatch.setattr(server, "discover_vault", lambda **_: vault)
    await open_process_store()
    try:
        own = _own(partition)
        out.topk["mcp.get_session_memory"] = await server.get_session_memory(PROJECT)
        out.topk["mcp.get_adrs"] = await server.get_adrs(PROJECT)
        out.topk["mcp.get_adrs(ctx=work)"] = await server.get_adrs(PROJECT, ctx="work")
        out.topk["mcp.axon_search_lessons"] = await server.axon_search_lessons("leak", limit=50)
        out.topk["mcp.axon_search_conversations"] = await server.axon_search_conversations(
            "leak", limit=50)
        out.topk["mcp.axon_get_context"] = await server.axon_get_context(PROJECT, 20000)
        out.topk["mcp.axon_search"] = await server.axon_search("leak", PROJECT)
        out.aggregates["mcp.axon_validation_stats"] = (
            found(await server.axon_validation_stats(PROJECT)), set())
        out.topk["mcp.axon_session_start"] = await server.axon_session_start(repo=PROJECT)
        handoff = await server.axon_handoff("next", repo=PROJECT)
        out.topk["mcp.axon_handoff"] = handoff
        assert handoff.startswith(f"<!-- axon partition: {partition} -->\n"), handoff[:80]
        for name in list(out.topk):
            if name.startswith("mcp."):
                out.expect[name] = own
    finally:
        await close_process_store()


def _http_reads(partition: str, out: Outputs) -> None:
    from fastapi.testclient import TestClient

    from axon.http.app import app

    own = tags(partition)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        responses = {
            "http GET /api/activity/sessions": client.get(
                "/api/activity/sessions", params={"limit": 100}).text,
            # an echo of the id asked for is not a leak
            "http GET /api/activity/sessions/{session_id}/timeline": [
                _unecho(client.get(f"/api/activity/sessions/{t}/timeline").text, t, own)
                for t in ALL_TAGS],
            "http GET /api/activity/search": client.get(
                "/api/activity/search", params={"q": "leak", "limit": 100}).text,
        }
        health = client.get("/api/activity/health")
    for name, value in responses.items():
        out.full[name] = value
        out.expect[name] = own
    assert health.status_code == 200
    out.aggregates["http GET /api/activity/health"] = (found(health.text), set())


def _unecho(text: str, asked: str, own: set[str]) -> str:
    """`text` without the id that was asked for, when that id is not the process's own:
    a refusal or "not found" may name it."""
    return text if asked in own else text.replace(asked, "<asked>")


async def _context_file(repo_root: Path, partition: str, out: Outputs) -> None:
    from axon.hooks.file_bridge import update_context_file
    from axon.store.opening import open_store

    async with open_store("default") as store:
        sessions = store.sessions
        path = await update_context_file(repo_root, store=sessions)
    text = path.read_text(encoding="utf-8")
    assert text.splitlines()[0] == f"<!-- axon partition: {partition} -->"
    out.topk["context.md"] = text
    out.expect["context.md"] = _own(partition)


def _cli_reads(partition: str, out: Outputs, tmp_vault: Path, monkeypatch) -> None:
    from typer.testing import CliRunner

    from axon.__main__ import app

    own = tags(partition)
    runner = CliRunner()
    commands = {
        "cli.status": ["status", "--repo", PROJECT],
        "cli.activity search": ["activity", "search", "leak", "--limit", "100"],
        "cli.adr list": ["adr", "list", "--project", PROJECT],
    }
    for name, args in commands.items():
        result = runner.invoke(app, args)
        assert result.exit_code == 0, (name, result.output)
        out.topk[name] = result.output
        out.expect[name] = _own(partition)
    # the view prints its merged items only: none here, so the count is what tells
    view = runner.invoke(app, ["consolidate", "view", "--partition", PROJECT])
    out.aggregates["cli.consolidate view"] = (
        view.output, f"view {PROJECT}: {PARTITIONS[partition]} items (0 merged)\n")
    drifted = runner.invoke(app, ["consolidate", "drifted", "--partition", PROJECT])
    out.aggregates["cli.consolidate drifted"] = (drifted.output, f"drifted {PROJECT}: 0 act(s)\n")
    duplicates = runner.invoke(app, ["session", "duplicates"])
    assert duplicates.exit_code == 0, duplicates.output
    out.aggregates["cli.session duplicates"] = (found(duplicates.output), set())
    from axon.obsidian.discovery import clear_cache

    (tmp_vault / ".obsidian").mkdir(parents=True)
    monkeypatch.setenv("AXON_VAULT", str(tmp_vault))
    clear_cache()
    exported = runner.invoke(app, ["export", "architecture", "--repo", PROJECT])
    assert exported.exit_code == 0, exported.output
    written = Path(exported.output.split("exported architecture doc:", 1)[1].strip())
    out.full["cli.export"] = written.read_text(encoding="utf-8")
    out.expect["cli.export"] = own
    for name, args in {
        "cli.activity show": lambda t: ["activity", "show", "--session", t],
        "cli.activity export": lambda t: ["activity", "export", "--session", t],
    }.items():
        texts = []
        for group in GROUPS:
            asked = tag(group, 0)
            result = runner.invoke(app, args(asked))
            texts.append(_unecho(result.output, asked, own))
            if group == partition:
                assert result.exit_code == 0, (name, result.output)
        out.topk[name] = texts
        out.expect[name] = _own(partition)


# -- the test --------------------------------------------------------------------------


def _git_repo(root: Path) -> Path:
    import subprocess

    repo = root / PROJECT
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)  # noqa: S603, S607
    return repo


def test_a_read_returns_only_its_own_partition(dsn, monkeypatch, tmp_path):
    _seed(dsn, monkeypatch)
    repo_root = _git_repo(tmp_path)
    monkeypatch.chdir(repo_root)
    failures: list[str] = []
    reached: set[str] = set()
    checked: dict[str, int] = {}
    for partition in PARTITIONS:
        _as(monkeypatch, partition)
        out = Outputs()
        asyncio.run(_repository_reads(dsn, partition, out))
        asyncio.run(_consolidation_reads(dsn, out))
        asyncio.run(_mcp_reads(partition, out, tmp_path / f"vault-{partition}", monkeypatch))
        _http_reads(partition, out)
        asyncio.run(_context_file(repo_root, partition, out))
        _cli_reads(partition, out, tmp_path / f"cli-{partition}", monkeypatch)
        reached |= {re.sub(r"\(.*\)$", "", name)
                    for name in (*out.full, *out.topk, *out.aggregates)}
        own = tags(partition)
        checked[partition] = len(out.full) + len(out.topk) + len(out.aggregates)
        for name, value in {**out.full, **out.topk}.items():
            seen = found(value)
            # every item read here has a declared origin: none carries the mark (crit 29)
            if "[origin unknown]" in str(value):
                failures.append(f"{partition} {name}: an item with an origin is marked")
            if seen - own:
                failures.append(f"{partition} {name}: leaked {sorted(seen - own)}")
            expected = out.expect.get(name, own)
            if name in out.full:
                if seen != expected:
                    failures.append(f"{partition} {name}: own {sorted(seen)} != {sorted(expected)}")
            elif not seen & expected:
                failures.append(f"{partition} {name}: returned no own marker")
        for name, (value, expected) in out.aggregates.items():
            if found(value):
                failures.append(f"{partition} {name}: leaked {sorted(found(value))}")
            if value != expected:
                failures.append(f"{partition} {name}: {value!r} != {expected!r}")
    assert failures == []
    # every surface of the read table was called (crit 23)
    assert S.READ - reached - set(S.LEAK_VIA_REPOSITORY) == set()
    per = ", ".join(f"{p} {n}" for p, n in checked.items())
    warnings.warn(
        f"V2advResult crit22 leak: 0 markers of another partition, 0 legacy, 0 other in"
        f" {sum(checked.values())} read outputs ({per}); own markers present on each;"
        f" {len(reached)} surfaces reached", UserWarning, stacklevel=1)


# -- crit 20: no partition, no item ----------------------------------------------------


@pytest.mark.parametrize("value", [None, "Client"])
def test_a_read_without_a_known_partition_refuses(dsn, monkeypatch, tmp_path, value):
    from fastapi.testclient import TestClient
    from typer.testing import CliRunner

    from axon.__main__ import app as cli
    from axon.hooks.file_bridge import update_context_file
    from axon.http.app import app as http
    from axon.mcp import server
    from axon.store.opening import close_process_store, open_process_store, open_store

    _seed(dsn, monkeypatch)
    _as(monkeypatch, value)
    code = "partition_missing" if value is None else "partition_unknown"

    async def mcp() -> list[str]:
        await open_process_store()
        refused = []
        try:
            for call in (
                lambda: server.get_session_memory(PROJECT),
                lambda: server.get_adrs(PROJECT),
                lambda: server.axon_search_lessons("leak"),
                lambda: server.axon_search_conversations("leak"),
                lambda: server.axon_get_context(PROJECT),
                lambda: server.axon_search("leak", PROJECT),
                lambda: server.axon_validation_stats(PROJECT),
                lambda: server.axon_session_start(repo=PROJECT),
                lambda: server.axon_handoff("next", repo=PROJECT),
            ):
                with pytest.raises(provenance.ScopeRefused) as refusal:
                    await call()
                refused.append(refusal.value.code)
        finally:
            await close_process_store()
        return refused

    assert set(asyncio.run(mcp())) == {code}

    with TestClient(http, base_url="http://127.0.0.1") as client:
        for path in ("/api/activity/sessions", f"/api/activity/sessions/{tag('client', 0)}"
                     "/timeline", "/api/activity/search?q=leak", "/api/activity/health"):
            response = client.get(path)
            assert response.status_code == 503, path
            assert response.json() == {"error": code}, path

    runner = CliRunner()
    for args in (["status", "--repo", PROJECT], ["activity", "search", "leak"],
                 ["activity", "show", "--session", tag("client", 0)],
                 ["activity", "export", "--session", tag("client", 0)],
                 ["adr", "list", "--project", PROJECT], ["why", f"c{tag('client', 0)}"],
                 ["session", "duplicates"], ["consolidate", "view", "--partition", PROJECT],
                 ["consolidate", "drifted", "--partition", PROJECT]):
        result = runner.invoke(cli, args)
        assert result.exit_code == 2, (args, result.output)
        assert code in result.output, (args, result.output)
        assert not found(result.output), (args, result.output)

    repo_root = _git_repo(tmp_path)
    (repo_root / ".axon").mkdir()
    (repo_root / ".axon" / "context.md").write_text("previous\n", encoding="utf-8")

    async def context() -> None:
        async with open_store("default") as store:
            sessions = store.sessions
            with pytest.raises(provenance.ScopeRefused, match=code):
                await update_context_file(repo_root, store=sessions)

    asyncio.run(context())
    assert (repo_root / ".axon" / "context.md").read_text(encoding="utf-8") == "previous\n"
