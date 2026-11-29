"""Mount, name and filesystem proof before `OUT` (F0.4b criteria 28 and 30).

The kernel evidence is made up here and only here: production has no way to take it.
"""

from __future__ import annotations

import asyncio
import os
import unicodedata
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from axon import identity
from axon.__main__ import app
from axon.activity import importer
from axon.hooks import git_event
from tests._restricted_tree import (
    Mount,
    Recorder,
    SyntheticMounts,
    Tree,
    call_tool,
    init_repo,
    is_tree_denial,
    lesson_drafts,
    make_tree,
    not_restricted,
    record_mcp_stores,
    set_session_root,
    signal_commit,
    skip_counts,
    transcript_surfaces,
    transcript_text,
    unclear_reason,
    verdict,
)

pytestmark = pytest.mark.skipif(
    not hasattr(os, "O_PATH"), reason="Linux only, like the rule it tests"
)


@pytest.fixture
def tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Tree:
    tree = make_tree(tmp_path, monkeypatch)
    (tree.T / "repo").mkdir()
    (tree.T / "sub").mkdir()
    for name in ("x", "xy", "alias/sub", "parent/alias/inner", "a b\\c", "disk"):
        (tree.O / name).mkdir(parents=True)
    return tree


def _judge(location: str, expected: str, reason: str | None) -> None:
    # through a surface first: before the rule exists this is the behaviour that fails
    assert importer.is_restricted(location) is (expected != "OUT")
    assert identity.containment(location) is verdict(expected)
    if reason is not None:
        assert unclear_reason() == reason


# mounts (point, id, bind root), location, expected, reason
_M = tuple[str, int, str]
_CASES: dict[str, tuple[list[_M], str, str, str | None]] = {
    "one mount": ([], "<O>/x", "OUT", None),
    "bind of a subdirectory": (
        [("<O>/alias", 30, "<T>/repo")], "<O>/alias", "UNCLEAR", "mount_separate"),
    "below a bind": (
        [("<O>/alias", 30, "<T>/repo")], "<O>/alias/sub", "UNCLEAR", "mount_separate"),
    "bind of the root itself": (
        [("<O>/alias", 30, "<T>")], "<O>/alias", "UNCLEAR", "mount_separate"),
    "bind of the filesystem root": (
        [("<O>/alias", 30, "/")], "<O>/alias/sub", "UNCLEAR", "mount_separate"),
    "nested bind": (
        [("<O>/parent/alias", 30, "<T>/repo")], "<O>/parent", "UNCLEAR", "mount_below"),
    "recursive bind": (
        [("<O>/parent/alias", 30, "<T>"), ("<O>/parent/alias/inner", 31, "<T>/repo")],
        "<O>", "UNCLEAR", "mount_below"),
    "separate disk, same device number": (
        [("<O>/disk", 30, "/")], "<O>/disk", "UNCLEAR", "mount_separate"),
    "mount below the root": (
        [("<T>/sub", 30, "/")], "<O>/x", "UNCLEAR", "mount_below"),
    "root on another filesystem": (
        [("<T>", 30, "/")], "<O>/x", "UNCLEAR", "mount_separate"),
    "stacked mounts": (
        [("<TMP>", 30, "/"), ("<TMP>", 31, "/")], "<O>/x", "UNCLEAR", "mount_evidence"),
    "both below one mount": ([("<TMP>", 30, "/")], "<O>/x", "OUT", None),
    "missing outside": ([], "<O>/missing/x", "OUT", None),
    "missing beside a mount": (
        [("<O>/parent/alias", 30, "/")], "<O>/parent/missing", "UNCLEAR", "mount_below"),
    "missing in the tree": ([], "<T>/missing/x", "IN", None),
    "escaped name": (
        [("<O>/a b\\c", 30, "<T>")], "<O>/a b\\c", "UNCLEAR", "mount_separate"),
    "above an escaped name": (
        [("<O>/a b\\c", 30, "<T>")], "<O>", "UNCLEAR", "mount_below"),
    "mount with a longer name beside it": ([("<O>/xy", 30, "<T>")], "<O>/x", "OUT", None),
    "namespace file mounted elsewhere": (
        [("/run/netns/a", 30, "net:[4026531840]")], "<O>/x", "OUT", None),
    "the root directory": ([("/proc", 30, "/")], "/nonexistent/proj", "UNCLEAR", "mount_below"),
}


@pytest.mark.parametrize("case", _CASES)
def test_mount_evidence_cases(case: str, tree: Tree, monkeypatch: pytest.MonkeyPatch):
    mounts, location, expected, reason = _CASES[case]

    def place(text: str) -> str:
        return tree.format(text).replace("<TMP>", str(tree.O.parent))

    SyntheticMounts(
        monkeypatch, *(Mount(place(point), id_, place(root)) for point, id_, root in mounts)
    )

    _judge(place(location), expected, reason)


@pytest.mark.parametrize("optional", ["", "shared:1 ", "shared:1 master:2 propagate_from:3 x:y "])
def test_mount_evidence_cases_with_optional_fields(optional, tree, monkeypatch):
    mounts = SyntheticMounts(monkeypatch)
    mounts.mounts[0] = Mount("/", 21, optional=optional)
    _judge(str(tree.O / "x"), "OUT", None)

    mounts.mounts.append(Mount(str(tree.O / "alias"), 30, optional=optional))
    _judge(str(tree.O / "alias"), "UNCLEAR", "mount_separate")


def test_mount_evidence_cases_judge_the_base(tree, monkeypatch):
    SyntheticMounts(monkeypatch, Mount(str(tree.O / "alias"), 30, str(tree.T)))

    # the text climbs back out, but it was anchored on the bind
    assert importer.is_restricted(str(tree.O / "x")) is False
    assert identity.containment("../x", base=tree.O / "alias") is verdict("UNCLEAR")


_FAILURES = {
    "namespace unreadable": ("read_namespace", OSError("x"), "mount_evidence"),
    "mountinfo unreadable": ("read_mountinfo", PermissionError("x"), "mount_evidence"),
    "mountinfo missing": ("read_mountinfo", FileNotFoundError("x"), "mount_evidence"),
    "mountinfo empty": ("read_mountinfo", b"", "mount_evidence"),
    "mountinfo short line": ("read_mountinfo", b"21 1 8:1 / /\n", "mount_evidence"),
    "mountinfo no separator": (
        "read_mountinfo", b"21 1 8:1 / / rw shared:1 ext4 /dev/x rw\n", "mount_evidence"),
    "mountinfo id not a number": (
        "read_mountinfo", b"x 1 8:1 / / rw - ext4 /dev/x rw\n", "mount_evidence"),
    "mountinfo relative point": (
        "read_mountinfo", b"21 1 8:1 / tmp rw - ext4 /dev/x rw\n", "mount_evidence"),
    "mountinfo duplicate id": (
        "read_mountinfo",
        b"21 1 8:1 / / rw - ext4 /dev/x rw\n21 1 8:1 / /mnt rw - ext4 /dev/x rw\n",
        "mount_evidence"),
    "unknown mount id": ("read_fdinfo", "mnt_id:\t99\n", "mount_evidence"),
    "fdinfo unreadable": ("read_fdinfo", OSError("x"), "mount_evidence"),
    "fdinfo without an id": ("read_fdinfo", "pos:\t0\n", "mount_evidence"),
    "fdinfo with two ids": ("read_fdinfo", "mnt_id:\t21\nmnt_id:\t22\n", "mount_evidence"),
    "fd disagrees with the table": ("fdinfo id", None, "mount_evidence"),
    "open fails": ("open_anchor", PermissionError("x"), "mount_evidence"),
    "open unsupported": ("open_anchor", AttributeError("O_PATH"), "mount_evidence"),
    "fd identity unreadable": ("fd_identity", OSError("x"), "mount_evidence"),
    "path identity unreadable": ("path_identity", PermissionError("x"), "mount_evidence"),
    "namespace changes": ("read_namespace", ["mnt:[1]", "mnt:[2]"], "mount_changed"),
    "mountinfo changes": ("second mountinfo", None, "mount_changed"),
    "directory changes": ("fd_identity", [(1, 1), (1, 2)], "mount_changed"),
}


def _install_failure(case: str, mounts: SyntheticMounts, monkeypatch: pytest.MonkeyPatch) -> str:
    target, answer, reason = _FAILURES[case]
    try:
        from axon import mount_evidence
    except ImportError:  # the predecessor: nothing to break, it answers without evidence
        return reason
    if target == "fdinfo id":
        mounts.mounts.append(Mount("/elsewhere", 30))
        monkeypatch.setattr(mount_evidence, "read_fdinfo", lambda *_a: "mnt_id:\t30\n")
        return reason
    if target == "second mountinfo":
        texts = iter([mounts.mountinfo(), mounts.mountinfo() + b"31 1 8:1 / /n rw - ext4 x rw\n"])
        monkeypatch.setattr(mount_evidence, "read_mountinfo", lambda: next(texts))
        return reason
    answers = iter(answer) if isinstance(answer, list) else None
    last: list[Any] = []

    def reader(*_a: Any) -> Any:
        if isinstance(answer, Exception):
            raise answer
        if answers is None:
            return answer
        last.append(next(answers, last[-1] if last else None))
        return last[-1]

    monkeypatch.setattr(mount_evidence, target, reader)
    return reason


@pytest.mark.parametrize("case", _FAILURES)
def test_mount_evidence_failures(case: str, tree: Tree, monkeypatch: pytest.MonkeyPatch):
    location = str(tree.O / "x")
    descriptors = os.listdir("/proc/self/fd")
    reason = _install_failure(case, SyntheticMounts(monkeypatch), monkeypatch)

    found = identity.containment(location) if hasattr(identity, "containment") else None
    told = unclear_reason() if found is not None else None

    assert found is not None or importer.is_restricted(location) is True
    assert found is verdict("UNCLEAR")
    assert told == reason
    assert len(os.listdir("/proc/self/fd")) == len(descriptors), "a descriptor was left open"


_SURFACES = ["commit", "post-merge", "note", "session note", "adr add", "mcp", "importer",
             "transcript"]


def _assert_refused(surface: str, tree: Tree, monkeypatch, capsys, tokens: set[str]) -> None:
    """The surface refuses `O/repo` as unclear, and only the counter changes."""
    repo = tree.O / "repo"
    recorder = record_mcp_stores(monkeypatch, vault=tree.O / "vault")
    monkeypatch.setattr(git_event, "_default_store", lambda: recorder)
    monkeypatch.setattr("axon.store.session_store.SessionStore", lambda *_a, **_kw: recorder)
    prompts: list[str] = []
    monkeypatch.setattr("typer.prompt", lambda text, **_kw: prompts.append(text) or "typed")
    monkeypatch.chdir(repo)
    counts: dict[str, dict[str, int]] = {}
    if surface in ("commit", "post-merge"):
        counts = {"git_commit" if surface == "commit" else "git_post_merge": {"unclear": 1}}
        assert git_event.main([surface]) == 0
        line = capsys.readouterr().err
        assert line in {
            f"[axon] git hook: restricted tree check unclear, skipped ({token})\n"
            for token in tokens
        }
    elif surface == "mcp":
        counts = {"mcp_write": {"unclear": 1}}
        set_session_root(monkeypatch, repo)
        outcome = asyncio.run(call_tool("axon_handoff", {"to_agent": "codex", "repo": str(repo)}))
        assert is_tree_denial(outcome, "unproven"), outcome
    elif surface == "importer":
        assert importer.is_restricted(str(repo)) is True
    elif surface == "transcript":
        path = tree.O / "t.jsonl"
        path.write_text(transcript_text("codex", str(repo)), encoding="utf-8")
        assert not_restricted(transcript_surfaces(path, repo, monkeypatch)) == {}
    else:
        counts = {"cli_" + surface.replace(" ", "_"): {"unclear": 1}}
        args = {"note": ["note", "made up"], "session note": ["session", "note", "made up"],
                "adr add": ["adr", "add", "--project", "p", "--title", "t"]}[surface]
        result = CliRunner().invoke(app, args)
        assert result.exit_code == 1, result.output
        assert result.stderr in {
            f"restricted tree: axon {surface} refused (location unclear: {token}); nothing saved\n"
            for token in tokens
        }
    assert recorder.writes == [] and prompts == []
    assert lesson_drafts() == []
    assert not (repo / ".axon").exists() and not (tree.O / "vault").exists()
    assert skip_counts() == counts


@pytest.mark.parametrize("case", ["mountinfo unreadable", "namespace changes"])
@pytest.mark.parametrize("surface", _SURFACES)
def test_mount_evidence_failures_on_each_surface(
    surface, case, tree, monkeypatch, capsys
):
    signal_commit(init_repo(tree.O / "repo"))
    mounts = SyntheticMounts(monkeypatch)
    reason = _install_failure(case, mounts, monkeypatch)
    if case == "namespace changes":
        # every evaluation of this run sees the namespace move under it
        ticks = iter(range(10**6))
        try:
            from axon import mount_evidence

            monkeypatch.setattr(
                mount_evidence, "read_namespace", lambda: f"mnt:[{next(ticks)}]")
        except ImportError:
            pass

    _assert_refused(surface, tree, monkeypatch, capsys, {reason})


@pytest.mark.parametrize("root", ["none", None])
def test_none_reads_no_mount_evidence(root, tree, monkeypatch):
    import subprocess

    mounts = SyntheticMounts(monkeypatch)
    # with a root named the evidence is read: the same call is the red half
    assert identity.containment(tree.O / "x") is verdict("OUT")
    assert mounts.reads > 0
    mounts.reads = 0
    if root is None:
        monkeypatch.delenv("AXON_RESTRICTED_ROOT")
    else:
        monkeypatch.setenv("AXON_RESTRICTED_ROOT", root)
    ran: list[str] = []
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_kw: ran.append("git"))

    for location in (tree.O / "x", tree.T, tree.O / "loop", "~nobody_f04b/x"):
        assert identity.containment(location) is verdict("OUT")
        assert identity.workspace_verdict(location) is verdict("OUT")

    assert (mounts.reads, ran) == (0, [])


@pytest.mark.parametrize("through", ["is_restricted", "note"])
def test_no_out_verdict_cache(through, tree, monkeypatch):
    mounts = SyntheticMounts(monkeypatch)
    store = Recorder()
    monkeypatch.setattr("axon.store.session_store.SessionStore", lambda *_a, **_kw: store)
    monkeypatch.chdir(tree.O / "x")

    def allowed() -> bool:
        if through == "is_restricted":
            return not importer.is_restricted(str(tree.O / "x"))
        return CliRunner().invoke(app, ["note", "made up"]).exit_code == 0

    assert allowed()
    mounts.mounts.append(Mount(str(tree.O / "x"), 30, str(tree.T)))
    assert not allowed()
    mounts.mounts.pop()
    assert allowed()


_NFC = unicodedata.normalize("NFC", "clientè")
_NFD = unicodedata.normalize("NFD", "clientè")
_REFUSED_TYPES = ["vfat", "exfat", "ntfs", "cifs", "smb3", "9p", "drvfs", "fuseblk", "fuse",
                  "nfs4", "zfs", ""]
_ALLOWED_TYPES = ["ext2", "ext3", "ext4", "xfs", "btrfs", "tmpfs", "overlay"]
_NAMES = {
    "case variant": ("Client", "client/repo", "UNCLEAR", "name_alias"),
    "case variant of the root itself": ("Client", "CLIENT", "UNCLEAR", "name_alias"),
    "unicode form": (_NFC, f"{_NFD}/repo", "UNCLEAR", "name_alias"),
    "sharp s": ("strasse", "straße/repo", "UNCLEAR", "name_alias"),
    "missing case variant": ("Client", "clienT/missing/x", "UNCLEAR", "name_alias"),
    "unrelated": ("Client", "other/repo", "OUT", None),
    "longer name": ("Client", "client-x/repo", "OUT", None),
    "exact": ("Client", "Client/repo", "IN", None),
}


@pytest.mark.parametrize(
    "case",
    [*_NAMES, "same identity", "same identity of an ancestor", "missing root", "overlap",
     *(f"type {t}" for t in _REFUSED_TYPES + _ALLOWED_TYPES)],
)
def test_name_and_filesystem_aliases(case, tmp_path, tree, monkeypatch):
    if case.startswith("type "):
        fstype = case.removeprefix("type ")
        SyntheticMounts(monkeypatch, fstype=fstype)
        refused = fstype in _REFUSED_TYPES
        # an empty type is not a type the kernel writes: the record is malformed
        reason = ("filesystem_type" if fstype else None) if refused else None
        _judge(str(tree.O / "x"), "UNCLEAR" if refused else "OUT", reason)
        return

    SyntheticMounts(monkeypatch)
    if case in _NAMES:
        root, candidate, expected, reason = _NAMES[case]
        monkeypatch.setenv("AXON_RESTRICTED_ROOT", str(tmp_path / root))
        (tmp_path / root).mkdir(exist_ok=True)
        if "missing" not in case:
            (tmp_path / candidate).mkdir(parents=True, exist_ok=True)
        _judge(str(tmp_path / candidate), expected, reason)
    elif case == "missing root":
        monkeypatch.setenv("AXON_RESTRICTED_ROOT", str(tmp_path / "Gone"))
        _judge(str(tmp_path / "gone" / "x"), "UNCLEAR", "name_alias")
        _judge(str(tree.O / "x"), "OUT", None)
    elif case == "overlap":
        root = tmp_path / "work" / "client"
        root.mkdir(parents=True)
        (tmp_path / "WORK").mkdir()
        monkeypatch.setenv("AXON_RESTRICTED_ROOT", str(root))
        recorder = record_mcp_stores(monkeypatch)
        set_session_root(monkeypatch, tmp_path / "WORK")
        outcome = asyncio.run(call_tool("axon_capture", {"summary": "s", "repo": "p"}))
        assert is_tree_denial(outcome, "unproven"), outcome
        assert recorder.writes == []
    else:
        twin = tree.O / "x"
        location = twin if case == "same identity" else twin / "deeper"
        location.mkdir(exist_ok=True)
        try:
            from axon import mount_evidence
        except ImportError:
            pass
        else:
            real = mount_evidence.path_identity
            monkeypatch.setattr(
                mount_evidence, "path_identity",
                lambda path: real(str(tree.T) if path == str(twin) else path),
            )
        _judge(str(location), "UNCLEAR", "name_alias")


@pytest.mark.parametrize("surface", _SURFACES)
def test_name_alias_refused_on_each_surface(surface, tree, monkeypatch, capsys):
    signal_commit(init_repo(tree.O / "repo"))
    monkeypatch.setenv("AXON_RESTRICTED_ROOT", str(tree.O.with_name("OUTSIDE")))
    tree.O.with_name("OUTSIDE").mkdir()
    SyntheticMounts(monkeypatch)

    _assert_refused(surface, tree, monkeypatch, capsys, {"name_alias"})


def test_none_reads_no_name_or_filesystem_evidence(tree, monkeypatch):
    mounts = SyntheticMounts(monkeypatch, fstype="vfat")
    assert importer.is_restricted(str(tree.O / "x")) is True, "setup: a refused filesystem"
    mounts.reads = 0
    monkeypatch.setenv("AXON_RESTRICTED_ROOT", "none")

    assert identity.containment(tree.O / "x") is verdict("OUT")
    assert mounts.reads == 0
