"""Errors of a store as a whole. No driver is imported here."""

from __future__ import annotations


class StoreSchemaTooNew(RuntimeError):
    """The store was migrated by a newer AXON; nothing in it was read or written."""

    def __init__(self, store_version: str, code_version: str) -> None:
        super().__init__(
            f"store schema {store_version} is newer than this AXON ({code_version});"
            " upgrade axon-context-mcp"
        )
        self.store_version = store_version
        self.code_version = code_version


class StoreSchemaBehind(RuntimeError):
    """The store has migrations pending and this process may not apply them
    (`AXON_MIGRATE_ON_OPEN=0`, Fase 4 crit 2): nothing in it was read or written."""

    code = "schema_behind"

    def __init__(self, pending: list[str]) -> None:
        super().__init__(
            f"schema_behind: {len(pending)} migration(s) pending ({', '.join(pending)});"
            " run: axon db migrate"
        )
        self.pending = list(pending)


def schema_too_new(exc: BaseException | None) -> StoreSchemaTooNew | None:
    """The StoreSchemaTooNew that `exc` is or, as a group, holds."""
    if isinstance(exc, StoreSchemaTooNew):
        return exc
    if isinstance(exc, BaseExceptionGroup):
        for inner in exc.exceptions:
            found = schema_too_new(inner)
            if found is not None:
                return found
    return None


def schema_refusal(exc: BaseException | None) -> StoreSchemaTooNew | StoreSchemaBehind | None:
    """The schema refusal (too new or behind) that `exc` is or, as a group, holds."""
    if isinstance(exc, (StoreSchemaTooNew, StoreSchemaBehind)):
        return exc
    if isinstance(exc, BaseExceptionGroup):
        for inner in exc.exceptions:
            found = schema_refusal(inner)
            if found is not None:
                return found
    return None
