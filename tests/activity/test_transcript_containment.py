"""Every transcript cwd is judged by the same rules (F0.4b criterion 31)."""

from __future__ import annotations

import ast
import asyncio
import json
import os
import subprocess
from pathlib import Path

import pytest

from axon import identity
from axon.activity import importer
from tests._restricted_tree import (
    ActivityRecorder,
    Mount,
    SyntheticMounts,
    Tree,
    codex_line,
    codex_meta,
    init_repo,
    make_tree,
    not_restricted,
    transcript_surfaces,
    transcript_text,
)

linux_only = pytest.mark.skipif(
    not hasattr(os, "O_PATH"), reason="Linux only, like the rule it tests"
)


@pytest.fixture
def tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Tree:
    tree = make_tree(tmp_path, monkeypatch)
    init_repo(tree.O / "opening")
    (tree.O / "x").mkdir()
    (tree.O / "alias").mkdir()
    return tree


def _later_cwd(kind: str, tree: Tree, monkeypatch: pytest.MonkeyPatch) -> str:
    if kind == "bind alias":
        SyntheticMounts(
            monkeypatch, Mount(str(tree.O / "alias"), 30, str(tree.T / "repo"))
        )
        return str(tree.O / "alias")
    if kind == "case variant":
        variant = tree.T.with_name("CLIENT") / "repo"
        variant.mkdir(parents=True)
        return str(variant)
    if kind == "link inside pointing out":
        (tree.T / "link").symlink_to(tree.O / "x")
        return str(tree.T / "link")
    (tree.O / "loop").mkdir()
    (tree.O / "loop" / "a").symlink_to(tree.O / "loop" / "b")
    (tree.O / "loop" / "b").symlink_to(tree.O / "loop" / "a")
    return str(tree.O / "loop" / "a")


@linux_only
@pytest.mark.parametrize("shape", ["claude", "codex"])
@pytest.mark.parametrize(
    "kind", ["bind alias", "case variant", "link inside pointing out", "symlink loop"]
)
def test_later_line_on_each_surface(kind, shape, tree, monkeypatch):
    opening = tree.O / "opening"
    later = _later_cwd(kind, tree, monkeypatch)
    assert importer.is_restricted(str(opening)) is False, "the opening folder alone is outside"
    path = tree.O / "t.jsonl"
    path.write_text(transcript_text(shape, str(opening), later), encoding="utf-8")

    assert not_restricted(transcript_surfaces(path, opening, monkeypatch)) == {}


@linux_only
@pytest.mark.parametrize("kind", ["case variant", "link inside pointing out"])
def test_later_line_on_each_surface_with_an_escaped_key(kind, tree, monkeypatch):
    opening = tree.O / "opening"
    later = _later_cwd(kind, tree, monkeypatch)
    assert importer.is_restricted(str(opening)) is False, "the opening folder alone is outside"
    path = tree.O / "t.jsonl"
    path.write_text(
        codex_meta(str(opening)) + codex_line(None, "one") + codex_line(None, "two")
        + '{"type": "turn_context", "payload": {"\\u0063wd": ' + json.dumps(later) + "}}\n",
        encoding="utf-8",
    )

    assert not_restricted(transcript_surfaces(path, opening, monkeypatch)) == {}


@linux_only
def test_later_line_on_each_surface_outside_is_imported(tree, monkeypatch):
    opening = str(tree.O / "opening")
    SyntheticMounts(monkeypatch)
    path = tree.O / "t.jsonl"
    path.write_text(transcript_text("codex", opening, str(tree.O / "x")), encoding="utf-8")
    repo = ActivityRecorder()

    result = asyncio.run(importer.import_transcript(path, repo))

    assert (result.skipped, result.events, repo.writes) == (None, 3, ["ingest_batch"])
    # the same file under another root is the red half
    monkeypatch.setenv("AXON_RESTRICTED_ROOT", str(tree.O / "x"))
    assert importer.transcript_is_restricted(path, opening) is True


@linux_only
def test_one_scan_judges_each_cwd_once_and_keeps_nothing(tree, monkeypatch):
    mounts = SyntheticMounts(monkeypatch)
    cwds = [str(tree.O / "x"), str(tree.O / "alias"), str(tree.O)]
    path = tree.O / "t.jsonl"
    path.write_text(
        codex_meta(cwds[0])
        + "".join(codex_line(cwds[i % 3], f"n{i}") for i in range(1000)),
        encoding="utf-8",
    )
    judged: list[str] = []
    real = identity.workspace_verdict

    def spy(location, **kwargs):
        judged.append(str(location))
        return real(location, **kwargs)

    monkeypatch.setattr(identity, "workspace_verdict", spy)

    assert importer._enters_restricted(path) is False
    assert sorted(judged) == sorted(cwds)

    judged.clear()
    assert importer._enters_restricted(path) is False
    assert sorted(judged) == sorted(cwds), "a verdict was carried into the next scan"

    mounts.mounts.append(Mount(str(tree.O / "alias"), 30, str(tree.T)))
    assert importer._enters_restricted(path) is True


@linux_only
def test_one_scan_judges_each_cwd_once_and_keeps_nothing_without_a_root(tree, monkeypatch):
    mounts = SyntheticMounts(monkeypatch)
    path = tree.O / "t.jsonl"
    path.write_text(
        transcript_text("codex", str(tree.O / "x"), str(tree.T)), encoding="utf-8"
    )
    assert importer.transcript_is_restricted(path, None) is True
    ran: list[str] = []
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_kw: ran.append("git"))
    monkeypatch.setenv("AXON_RESTRICTED_ROOT", "none")
    mounts.reads = 0

    assert importer.transcript_is_restricted(path, None) is False
    assert (mounts.reads, ran) == (0, [])


def second_comparisons(source: str) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(source)):
        name = getattr(node, "attr", None) or getattr(node, "id", None) or getattr(
            node, "name", None
        )
        if name in {"_is_under", "is_relative_to", "commonpath", "relative_to"}:
            found.add(name)
    return found


def test_importer_has_no_second_path_comparison():
    source = Path(importer.__file__).read_text(encoding="utf-8")

    assert second_comparisons(source) == set()
    assert second_comparisons("def _is_under(p, r): return p.is_relative_to(r)") == {
        "_is_under", "is_relative_to"
    }
