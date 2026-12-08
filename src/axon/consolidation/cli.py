"""``axon consolidate``: exit 0 when it worked, 1 on an environment error, 2 on a refusal."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any

import typer

from axon.consolidation import consolidate as C

consolidate_app = typer.Typer(
    help="Consolidate exact duplicate decisions in a separate area (I-03);"
    " the origin is never written."
)


def _dsn() -> str:
    from axon.store.opening import resolve_dsn

    return resolve_dsn("default")


def _run(make: Any) -> Any:
    """Run the coroutine `make(dsn)` and map the outcome to an exit code."""
    try:
        coro: Coroutine[Any, Any, Any] = make(_dsn())
        return asyncio.run(coro)
    except C.Refusal as refusal:
        typer.echo(f"refused: {refusal.code}")
        raise typer.Exit(2) from None
    except Exception as exc:  # noqa: BLE001 - environment: schema too new, database down
        typer.echo(f"environment error: {type(exc).__name__}: {exc}", err=True)
        raise typer.Exit(1) from None


@consolidate_app.command("propose")
def propose(partition: str = typer.Option(..., "--partition", help="A repo name")) -> None:
    """Group the partition by the rule exact-dup-v1 and write the acts."""
    result = _run(lambda dsn: C.propose(dsn, partition))
    if result.unchanged:
        typer.echo(f"unchanged: {result.partition}")
    else:
        typer.echo(
            f"propose {result.partition}: {result.approved} approved by rule,"
            f" {result.proposed} proposed"
        )


@consolidate_app.command("approve")
def approve(
    act: int = typer.Option(..., "--act"),
    by: str = typer.Option(..., "--by", help="The person who approves"),
) -> None:
    """A person approves a proposed act."""
    _run(lambda dsn: C.approve(dsn, act, by))
    typer.echo(f"approved act {act} by {by.strip()}")


@consolidate_app.command("apply")
def apply(act: int = typer.Option(..., "--act")) -> None:
    """Apply an approved act whose sources did not change."""
    merged = _run(lambda dsn: C.apply(dsn, act))
    typer.echo(f"applied act {act}: merged item {merged}")


@consolidate_app.command("undo")
def undo(
    act: int = typer.Option(..., "--act"),
    by: str = typer.Option(..., "--by", help="The person who undoes"),
) -> None:
    """Undo an applied act. Nothing is erased."""
    _run(lambda dsn: C.undo(dsn, act, by))
    typer.echo(f"undone act {act} by {by.strip()}")


@consolidate_app.command("view")
def view(partition: str = typer.Option(..., "--partition", help="A repo name")) -> None:
    """The partition as consolidation sees it: uncovered decisions plus merged items."""
    from axon.consolidation import view as V

    items = _run(lambda dsn: V.view(dsn, partition))
    merged = [i for i in items if i["kind"] == "merged"]
    typer.echo(f"view {partition}: {len(items)} items ({len(merged)} merged)")
    for item in merged:
        sources = ", ".join(s["id"] for s in item["consolidated_from"])
        typer.echo(f"{item['id']} (act {item['act']}, from {sources}): {item['summary']}")


@consolidate_app.command("drifted")
def drifted(partition: str = typer.Option(..., "--partition", help="A repo name")) -> None:
    """Applied acts whose sources were rewritten, moved or deleted after the apply."""
    from axon.consolidation import view as V

    acts = _run(lambda dsn: V.drifted(dsn, partition))
    typer.echo(f"drifted {partition}: {len(acts)} act(s)")
    for act in acts:
        typer.echo(f"act {act}")
