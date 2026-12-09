"""Every way into git capture asks where it runs (F0.4b criterion 7)."""

from __future__ import annotations

import ast
import shlex
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml

import axon
from axon.hooks import git_event
from axon.hooks.git_installer import install_hooks
from axon.hooks.husky_integration import wrapper_text
from axon.hooks.precommit_integration import axon_repo_entry
from tests._restricted_tree import (
    Tree,
    git,
    init_repo,
    lesson_drafts,
    make_tree,
    pull_signal_commit,
    signal_commit,
    skip_counts,
)

_SRC = Path(axon.__file__).parent
_WRITERS = {
    "add_decision", "save_decision", "write_draft", "_write_lesson_draft", "update_context_file",
}
_ENTRY_POINTS = {"on_commit", "on_post_merge", "_scan_pulled_range"}
_MODULE = "axon.hooks.git_event"
_DRIVERS = {
    "hooks/git_installer.py", "hooks/husky_integration.py", "hooks/precommit_integration.py",
}
_READER = "doctor/checks/capture_path.py"
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _sources() -> dict[str, str]:
    return {
        path.relative_to(_SRC).as_posix(): path.read_text(encoding="utf-8")
        for path in _SRC.rglob("*.py")
    }


def _called(node: ast.AST) -> set[str]:
    names = set()
    for call in ast.walk(node):
        if isinstance(call, ast.Call):
            target = call.func
            names.add(target.attr if isinstance(target, ast.Attribute)
                      else target.id if isinstance(target, ast.Name) else "")
    return names


def _first_statement(function: ast.FunctionDef | ast.AsyncFunctionDef) -> ast.stmt:
    body = function.body
    return body[1] if ast.get_docstring(function) is not None and len(body) > 1 else body[0]


def _definitions(sources: dict[str, str]) -> dict[str, list[tuple[ast.AST, dict[str, str]]]]:
    """Every function of every module by name, with that module's import aliases.

    A class name stands for its `__init__`.
    """
    found: dict[str, list[tuple[ast.AST, dict[str, str]]]] = {}
    for source in sources.values():
        tree = ast.parse(source)
        aliases = {
            alias.asname: alias.name
            for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
            for alias in node.names if alias.asname
        }
        for node in ast.walk(tree):
            if isinstance(node, _FUNCTIONS):
                found.setdefault(node.name, []).append((node, aliases))
            elif isinstance(node, ast.ClassDef):
                for child in node.body:
                    if isinstance(child, _FUNCTIONS) and child.name == "__init__":
                        found.setdefault(node.name, []).append((child, aliases))
    return found


def unchecked_capture(sources: dict[str, str], handlers: set[str]) -> set[str]:
    """Functions reachable from `handlers` that write a capture outside the shared check.

    Calls are followed by name into every module, so a name shared by two functions
    follows both. A handler that no module defines is reported too.
    """
    functions = _definitions(sources)
    found = handlers - functions.keys()
    seen, queue = set(), list(handlers)
    while queue:
        name = queue.pop()
        if name in seen:
            continue
        seen.add(name)
        for node, aliases in functions.get(name, ()):
            if "hook_capture_allowed" in _called(_first_statement(node)):
                continue  # whatever a checked function calls is behind its check
            calls = {aliases.get(call, call) for call in _called(node)}
            if calls & _WRITERS:
                found.add(name)
            queue.extend(calls - _WRITERS)  # a writer is judged at its caller
    return found


def _handlers() -> set[str]:
    return {handler.__name__ for handler in git_event._HANDLERS.values()}


def test_handlers_call_the_shared_check():
    sources = _sources()

    assert unchecked_capture(sources, _handlers()) == set()

    sources["hooks/git_event.py"] += (
        "\nasync def on_new(*, store):\n    await store.add_decision(1)\n"
    )
    assert unchecked_capture(sources, _handlers() | {"on_new"}) == {"on_new"}


_WRITES = "async def record_elsewhere(store):\n    await store.add_decision(1)\n"


@pytest.mark.parametrize("case", ["handler elsewhere", "helper elsewhere", "aliased", "unknown"])
def test_the_inventory_follows_every_module(case: str):
    sources, handlers = _sources(), _handlers()
    if case != "unknown":
        sources["planted.py"] = _WRITES
    if case in ("handler elsewhere", "unknown"):
        handlers |= {"record_elsewhere"}
    else:
        called = "record_elsewhere"
        if case == "aliased":
            called = "other_name"
            sources["hooks/git_event.py"] += (
                "\nfrom axon.planted import record_elsewhere as other_name\n"
            )
        sources["hooks/git_event.py"] += f"\nasync def on_new():\n    await {called}(None)\n"
        handlers |= {"on_new"}

    assert unchecked_capture(sources, handlers) == {"record_elsewhere"}


def outside_references(sources: dict[str, str]) -> set[str]:
    found = set()
    for name, source in sources.items():
        if name == "hooks/git_event.py":
            continue
        for node in ast.walk(ast.parse(source)):
            names = {
                getattr(node, "id", None), getattr(node, "attr", None),
                *(alias.name for alias in getattr(node, "names", ()) if hasattr(alias, "name")),
            }
            if names & _ENTRY_POINTS:
                found.add(name)
    return found


def test_no_outside_caller_of_handlers():
    sources = _sources()

    assert outside_references(sources) == set()

    sources["planted.py"] = "from axon.hooks.git_event import on_commit\n"
    assert outside_references(sources) == {"planted.py"}


def _docstrings(tree: ast.AST) -> Iterator[ast.expr]:
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, *_FUNCTIONS)):
            if ast.get_docstring(node) is not None:
                yield node.body[0].value


def modules_naming_the_hook(sources: dict[str, str]) -> set[str]:
    found = set()
    for name, source in sources.items():
        tree = ast.parse(source)
        skipped = {id(node) for node in _docstrings(tree)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if id(node) not in skipped and _MODULE in node.value:
                    found.add(name)
    return found


def test_driver_modules_are_known():
    sources = _sources()

    assert modules_naming_the_hook(sources) == {*_DRIVERS, _READER}

    sources["planted.py"] = 'COMMAND = "python -m axon.hooks.git_event commit"\n'
    assert modules_naming_the_hook(sources) == {*_DRIVERS, _READER, "planted.py"}


def _precommit_entries() -> dict[str, str]:
    (repo,) = yaml.safe_load("repos:\n" + axon_repo_entry("personal"))["repos"]
    return {hook["id"]: hook["entry"] for hook in repo["hooks"]}


@pytest.mark.skipif(shutil.which("sh") is None, reason="needs a POSIX shell")
@pytest.mark.parametrize(
    "driver", ["git block", "husky", "axon-post-commit", "axon-post-merge"]
)
def test_each_driver_skips_under_tree(
    driver: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    tree: Tree = make_tree(tmp_path, monkeypatch)
    repo = init_repo(tree.T / "repo")
    monkeypatch.chdir(repo)
    # a capture that got through must not need a database to be seen
    monkeypatch.setenv("AXON_PG_URL", "postgresql://x:x@127.0.0.1:1/none")
    event = "git_commit"
    if driver == "git block":
        install_hooks(repo, partition="personal")
        signal_commit(repo)
    else:
        if driver == "axon-post-merge":
            event = "git_post_merge"
            pull_signal_commit(repo)
        else:
            signal_commit(repo)
        command = (
            ["sh", "-c", wrapper_text("post-commit", "personal")] if driver == "husky"
            else shlex.split(_precommit_entries()[driver])
        )
        # S603: argv list; every argument comes from these tests or the installed AXON
        # https://docs.astral.sh/ruff/rules/subprocess-without-shell-equals-true/
        done = subprocess.run(command, cwd=repo, capture_output=True, text=True)  # noqa: S603
        assert done.returncode == 0, done.stderr

    assert lesson_drafts() == []
    assert skip_counts() == {event: {"skipped": 1}}
    assert not (repo / ".axon" / "context.md").exists()
    assert git(repo, "status", "--porcelain") == ""
