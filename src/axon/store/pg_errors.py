"""Which database errors a caller outside `axon.store` may handle, without the driver."""

from __future__ import annotations

import asyncpg

#: A database that cannot be reached, or that refused a statement.
STORE_ERRORS: tuple[type[Exception], ...] = (OSError, asyncpg.PostgresError)


def activity_error_is_retryable(exc: Exception) -> bool:
    """False for an event the database can never accept: it is quarantined, not retried."""
    if isinstance(exc, asyncpg.IntegrityConstraintViolationError):
        return False
    return isinstance(exc, STORE_ERRORS)
