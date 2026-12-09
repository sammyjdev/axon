"""Tests for axon.hooks.precommit_integration (dec-113)."""

from __future__ import annotations

import shlex
import sys
from pathlib import Path

import pytest
import yaml

from axon.hooks.precommit_integration import (
    axon_repo_entry,
    dry_run_message,
    merge_into,
)


class TestEntry:
    def test_entry_includes_the_capture_hooks(self) -> None:
        entry = axon_repo_entry()
        assert "axon-post-commit" in entry
        assert "axon-pre-push" not in entry  # a push is not an AXON event
        assert "axon-post-merge" in entry

    def test_entry_leaves_out_the_retired_post_checkout(self) -> None:
        assert "post-checkout" not in axon_repo_entry()

    def test_entry_uses_local_repo(self) -> None:
        assert "repo: local" in axon_repo_entry()

    def test_entry_always_runs(self) -> None:
        assert "always_run: true" in axon_repo_entry()

    def test_entry_survives_a_space_in_the_interpreter_path(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(sys, "executable", "/opt/my env/bin/python")
        text = "repos:\n" + axon_repo_entry("personal")
        assert (
            """        entry: "env AXON_PARTITION=personal '/opt/my env/bin/python'"""
            """ -m axon.hooks.git_event commit"\n"""
            in text
        )
        for hook in yaml.safe_load(text)["repos"][0]["hooks"]:
            assert shlex.split(hook["entry"])[:3] == [
                "env", "AXON_PARTITION=personal", "/opt/my env/bin/python"]


class TestDryRun:
    def test_dry_run_mentions_path(self, tmp_path: Path) -> None:
        cfg = tmp_path / ".pre-commit-config.yaml"
        msg = dry_run_message(cfg)
        assert str(cfg) in msg
        assert "--apply" in msg


class TestMergeInto:
    def test_appends_when_missing(self, tmp_path: Path) -> None:
        cfg = tmp_path / ".pre-commit-config.yaml"
        cfg.write_text("repos:\n  - repo: existing\n    hooks: []\n")
        assert merge_into(cfg) is True
        text = cfg.read_text()
        assert "axon-post-commit" in text
        assert "repo: existing" in text  # original preserved

    def test_idempotent_when_already_present(self, tmp_path: Path) -> None:
        cfg = tmp_path / ".pre-commit-config.yaml"
        cfg.write_text("repos:\n" + axon_repo_entry())
        assert merge_into(cfg) is False

    def test_returns_false_for_missing_file(self, tmp_path: Path) -> None:
        assert merge_into(tmp_path / "nope.yaml") is False

    def test_a_config_written_by_an_older_axon_is_left_untouched(self, tmp_path: Path) -> None:
        """Its axon-pre-push entry stays: the push event it sends does nothing now,
        and two review rounds of #225 found text edits folding its fields into
        axon-post-commit, which silently stopped commit capture."""
        old_config = "repos:\n" + axon_repo_entry() + (
            "      - id: axon-pre-push\n"
            "        name: AXON pre-push snapshot\n"
            "\n"
            "        entry: /opt/venv/bin/python -m axon.hooks.git_event push\n"
            "        stages: [pre-push]\n"
        )
        cfg = tmp_path / ".pre-commit-config.yaml"
        cfg.write_text(old_config)

        assert merge_into(cfg) is False
        assert cfg.read_text() == old_config


    def test_inserts_before_a_trailing_top_level_key(self, tmp_path: Path) -> None:
        cfg = tmp_path / ".pre-commit-config.yaml"
        cfg.write_bytes(b"repos:\n  - repo: existing\n    hooks: []\nexclude: '^vendor/'\n")

        assert merge_into(cfg) is True

        text = cfg.read_text(encoding="utf-8")
        assert (
            text.index("    hooks: []\n")
            < text.index("id: axon-post-commit")
            < text.index("exclude:")
        )
        loaded = yaml.safe_load(text)
        assert len(loaded["repos"]) == 2
        assert loaded["exclude"] == "^vendor/"

    @pytest.mark.parametrize(
        "before",
        [
            b"repos:\n- repo: existing\n  hooks: []\n",
            b"repos:\n    - repo: existing\n      hooks: []\n\n# about ci\nci: {}\n",
            b"# top\r\nrepos: []  # none yet\r\n",
        ],
        ids=["items-at-column-0", "indented-then-comment", "crlf-empty-flow"],
    )
    def test_keeps_the_layout_of_the_users_file(self, tmp_path: Path, before: bytes) -> None:
        cfg = tmp_path / ".pre-commit-config.yaml"
        cfg.write_bytes(before)
        old = yaml.safe_load(before)

        assert merge_into(cfg) is True

        after = cfg.read_bytes()
        loaded = yaml.safe_load(after)
        assert loaded["repos"][:-1] == old["repos"]
        assert [hook["id"] for hook in loaded["repos"][-1]["hooks"]] == [
            "axon-post-commit",
            "axon-post-merge",
        ]
        assert (b"\r\n" in after) is (b"\r\n" in before)
        assert after.count(b"\r\n") in (0, after.count(b"\n"))
        if b"# about ci" in before:
            assert after.index(b"axon-post-merge") < after.index(b"# about ci")

    def test_refuses_a_flow_list_and_writes_nothing(self, tmp_path: Path) -> None:
        cfg = tmp_path / ".pre-commit-config.yaml"
        before = b"repos: [{repo: x, hooks: []}]\n"
        cfg.write_bytes(before)

        with pytest.raises(ValueError, match="cannot add AXON entries"):
            merge_into(cfg)

        assert cfg.read_bytes() == before
