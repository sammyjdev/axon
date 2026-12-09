"""A database of the suite's container with the three roles of Fase 4 (door 2): an owner
that cannot log in, a migrate role that may only `SET ROLE` to it, and an app role.

The names are new per database, so nothing collides with the container's superuser or
another test. The passwords are made here and exist only inside the test container.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import secrets
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

import pytest

from tests._store_helpers import execute


@dataclass(frozen=True)
class RolesDb:
    name: str
    admin: str  # the container's superuser, on this database
    migrate: str  # DSN of the migrate role
    app: str  # DSN of the app role
    owner_role: str
    migrate_role: str
    app_role: str

    def env(self, who: str = "migrate", **extra: str) -> dict[str, str]:
        """The environment of `axon db migrate` as that role."""
        return {
            "AXON_PG_URL": getattr(self, who),
            "AXON_OWNER_ROLE": self.owner_role,
            "AXON_APP_ROLE": self.app_role,
            **extra,
        }


def _with(dsn: str, *, user: str | None = None, password: str | None = None,
          database: str | None = None) -> str:
    parts = urlsplit(dsn)
    host = parts.hostname or "127.0.0.1"
    port = f":{parts.port}" if parts.port else ""
    login = user if user is not None else parts.username
    secret = password if password is not None else parts.password
    netloc = f"{login}:{secret}@{host}{port}" if secret else f"{login}@{host}{port}"
    path = f"/{database}" if database is not None else parts.path
    return urlunsplit((parts.scheme, netloc, path, parts.query, parts.fragment))


@contextlib.contextmanager
def roles_database() -> Iterator[RolesDb]:
    admin = os.environ["AXON_PG_URL"]
    if "axon_tests_have_no_database" in admin:
        pytest.skip("needs the test Postgres container")
    tag = f"f4_{uuid.uuid4().hex[:10]}"
    owner, migrate, app = f"{tag}_owner", f"{tag}_migrate", f"{tag}_app"
    pw_migrate, pw_app = secrets.token_hex(16), secrets.token_hex(16)
    statements = [
        f"CREATE ROLE {owner} NOLOGIN",
        f"CREATE ROLE {migrate} LOGIN PASSWORD '{pw_migrate}'",
        f"CREATE ROLE {app} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS"
        f" PASSWORD '{pw_app}'",
        f"GRANT {owner} TO {migrate} WITH INHERIT FALSE, SET TRUE",
        f"CREATE DATABASE {tag} OWNER {owner}",
    ]
    for sql in statements:
        asyncio.run(execute(admin, sql))
    try:
        yield RolesDb(
            name=tag,
            admin=_with(admin, database=tag),
            migrate=_with(admin, user=migrate, password=pw_migrate, database=tag),
            app=_with(admin, user=app, password=pw_app, database=tag),
            owner_role=owner,
            migrate_role=migrate,
            app_role=app,
        )
    finally:
        asyncio.run(execute(admin, f"DROP DATABASE IF EXISTS {tag} WITH (FORCE)"))
        for role in (app, migrate, owner):
            asyncio.run(execute(admin, f"DROP ROLE IF EXISTS {role}"))


def invoke(args: list[str], env: dict[str, str], input: str | None = None):
    """`axon <args>` in-process with `env` set for the call."""
    from typer.testing import CliRunner

    from axon.__main__ import app

    return CliRunner().invoke(app, args, env=env, input=input)
