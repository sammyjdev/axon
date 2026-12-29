"""Chain 20261228-axon-analise, S3 (crit 24): the branch dev/axon-memoria-2000 changes no
provenance, partition or migration file against its base 34626ea.

Review 6540693060 F2: the old check needed the base commit, so in CI (one-commit checkout)
it always skipped, and in a full clone it would break once master gained a migration. The
check now reads a committed list, `memoria_s3_scope.json`:
- `changed`: every file the branch changes against the base. Always checked: none of them
  may be a protected file.
- `protected_sha256`: the sha256 at the base of every protected file. On this branch (the
  PR's CI sets GITHUB_HEAD_REF, a local checkout names the branch) each one must still be
  on disk with that hash. Elsewhere (master after the merge, another PR) it is not this
  branch's check and it skips with that reason; a new protected file from master is not
  in the list, so it never breaks this check.
- With the base in the clone and HEAD on this branch, `changed` must equal the real diff,
  so the list cannot go stale without failing here. The diff starts at the branch point:
  the merge-base with master when it descends from the base (after master is merged in,
  master's own files are not this branch's changes), else the base itself."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest

BRANCH = "dev/axon-memoria-2000"
ROOT = Path(__file__).resolve().parents[2]
SCOPE = json.loads((Path(__file__).with_name("memoria_s3_scope.json")).read_text("utf-8"))


def protected(name: str) -> bool:
    return "provenance" in name or "partition" in name or "/migrations/" in name


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(ROOT), *args],  # noqa: S603,S607
                          capture_output=True, text=True)


def _on_this_branch() -> bool:
    if os.environ.get("GITHUB_ACTIONS"):
        return os.environ.get("GITHUB_HEAD_REF") == BRANCH
    return _git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == BRANCH


def _branch_point() -> str:
    for ref in ("origin/master", "master"):
        mb = _git("merge-base", "HEAD", ref)
        if mb.returncode != 0:
            continue
        point = mb.stdout.strip()
        if _git("merge-base", "--is-ancestor", SCOPE["base"], point).returncode == 0:
            return point
    return SCOPE["base"]


def test_the_list_is_for_this_base_and_not_empty():
    assert SCOPE["base"] == "34626ea"
    assert SCOPE["changed"], "the branch changes files"
    assert len(SCOPE["protected_sha256"]) >= 1


def test_the_branch_lists_no_provenance_partition_or_migration_file():
    assert [n for n in SCOPE["changed"] if protected(n)] == []


def test_every_protected_file_keeps_its_base_hash():
    if not _on_this_branch():
        pytest.skip(f"not {BRANCH}: crit 24 scopes that branch only")
    changed = {}
    for name, digest in SCOPE["protected_sha256"].items():
        path = ROOT / name
        got = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else "missing"
        if got != digest:
            changed[name] = got
    assert changed == {}


def test_the_list_matches_the_real_diff_when_the_base_is_here():
    if not _on_this_branch() or os.environ.get("GITHUB_ACTIONS"):
        pytest.skip(f"needs a local clone on {BRANCH}")
    if _git("cat-file", "-e", f"{SCOPE['base']}^{{commit}}").returncode != 0:
        pytest.skip(f"base {SCOPE['base']} is not in this clone")
    diff = _git("diff", "--name-only", _branch_point(), "HEAD", "--")
    assert diff.returncode == 0, diff.stderr
    assert sorted(diff.stdout.split()) == sorted(SCOPE["changed"])
