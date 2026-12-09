"""A store the CLI must not touch ends any command the same way (F1.1a [r4 40])."""

from __future__ import annotations

from typing import Any

import typer
from typer.core import TyperGroup

from axon.store.errors import schema_refusal


class StoreErrorGroup(TyperGroup):
    def invoke(self, ctx: typer.Context) -> Any:
        try:
            return super().invoke(ctx)
        except Exception as exc:
            found = schema_refusal(exc)
            if found is None:
                raise
            typer.echo(str(found), err=True)
            raise typer.Exit(2) from None
