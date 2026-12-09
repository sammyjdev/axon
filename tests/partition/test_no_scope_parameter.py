"""No caller sets the scope, and no rule reads the declared origin (Fase 3, S1 crit 8, 11)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from typer.main import get_command

from axon.__main__ import app

_NAMES = {"partition", "identity_partition", "origin_agent", "origin_session", "source_session"}

#: The only options named `--partition`, each listed by its command path.
_EXCEPTIONS = {
    ("partition", "adopt-legacy", "partition"),
    ("hooks", "install", "partition"),
    # Fase 2: there, a "partition" is a repo name, not the identity partition
    ("consolidate", "propose", "partition"),
    ("consolidate", "view", "partition"),
    ("consolidate", "drifted", "partition"),
}


def _normal(name: str) -> str:
    return name.lstrip("-").replace("-", "_").lower()


def _cli_params(command, path: tuple[str, ...] = ()):
    # typer may carry its own copy of click: a group is what has subcommands
    for param in command.params:
        names = {
            param.name or "", *getattr(param, "opts", []), *getattr(param, "secondary_opts", [])
        }
        for name in names:
            yield (*path, _normal(name))
    for name, sub in (getattr(command, "commands", None) or {}).items():
        yield from _cli_params(sub, (*path, name))


def test_no_cli_option_names_the_scope():
    found = {
        params for params in _cli_params(get_command(app)) if params[-1] in _NAMES
    }

    assert found - _EXCEPTIONS == set()
    # the hooks one is there, and is the only way a hook gets its partition
    assert ("hooks", "install", "partition") in found


def _schema(tool) -> dict:
    return getattr(tool, "input_schema", None) or getattr(tool, "inputSchema", None) or {}


async def test_no_mcp_tool_parameter_names_the_scope():
    from axon.mcp import server

    tools = await server.mcp.list_tools()
    # the scan sees the parameters: `save_adr` has its `project`
    assert "project" in next(_schema(t) for t in tools if t.name == "save_adr")["properties"]
    found = {
        (tool.name, name)
        for tool in tools
        for name in (_schema(tool) or {}).get("properties", {})
        if _normal(name) in _NAMES
    }

    assert found == set()


# -- crit 11: no rule reads the declared origin ----------------------------------------

_SRC = Path(__file__).resolve().parents[2] / "src" / "axon"
_ORIGIN = re.compile(r"\b(origin_agent|origin_session|origin_commit|source_session)\b")


def _rule_files() -> list[Path]:
    files = [
        *sorted((_SRC / "recall").rglob("*.py")),
        *sorted((_SRC / "validity").rglob("*.py")),
        # the rule exact-dup-v1 and the fingerprint it groups by
        _SRC / "consolidation" / "consolidate.py",
        _SRC / "store" / "migrations" / "pg" / "0012_consolidation.sql",
    ]
    return [path for path in files if path.exists()]


def test_the_rule_files_exist():
    names = {path.relative_to(_SRC).parts[0] for path in _rule_files()}
    assert {"recall", "validity", "consolidation", "store"} <= names


@pytest.mark.parametrize("path", _rule_files(), ids=lambda p: str(p.relative_to(_SRC)))
def test_no_rule_names_an_origin_column(path):
    assert _ORIGIN.findall(path.read_text(encoding="utf-8")) == []


def test_the_lessons_search_sql_names_no_origin_column():
    from axon.store import lessons

    source = Path(lessons.__file__).read_text(encoding="utf-8")
    search = source[source.index("async def search"):]
    search = search[: search.index("\n    async def ", 1)]

    assert _ORIGIN.findall(search) == []
