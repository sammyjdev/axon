"""The process scope: read once from the environment, never assumed (Fase 3, S1 crit 3, 5)."""

from __future__ import annotations

import re

import pytest

from axon import provenance
from axon.provenance import ScopeRefused


def _refused(code: str):
    return pytest.raises(ScopeRefused, match=re.escape(f"({code})"))


@pytest.mark.parametrize("partition", ["client", "employer", "personal"])
def test_each_partition_is_read(monkeypatch, partition):
    monkeypatch.setenv("AXON_PARTITION", partition)
    provenance.reset_for_tests()

    scope = provenance.require_scope()

    assert scope.partition == partition
    assert provenance.read_partition() == partition
    assert scope.agent == "test-agent"


@pytest.mark.parametrize("value", [None, "", "   "])
def test_no_partition_is_partition_missing(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("AXON_PARTITION")
    else:
        monkeypatch.setenv("AXON_PARTITION", value)
    provenance.reset_for_tests()

    with _refused("partition_missing") as raised:
        provenance.require_scope()
    assert raised.value.code == "partition_missing"
    with _refused("partition_missing"):
        provenance.read_partition()


@pytest.mark.parametrize("value", ["Client", "cliente", "work", "PERSONAL", " personal"])
def test_other_values_are_partition_unknown(monkeypatch, value):
    monkeypatch.setenv("AXON_PARTITION", value)
    provenance.reset_for_tests()

    with _refused("partition_unknown"):
        provenance.require_scope()


@pytest.mark.parametrize(
    "value", [None, "", "unknown", "Codex", "-codex", "has space", "a" * 65, "ação"]
)
def test_an_undeclared_agent_is_origin_missing(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("AXON_AGENT")
    else:
        monkeypatch.setenv("AXON_AGENT", value)
    provenance.reset_for_tests()

    with _refused("origin_missing") as raised:
        provenance.require_scope()
    assert raised.value.code == "origin_missing"


@pytest.mark.parametrize("value", ["codex", "claude-code", "a", "a" * 64, "0.x_y-z"])
def test_a_declared_agent_is_read(monkeypatch, value):
    monkeypatch.setenv("AXON_AGENT", value)
    provenance.reset_for_tests()

    assert provenance.require_scope().agent == value


def test_the_scope_is_read_once_per_process(monkeypatch):
    first = provenance.require_scope()
    monkeypatch.setenv("AXON_PARTITION", "employer")
    monkeypatch.setenv("AXON_AGENT", "someone-else")
    monkeypatch.setenv("AXON_SESSION_ID", "later")

    again = provenance.require_scope()

    assert again == first
    assert (again.partition, again.agent, again.source_session) == (
        "personal", "test-agent", None
    )
    assert provenance.read_partition() == "personal"


def test_the_session_is_one_id_per_process():
    one = provenance.require_scope().session
    assert re.fullmatch(r"[0-9a-f]{32}", one)
    assert provenance.require_scope().session == one
    provenance.reset_for_tests()
    assert provenance.require_scope().session != one


def test_axon_session_id_is_the_source_session(monkeypatch):
    monkeypatch.setenv("AXON_SESSION_ID", "harness-1")
    provenance.reset_for_tests()

    scope = provenance.require_scope()

    assert scope.source_session == "harness-1"
    assert provenance.stamp(scope)[4] == "harness-1"


def test_a_source_session_over_200_is_refused(monkeypatch):
    monkeypatch.setenv("AXON_SESSION_ID", "s" * 201)
    provenance.reset_for_tests()

    with _refused("origin_missing"):
        provenance.require_scope()


def test_the_process_kind_is_named_before_the_first_read():
    provenance.set_process_kind("git-hook")
    assert provenance.require_scope().kind == "git-hook"
    provenance.set_process_kind("serve")
    assert provenance.require_scope().kind == "git-hook"


def test_stamp_is_the_five_columns_in_order():
    scope = provenance.require_scope()

    assert provenance.stamp(scope, source_session="s-1", commit="abc") == (
        "personal", "test-agent", scope.session, "abc", "s-1"
    )
    assert provenance.stamp(scope) == ("personal", "test-agent", scope.session, None, None)
    assert provenance.COLUMNS == (
        "identity_partition", "origin_agent", "origin_session", "origin_commit",
        "source_session",
    )


def test_a_work_project_is_written_only_in_employer(monkeypatch):
    monkeypatch.setenv("AXON_WORK_PROJECTS", "workp")

    with _refused("partition_mismatch"):
        provenance.require_scope(project="workp")
    with _refused("partition_mismatch"):
        provenance.require_scope(projects=("other", "WorkP"))
    assert provenance.require_scope(project="other").partition == "personal"

    monkeypatch.setenv("AXON_PARTITION", "employer")
    provenance.reset_for_tests()
    assert provenance.require_scope(project="workp").partition == "employer"


def test_a_refusal_exits_2_with_its_code():
    refusal = ScopeRefused("partition_missing", "AXON_PARTITION is not set")

    assert refusal.exit_code == 2
    assert refusal.format_message() == (
        "axon: refused (partition_missing): AXON_PARTITION is not set"
    )
    assert provenance.refusal_line("origin_missing") == "axon: capture refused (origin_missing)"


def test_the_git_hook_has_no_manual_fallback(monkeypatch):
    """Without `AXON_AGENT` the hook refuses; `manual` is left only as the harness type of
    `Decision.agent`, never as the origin."""
    from axon.hooks import git_event

    monkeypatch.setenv("AXON_AGENT", "claude-code")
    provenance.reset_for_tests()
    assert git_event._detect_agent() == "claude-code"

    monkeypatch.delenv("AXON_AGENT")
    provenance.reset_for_tests()
    with _refused("origin_missing"):
        git_event._detect_agent()


def test_a_payload_carries_the_scope_and_is_checked_on_replay(monkeypatch):
    scope = provenance.require_scope()
    payload = {"scope": provenance.scope_payload(scope)}

    assert provenance.scope_from_payload(payload) == scope
    with _refused("origin_missing"):
        provenance.scope_from_payload({})
    with _refused("origin_missing"):
        provenance.scope_from_payload({"scope": {**payload["scope"], "agent": None}})
    with _refused("origin_missing"):
        provenance.scope_from_payload({"scope": {**payload["scope"], "session": "x"}})

    other = {"scope": {**payload["scope"], "partition": "employer"}}
    with _refused("partition_mismatch"):
        provenance.scope_from_payload(other)

    replayed = provenance.scope_from_payload(payload)
    with provenance.replaying(replayed):
        assert provenance.require_scope() is replayed
    assert provenance.require_scope() == scope
