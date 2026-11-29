"""Under CI a `pg` or `http` test never skips silently (F1.1a [r4 52])."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest
import yaml

from tests._inner_session import INI, conftest_source

pytest_plugins = ("pytester",)

_TESTS = Path(__file__).resolve().parent
_CI = _TESTS.parent / ".github" / "workflows" / "ci.yml"
_OPTIONAL = {"testcontainers.postgres": "pg", "fastapi": "http", "httpx": "http"}
#: A file whose skip is inside one case: the case carries the marker.
_CASE_ONLY = {"identity/test_reads_still_work.py", "test_no_live_database.py"}

_SKIPS = """\
import pytest


@pytest.mark.{marker}
def test_it():
    pytest.importorskip("a_module_that_is_not_installed")
"""
_MODULE_SKIPS = """\
import pytest

pytestmark = pytest.mark.{marker}

pytest.importorskip("a_module_that_is_not_installed")


def test_it():
    pass
"""
_UNMARKED = """\
import pytest


def test_it():
    pytest.skip("not a marked test")
"""


def _run(pytester: pytest.Pytester, monkeypatch, source: str, ci: str | None):
    monkeypatch.delenv("CI", raising=False)
    if ci is not None:
        monkeypatch.setenv("CI", ci)
    pytester.makeini(INI)
    pytester.makeconftest(conftest_source())
    pytester.makepyfile(test_inner=source)
    return pytester.runpytest_subprocess("-q", "-p", "no:cacheprovider")


@pytest.mark.parametrize("marker", ["pg", "http"])
@pytest.mark.parametrize("ci", ["1", "true"])
def test_skip_becomes_failure_under_ci(pytester, monkeypatch, marker, ci):
    result = _run(pytester, monkeypatch, _SKIPS.format(marker=marker), ci)

    assert result.ret == 1, result.stdout.str()
    result.assert_outcomes(failed=1)


@pytest.mark.parametrize("marker", ["pg", "http"])
@pytest.mark.parametrize("ci", ["1", "true"])
def test_module_level_skip_becomes_failure_under_ci(pytester, monkeypatch, marker, ci):
    result = _run(pytester, monkeypatch, _MODULE_SKIPS.format(marker=marker), ci)

    assert result.ret != 0, result.stdout.str()
    result.assert_outcomes(errors=1)


@pytest.mark.parametrize("source", [_SKIPS, _MODULE_SKIPS])
@pytest.mark.parametrize("ci", [None, "0", ""])
def test_without_ci_the_skip_stays_a_skip(pytester, monkeypatch, source, ci):
    result = _run(pytester, monkeypatch, source.format(marker="pg"), ci)

    result.assert_outcomes(skipped=1)


def test_an_unmarked_skip_stays_a_skip_under_ci(pytester, monkeypatch):
    result = _run(pytester, monkeypatch, _UNMARKED, "1")

    result.assert_outcomes(skipped=1)


def _marks(tree: ast.Module) -> tuple[int, set[str]]:
    """(line, names) of the module's `pytestmark`."""
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "pytestmark" for t in node.targets
        ):
            return node.lineno, {n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute)}
    return 10**9, set()


def _needed(tree: ast.Module) -> dict[str, int]:
    """Marker name -> line of the first importorskip that asks for it."""
    found: dict[str, int] = {}
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        if node.func.attr != "importorskip" or not isinstance(node.args[0], ast.Constant):
            continue
        marker = _OPTIONAL.get(node.args[0].value)
        if marker:
            found[marker] = min(node.lineno, found.get(marker, node.lineno))
    return found


def _marked_files() -> list[Path]:
    trees = {p: ast.parse(p.read_text(encoding="utf-8")) for p in _TESTS.rglob("test_*.py")}
    return sorted(p for p, tree in trees.items() if _marks(tree)[1] & {"pg", "http"})


def test_marked_files_declare_their_marker_first():
    wrong, count = [], {"pg": 0, "http": 0}
    for path in sorted(_TESTS.rglob("test_*.py")):
        rel = path.relative_to(_TESTS).as_posix()
        if rel in _CASE_ONLY:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        line, names = _marks(tree)
        for marker, first in _needed(tree).items():
            count[marker] += 1
            if marker not in names or line > first:
                wrong.append(f"{rel}: {marker}")

    assert wrong == []
    assert count["pg"] >= 28 and count["http"] >= 8, count


def test_every_marked_file_is_collected(request: pytest.FixtureRequest):
    if request.config.option.keyword or request.config.option.markexpr:
        return  # a filtered run collects less on purpose
    roots = [Path(str(a).split("::")[0]).resolve() for a in request.config.args]
    collected = {item.path for item in request.session.items}
    expected = [p for p in _marked_files() if any(r == p or r in p.parents for r in roots)]

    assert [p.name for p in expected if p not in collected] == []


def test_markers_are_registered_and_strict(request: pytest.FixtureRequest):
    names = {line.split(":")[0].strip() for line in request.config.getini("markers")}

    assert {"pg", "http"} <= names
    assert "--strict-markers" in request.config.getini("addopts")


def test_ci_workflow_uses_the_markers():
    jobs = yaml.safe_load(_CI.read_text(encoding="utf-8"))["jobs"]
    narrow = next(s for s in jobs["test"]["steps"] if "-m pytest" in s.get("run", ""))
    full = jobs["full-suite"]["steps"][-1]

    assert narrow["run"] == (
        'python3 -m pytest tests/config tests/hooks -q -m "not pg and not http"'
    )
    assert str(full.get("env", {}).get("CI")) == "1"
    assert re.match(r"python3 -m pytest -q -rs ", full["run"])
