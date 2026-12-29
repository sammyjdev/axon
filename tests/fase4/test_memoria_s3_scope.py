"""Chain 20261228-axon-analise, S3 (crit 24): the branch changes no provenance, partition or
migration file against its base 34626ea. Not a pg test: a shallow clone (CI checks out one
commit) has no base to diff against, and there the check skips with that reason."""

from __future__ import annotations

import subprocess

import pytest

BASE = "34626ea"


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], capture_output=True, text=True)  # noqa: S603,S607


def test_the_branch_touches_no_provenance_partition_or_migration_file():
    if _git("cat-file", "-e", f"{BASE}^{{commit}}").returncode != 0:
        pytest.skip(f"base {BASE} is not in this clone (shallow checkout)")
    diff = _git("diff", "--name-only", BASE, "--")
    assert diff.returncode == 0, diff.stderr
    names = diff.stdout.split()
    assert names, f"the diff against {BASE} must be readable"
    bad = [n for n in names if "provenance" in n or "partition" in n or "/migrations/" in n]
    assert bad == []
