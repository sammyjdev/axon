"""I-01 S2, criteria 8-10: validity labels in recall, behind ``[recall] validity_labels`` (off).

With the flag on, superseded, expired and in-conflict decisions of the repo carry the label of
door 1 before the summary and stay listed; with it off, nothing changes.
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from axon.config.runtime import recall_validity_labels
from axon.core.decision import Decision
from axon.recall.strategy import _estimate_tokens, recall_context
from tests._validity_fake import FakeStore

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def store() -> FakeStore:
    return FakeStore()


@pytest.fixture
def flag_on(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    cfg = tmp_path / "axon.toml"
    cfg.write_text("[recall]\nvalidity_labels = true\n", encoding="utf-8")
    monkeypatch.setenv("AXON_CONFIG", str(cfg))
    return cfg


def _d(**kw: Any) -> Decision:
    base: dict[str, Any] = dict(
        id="dec-0001",
        timestamp=datetime(2026, 10, 1, tzinfo=UTC),
        agent="claude-code",
        repo="axon",
        summary="a decision",
        status="active",
    )
    base.update(kw)
    return Decision(**base)


async def _ttl_pair(store: FakeStore) -> None:
    store.add(_d(id="dec-0031", summary="cache TTL 60 s"))
    store.add(
        _d(id="dec-0042", summary="cache TTL 300 s", timestamp=datetime(2026, 11, 14, tzinfo=UTC))
    )


def _line(text: str, did: str) -> str:
    return next(ln for ln in text.splitlines() if ln.startswith(f"- {did} "))


def test_flag_is_off_by_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AXON_CONFIG", str(tmp_path / "missing.toml"))
    assert recall_validity_labels() is False
    cfg = tmp_path / "axon.toml"
    for body in ("", "[recall]\n", '[recall]\nvalidity_labels = "true"\n', "[recall]\nvalidity_labels = 1\n"):
        cfg.write_text(body, encoding="utf-8")
        monkeypatch.setenv("AXON_CONFIG", str(cfg))
        assert recall_validity_labels() is False


async def test_superseded_labelled_and_both_listed(store: FakeStore, flag_on: Path) -> None:
    await _ttl_pair(store)
    out = await recall_context("axon", store=store)
    old, new = _line(out, "dec-0031"), _line(out, "dec-0042")
    assert old.split("): ", 1)[1] == "[superseded by dec-0042 on 2026-11-14] cache TTL 60 s"
    assert new.split("): ", 1)[1] == "cache TTL 300 s"


async def test_draft_puts_the_active_in_conflict_and_hides_nothing(
    store: FakeStore, flag_on: Path
) -> None:
    await _ttl_pair(store)
    store.add(
        _d(id="dec-0057", summary="cache TTL 5 s", status="draft", timestamp=datetime(2026, 12, 6, tzinfo=UTC))
    )
    out = await recall_context("axon", store=store)
    assert "[in conflict with dec-0031, dec-0057] cache TTL 300 s" in _line(out, "dec-0042")
    assert "[in conflict with" in _line(out, "dec-0057")
    assert "[in conflict with" in _line(out, "dec-0031")


async def test_stored_superseded_status_gets_bare_label(store: FakeStore, flag_on: Path) -> None:
    store.add(_d(id="dec-0009", summary="use neo4j", status="superseded"))
    out = await recall_context("axon", store=store)
    assert _line(out, "dec-0009").endswith("): [superseded] use neo4j")


async def test_expired_is_a_label_only(store: FakeStore, flag_on: Path) -> None:
    store.add(_d(id="dec-0050", summary="freeze deploys until 2026-11-30"))
    out = await recall_context("axon", store=store)
    assert "[expired 2026-11-30] freeze deploys until 2026-11-30" in _line(out, "dec-0050")
    found = await store.find_decisions_by_repo("axon")
    assert [d.status for d in found] == ["active"]


async def test_other_repo_never_labels_this_one(store: FakeStore, flag_on: Path) -> None:
    store.add(_d(id="dec-0031", summary="cache TTL 60 s"))
    store.add(
        _d(id="dec-0042", repo="other", summary="cache TTL 300 s", timestamp=datetime(2026, 11, 14, tzinfo=UTC))
    )
    out = await recall_context("axon", store=store, symbols=[])
    assert _line(out, "dec-0031").endswith("): cache TTL 60 s")
    assert "dec-0042" not in out and "300" not in out


async def test_symbol_hit_from_another_repo_is_listed_but_never_paired(
    store: FakeStore, flag_on: Path
) -> None:
    store.add(_d(id="dec-0031", summary="cache TTL 60 s", symbols=["pkg.Cache"]))
    store.add(
        _d(
            id="dec-0042",
            repo="other",
            summary="cache TTL 300 s",
            symbols=["pkg.Cache"],
            timestamp=datetime(2026, 11, 14, tzinfo=UTC),
        )
    )
    out = await recall_context("axon", store=store, symbols=["pkg.Cache"])
    assert _line(out, "dec-0031").endswith("): cache TTL 60 s")
    assert _line(out, "dec-0042").endswith("): cache TTL 300 s")


async def test_flag_off_output_is_the_legacy_output(
    store: FakeStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _ttl_pair(store)
    store.add(_d(id="dec-0050", summary="freeze deploys until 2026-11-30"))
    monkeypatch.setenv("AXON_CONFIG", str(tmp_path / "missing.toml"))
    default = await recall_context("axon", store=store)
    off = await recall_context("axon", store=store, validity_labels=False)
    assert default == off
    assert "[superseded" not in off and "[expired" not in off and "[in conflict" not in off


async def test_labelled_render_stays_within_budget(store: FakeStore, flag_on: Path) -> None:
    for i in range(40):
        store.add(
            _d(
                id=f"dec-{100 + i:04d}",
                summary=f"retry the export worker {i % 7} times in the nightly batch number {i}",
                timestamp=datetime(2026, 1 + i % 11, 1 + i % 27, tzinfo=UTC),
            )
        )
    for budget in (60, 200, 2000):
        out = await recall_context("axon", store=store, token_budget=budget)
        assert sum(_estimate_tokens(ln) for ln in out.splitlines()) <= budget
        for ln in out.splitlines()[1:]:
            assert ln.startswith("- dec-") and " (rank " in ln and "): " in ln


@pytest.mark.pg
def test_supersession_suite_passes_with_the_flag_on(tmp_path: Path, _shared_pg: str | None) -> None:
    """Criterion 9: no decision leaves the list, so dec-115's tests hold with labels on.

    That suite needs Postgres, so this runs where the suite's Postgres runs (CI); under CI a
    skip here fails the run (conftest, `pg` marker).
    """
    if _shared_pg is None:
        pytest.skip("no Postgres container for the inner run (docker absent)")
    cfg = tmp_path / "axon.toml"
    cfg.write_text("[recall]\nvalidity_labels = true\n", encoding="utf-8")
    env = {**os.environ, "AXON_CONFIG": str(cfg)}
    run = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/recall/test_supersession.py"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, run.stdout[-2000:] + run.stderr[-2000:]


def test_known_choice_one_origin_per_agent_puts_two_agents_in_conflict() -> None:
    """F3 (review of PR #255): the origin is ``axon:<agent>``. The same fact from two agents is
    never superseded, even months apart; both are in conflict (fail-closed)."""
    from axon.recall.validity_labels import decision_labels

    old = _d(id="dec-0001", agent="claude-code", summary="cache TTL 60 s",
             timestamp=datetime(2026, 6, 1, tzinfo=UTC))
    new = _d(id="dec-0002", agent="codex", summary="cache TTL 300 s",
             timestamp=datetime(2026, 11, 1, tzinfo=UTC))
    labels = decision_labels([old, new], "axon", datetime(2026, 12, 7, tzinfo=UTC))
    assert labels == {
        "dec-0001": "[in conflict with dec-0002]",
        "dec-0002": "[in conflict with dec-0001]",
    }
