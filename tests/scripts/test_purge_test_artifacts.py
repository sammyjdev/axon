# tests/scripts/test_purge_test_artifacts.py
"""Tests for scripts/purge_test_artifacts.py.

Verifies:
- Dry run by default lists matching rows and briefs, changing nothing.
- Refuses --apply without explicit scope flags (exit 2).
- Rejects mutually exclusive scope flags (exit 2).
- With --apply and scope, purges matching fixture rows and test briefs.
- Preserves real briefs carrying notes or real note-less briefs not citing fixtures.
- Preserves decisions whose summaries extend fixture summaries rather than equal them.
- Safety notice is printed on dry run.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

pytestmark = pytest.mark.pg

from axon.core.decision import Decision
from axon.store.session_store import SessionStore
from scripts.purge_test_artifacts import (
    FIXTURE_SUMMARIES,
    inspect_decisions,
    is_test_brief,
    main,
    matching_summaries_in_brief,
    purge_decisions,
    run,
)


def _get_test_pg_url() -> str:
    import os

    env = os.environ.get("AXON_PG_URL")
    if env:
        return env
    from axon.config.runtime import load_runtime_config

    return load_runtime_config().pg_url


def _create_vault(root: Path) -> Path:
    vault = root / "vault"
    (vault / ".obsidian").mkdir(parents=True)
    (vault / "knowledge" / "handoffs").mkdir(parents=True)
    return vault


async def _seed_decisions(summaries: list[str]) -> None:
    store = SessionStore()
    await store.init()
    try:
        for idx, summary in enumerate(summaries, 1):
            decision = Decision(
                id=f"dec-{idx:03d}",
                timestamp=datetime.now(UTC),
                agent="codex",
                repo="axon",
                summary=summary,
            )
            await store.save_decision(decision)
    finally:
        await store.close()


def _brief_with_fixture_no_notes(summary: str) -> str:
    return (
        "# AXON handoff -> codex\n"
        "repo: axon\n"
        "date: 2026-08-29T17:35:12.442346+00:00\n\n"
        "## Recalled context\n"
        "## AXON recall - axon\n"
        f"- dec-001 (rank 0.40): {summary}\n\n"
        "Continue via the AXON MCP server or by reading .axon/context.md.\n"
    )


def _brief_with_notes(summary: str, notes: str) -> str:
    return (
        "# AXON handoff -> codex\n"
        "repo: axon\n"
        "date: 2026-08-29T17:35:12.442346+00:00\n\n"
        "## From this session\n"
        f"{notes}\n\n"
        "## Recalled context\n"
        f"- dec-001: {summary}\n\n"
        "Continue via the AXON MCP server or by reading .axon/context.md.\n"
    )


def _brief_real_noteless(summary: str) -> str:
    return (
        "# AXON handoff -> codex\n"
        "repo: axon\n"
        "date: 2026-08-29T17:35:12.442346+00:00\n\n"
        "## Recalled context\n"
        f"- dec-099: {summary}\n\n"
        "Continue via the AXON MCP server or by reading .axon/context.md.\n"
    )


def test_is_test_brief_conjunctive_logic():
    # Absent notes and contains fixture summary -> test brief
    assert is_test_brief(_brief_with_fixture_no_notes("a decision")) is True
    assert is_test_brief(_brief_with_fixture_no_notes("drop neo4j backend")) is True

    # Has notes section -> preserved even if fixture summary mentioned
    assert is_test_brief(_brief_with_notes("a decision", "caller notes")) is False

    # No notes, but no fixture summary cited -> preserved
    assert is_test_brief(_brief_real_noteless("adopt postgres backend")) is False


async def test_no_flags_lists_and_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    vault = _create_vault(tmp_path)
    handoffs = vault / "knowledge" / "handoffs"
    monkeypatch.setenv("AXON_VAULT", str(vault))

    # Seed Postgres with fixture summaries and a real decision
    await _seed_decisions(list(FIXTURE_SUMMARIES) + ["genuine architectural decision"])

    # Seed vault with test briefs and a real brief with notes
    test_brief_file = handoffs / "2026-08-29-axon-codex-173512.md"
    test_brief_content = _brief_with_fixture_no_notes("a decision")
    test_brief_file.write_text(test_brief_content, encoding="utf-8")

    real_brief_file = handoffs / "2026-08-29-axon-codex-180000.md"
    real_brief_content = _brief_with_notes("a decision", "working on indexer")
    real_brief_file.write_text(real_brief_content, encoding="utf-8")

    test_bytes_before = test_brief_file.read_bytes()
    real_bytes_before = real_brief_file.read_bytes()

    exit_code = await run([])
    assert exit_code == 0

    out, err = capsys.readouterr()
    assert "Notice: matching decisions by exact summary" in out
    assert "would delete decision dec-001 (axon): a decision" in out
    assert "would delete brief 2026-08-29-axon-codex-173512.md" in out
    assert "would purge 5 decision(s) and 1 brief(s)" in out

    # Assert decision rows in Postgres are untouched
    store = SessionStore()
    await store.init()
    try:
        all_decs = await store.all_decisions()
        assert len(all_decs) == 6
    finally:
        await store.close()

    # Assert brief files are byte-identical
    assert test_brief_file.exists()
    assert test_brief_file.read_bytes() == test_bytes_before
    assert real_brief_file.exists()
    assert real_brief_file.read_bytes() == real_bytes_before


async def test_apply_without_scope_flag_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    vault = _create_vault(tmp_path)
    handoffs = vault / "knowledge" / "handoffs"
    monkeypatch.setenv("AXON_VAULT", str(vault))

    await _seed_decisions(["a decision"])
    brief = handoffs / "test-brief.md"
    brief.write_text(_brief_with_fixture_no_notes("a decision"), encoding="utf-8")
    brief_bytes = brief.read_bytes()

    exit_code = await run(["--apply"])
    assert exit_code == 2

    out, err = capsys.readouterr()
    assert "Refusing to purge: pass --decisions, --briefs, or --all with --apply." in err

    # Nothing changed
    store = SessionStore()
    await store.init()
    try:
        all_decs = await store.all_decisions()
        assert len(all_decs) == 1
    finally:
        await store.close()

    assert brief.exists()
    assert brief.read_bytes() == brief_bytes


def test_mutually_exclusive_scope_flags_rejected(capsys: pytest.CaptureFixture[str]):
    exit_code = main(["--apply", "--all", "--decisions"])
    assert exit_code == 2
    out, err = capsys.readouterr()
    assert "--all and --decisions/--briefs are mutually exclusive" in err


async def test_apply_with_scope_deletes_fixtures_and_leaves_real(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    vault = _create_vault(tmp_path)
    handoffs = vault / "knowledge" / "handoffs"
    monkeypatch.setenv("AXON_VAULT", str(vault))

    # Seed 5 fixture summaries and 1 real decision
    await _seed_decisions(list(FIXTURE_SUMMARIES) + ["genuine architectural decision"])

    # Seed 2 test briefs citing fixture summaries (no caller notes)
    test_brief_1 = handoffs / "brief-1.md"
    test_brief_1.write_text(_brief_with_fixture_no_notes("a decision"), encoding="utf-8")
    test_brief_2 = handoffs / "brief-2.md"
    test_brief_2.write_text(_brief_with_fixture_no_notes("add redis cache"), encoding="utf-8")

    # Seed 1 real brief with caller notes
    real_brief = handoffs / "brief-real.md"
    real_brief.write_text(
        _brief_with_notes("a decision", "notes from this session"),
        encoding="utf-8",
    )

    exit_code = await run(["--apply", "--all"])
    assert exit_code == 0

    out, err = capsys.readouterr()
    assert "deleted decision dec-001 (axon): a decision" in out
    assert "deleted brief brief-1.md" in out
    assert "deleted brief brief-2.md" in out
    assert "purged 5 decision(s) and 2 brief(s)" in out

    # Assert Postgres: 0 matching fixture rows remain, 1 real decision survives
    store = SessionStore()
    await store.init()
    try:
        all_decs = await store.all_decisions()
        assert len(all_decs) == 1
        assert all_decs[0].summary == "genuine architectural decision"
    finally:
        await store.close()

    # Assert vault: matching test briefs deleted, remaining brief has caller notes
    assert not test_brief_1.exists()
    assert not test_brief_2.exists()
    assert real_brief.exists()
    assert "## From this session" in real_brief.read_text(encoding="utf-8")


async def test_real_noteless_brief_without_fixture_summary_survives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    vault = _create_vault(tmp_path)
    handoffs = vault / "knowledge" / "handoffs"
    monkeypatch.setenv("AXON_VAULT", str(vault))

    # Real brief without caller notes, but citing a non-fixture summary
    real_noteless = handoffs / "brief-real-noteless.md"
    content = _brief_real_noteless("use postgres unified storage backend")
    real_noteless.write_text(content, encoding="utf-8")
    expected_bytes = real_noteless.read_bytes()

    # Test brief without caller notes citing a fixture summary
    test_brief = handoffs / "brief-test.md"
    test_brief.write_text(
        _brief_with_fixture_no_notes("drop neo4j backend"),
        encoding="utf-8",
    )

    exit_code = await run(["--apply", "--briefs"])
    assert exit_code == 0

    out, err = capsys.readouterr()
    assert "deleted brief brief-test.md" in out
    assert "purged 1 brief(s)" in out

    # Real note-less brief must survive byte-identical
    assert real_noteless.exists()
    assert real_noteless.read_bytes() == expected_bytes
    assert not test_brief.exists()


async def test_scoped_decisions_only_does_not_purge_briefs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    vault = _create_vault(tmp_path)
    handoffs = vault / "knowledge" / "handoffs"
    monkeypatch.setenv("AXON_VAULT", str(vault))

    await _seed_decisions(["a decision"])
    test_brief = handoffs / "brief-test.md"
    test_brief.write_text(_brief_with_fixture_no_notes("a decision"), encoding="utf-8")

    exit_code = await run(["--apply", "--decisions"])
    assert exit_code == 0

    # Decision was purged, brief was NOT purged
    store = SessionStore()
    await store.init()
    try:
        all_decs = await store.all_decisions()
        assert len(all_decs) == 0
    finally:
        await store.close()

    assert test_brief.exists()


async def test_exact_match_preserves_extended_fixture_summaries():
    extended = [
        "a decision about the chunker",
        "revisiting a decision",
        "add redis cache to the query path",
    ]
    await _seed_decisions(list(FIXTURE_SUMMARIES) + extended)

    exit_code = await run(["--apply", "--decisions"])
    assert exit_code == 0

    store = SessionStore()
    await store.init()
    try:
        all_decs = await store.all_decisions()
        remaining_summaries = {d.summary for d in all_decs}
        assert remaining_summaries == set(extended)
        for fixture in FIXTURE_SUMMARIES:
            assert fixture not in remaining_summaries
    finally:
        await store.close()


async def test_credentials_redacted_on_connection_failure(
    capsys: pytest.CaptureFixture[str],
) -> None:
    secret = "secret_db_password_xyz987"  # noqa: S105
    bad_pg_url = f"postgresql://axon_admin:{secret}@127.0.0.1:1/axon_test"

    with pytest.raises(ConnectionError) as exc_info:
        await inspect_decisions(bad_pg_url)
    msg = str(exc_info.value)
    assert secret not in msg
    assert "127.0.0.1" in msg

    with pytest.raises(ConnectionError) as exc_info_purge:
        await purge_decisions(bad_pg_url)
    msg_purge = str(exc_info_purge.value)
    assert secret not in msg_purge
    assert "127.0.0.1" in msg_purge

    exit_code = await run(["--pg-url", bad_pg_url, "--decisions"])
    assert exit_code == 1
    _, err = capsys.readouterr()
    assert secret not in err
    assert "127.0.0.1" in err


async def test_purge_refuses_symlinked_handoffs_directory(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    outside_dir = tmp_path / "outside_handoffs"
    outside_dir.mkdir(parents=True)
    outside_brief = outside_dir / "brief-external.md"
    outside_brief.write_text(_brief_with_fixture_no_notes("a decision"), encoding="utf-8")

    vault = tmp_path / "vault"
    (vault / ".obsidian").mkdir(parents=True)
    (vault / "knowledge").mkdir(parents=True)
    handoffs_symlink = vault / "knowledge" / "handoffs"
    handoffs_symlink.symlink_to(outside_dir, target_is_directory=True)

    exit_code = await run(["--apply", "--briefs", "--vault", str(vault)])
    assert exit_code == 1

    _, err = capsys.readouterr()
    assert "Refusing to purge: handoffs directory is a symlink or outside vault" in err
    assert outside_brief.exists()
    assert outside_brief.read_text(encoding="utf-8") == _brief_with_fixture_no_notes("a decision")


async def test_purge_ignores_symlinked_file_inside_real_handoffs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    vault = _create_vault(tmp_path)
    handoffs = vault / "knowledge" / "handoffs"

    outside_dir = tmp_path / "outside_target"
    outside_dir.mkdir(parents=True)
    outside_brief = outside_dir / "brief-outside.md"
    outside_content = _brief_with_fixture_no_notes("add redis cache")
    outside_brief.write_text(outside_content, encoding="utf-8")

    # Symlinked file inside real handoffs pointing to outside file
    symlink_in_handoffs = handoffs / "symlinked-brief.md"
    symlink_in_handoffs.symlink_to(outside_brief)

    # Genuine test brief that SHOULD be purged
    real_test_brief = handoffs / "normal-brief.md"
    real_test_brief.write_text(_brief_with_fixture_no_notes("a decision"), encoding="utf-8")

    exit_code = await run(["--apply", "--briefs", "--vault", str(vault)])
    assert exit_code == 0

    out, _ = capsys.readouterr()
    assert "deleted brief normal-brief.md" in out
    assert not real_test_brief.exists()

    # The symlinked file and the outside target must survive untouched
    assert outside_brief.exists()
    assert outside_brief.read_text(encoding="utf-8") == outside_content
    assert symlink_in_handoffs.is_symlink()




async def test_a_brief_that_cannot_be_deleted_is_not_reported_as_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    """The printed output is the operator's only receipt for a destructive run (#205)."""
    vault = _create_vault(tmp_path)
    handoffs = vault / "knowledge" / "handoffs"
    monkeypatch.setenv("AXON_VAULT", str(vault))

    stuck = handoffs / "brief-stuck.md"
    stuck.write_text(_brief_with_fixture_no_notes("drop neo4j backend"), encoding="utf-8")
    gone = handoffs / "brief-gone.md"
    gone.write_text(_brief_with_fixture_no_notes("a decision"), encoding="utf-8")

    real_unlink = Path.unlink

    def failing_unlink(self: Path, *args: object, **kwargs: object) -> None:
        if self.name == "brief-stuck.md":
            raise OSError(13, "Permission denied")
        return real_unlink(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "unlink", failing_unlink)

    exit_code = await run(["--apply", "--briefs"])

    out, _ = capsys.readouterr()
    assert "deleted brief brief-gone.md" in out
    assert "deleted brief brief-stuck.md" not in out
    assert "brief-stuck.md" in out, "a file that survived must still be named in the receipt"
    assert "purged 1 brief(s)" in out
    assert exit_code == 1, "a destructive run that did not fully apply must not exit 0"
    assert stuck.exists()
    assert not gone.exists()


def test_a_real_brief_that_merely_mentions_a_fixture_phrase_in_prose_survives():
    """`a decision` is an ordinary English phrase, not a marker.

    The selector matched it anywhere in the file, so a real note-less handoff whose
    prose contained the words was deleted. Raised as P1 by the cross-review and by a
    second-family review after it. The fixture briefs cite summaries in one structural
    place - a recalled-decision line - and that is what the selector must require.
    """
    prose = (
        "# AXON handoff -> next-session\n"
        "repo: sage\n\n"
        "## Recalled context\n"
        "We need a decision before deploy, and add redis cache is off the table.\n"
    )
    assert not is_test_brief(prose), "a real brief was selected on prose alone"
    assert matching_summaries_in_brief(prose) == []


def test_a_fixture_brief_citing_a_recalled_decision_is_still_selected():
    """The control: the shape the test suite actually wrote must keep matching."""
    fixture = (
        "# AXON handoff -> codex\n"
        "repo: axon\n\n"
        "## Recalled context\n"
        "## AXON recall - axon\n"
        "- dec-001 (rank 0.40): a decision\n"
    )
    assert is_test_brief(fixture)
    assert matching_summaries_in_brief(fixture) == ["a decision"]


async def test_a_dsn_with_no_axon_tables_is_an_error_not_a_clean_bill(
    capsys: pytest.CaptureFixture[str],
):
    """`except UndefinedTableError: return []` turned a wrong DSN into "purged 0", exit 0.

    An operator pointing a destructive script at the wrong database is told the store
    is already clean. The table's absence is the one thing that proves nothing was
    checked.
    """
    import asyncpg

    admin_dsn = _get_test_pg_url()
    con = await asyncpg.connect(admin_dsn)
    try:
        await con.execute("DROP DATABASE IF EXISTS axon_empty_probe")
        await con.execute("CREATE DATABASE axon_empty_probe")
    finally:
        await con.close()
    empty_dsn = admin_dsn.rsplit("/", 1)[0] + "/axon_empty_probe"

    try:
        exit_code = await run(["--decisions", "--pg-url", empty_dsn])
        out, err = capsys.readouterr()
        assert exit_code != 0, f"a database with no AXON tables reported success:\n{out}"
        assert "purged 0 decision(s)" not in out, out
    finally:
        con = await asyncpg.connect(admin_dsn)
        try:
            await con.execute("DROP DATABASE IF EXISTS axon_empty_probe")
        finally:
            await con.close()
