"""Every surface is in exactly one table, so a new one cannot skip the partition rule
(Fase 3, S3 crit 23). No database."""

from __future__ import annotations

import inspect

from tests.partition import _surfaces as S

_PROTOCOLS = {
    "SessionRepository": "session", "DecisionRepository": "decision",
    "ActivityRepository": "activity", "LessonRepository": "lessons",
    "FailureRepository": "failure", "OutcomeRepository": "outcome",
}


def _repository_methods() -> set[str]:
    from axon.store import protocols

    return {
        f"{prefix}.{name}"
        for cls, prefix in _PROTOCOLS.items()
        for name, value in vars(getattr(protocols, cls)).items()
        if not name.startswith("_") and callable(value)
    }


def _consolidation_functions() -> set[str]:
    from axon.consolidation import consolidate, db, view

    return {
        f"consolidation.{name}"
        for module in (consolidate, db, view)
        for name, value in vars(module).items()
        if not name.startswith("_") and inspect.isfunction(value)
        and value.__module__ == module.__name__
    }


async def _mcp_tools() -> set[str]:
    from axon.mcp import server

    return {f"mcp.{tool.name}" for tool in await server.mcp.list_tools()}


def _http_routes() -> set[str]:
    from fastapi.routing import APIRoute

    from axon.http.app import app

    return {
        f"http {method} {route.path}"
        for route in app.routes if isinstance(route, APIRoute)
        for method in route.methods
    }


def _cli_commands() -> set[str]:
    from typer.main import get_command

    from axon.__main__ import app

    def walk(command, path: tuple[str, ...] = ()):
        subs = getattr(command, "commands", None)
        if subs:
            for name, sub in subs.items():
                yield from walk(sub, (*path, name))
        else:
            yield "cli." + " ".join(path)

    return set(walk(get_command(app)))


async def test_every_surface_is_in_exactly_one_table():
    surfaces = (
        _repository_methods() | _consolidation_functions() | await _mcp_tools()
        | _http_routes() | _cli_commands()
    )
    tables = {"READ": S.READ, "WRITE": S.WRITE, "NO_ITEM": set(S.NO_ITEM)}

    assert S.READ & S.WRITE == set()
    assert (S.READ | S.WRITE) & set(S.NO_ITEM) == set()
    unlisted = surfaces - S.READ - S.WRITE - set(S.NO_ITEM)
    assert unlisted == set(), f"add each to a table of tests/partition/_surfaces.py: {unlisted}"
    stale = {name for table in tables.values() for name in table} - surfaces
    assert stale == set()
    assert all(reason.strip() for reason in S.NO_ITEM.values())


def test_the_tables_name_the_surfaces_the_plan_names():
    for name in ("mcp.axon_session_start", "mcp.axon_handoff", "mcp.get_adrs",
                 "mcp.get_session_memory", "decision.get_adrs"):
        assert name in S.READ, name
    assert "mcp.save_adr" in S.WRITE
    assert set(S.LEAK_VIA_REPOSITORY) <= S.READ
