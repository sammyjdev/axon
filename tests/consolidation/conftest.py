"""A seeded template database, copied for each test that needs the 1,200 decisions."""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

import pytest


def _admin(shared: str | None) -> str:
    if shared is None:
        pytest.skip("needs the test Postgres container")
    return shared


@pytest.fixture(scope="session")
def seeded_template(_shared_pg, tmp_path_factory: pytest.TempPathFactory):
    """(admin dsn, template name, manifest): migrated, then seeded by `add_decision`."""
    admin = _admin(_shared_pg)
    from axon.store.pg_migrations import apply_pg_migrations
    from tests._store_helpers import execute
    from tests.consolidation import _seed

    name = f"tpl_{uuid.uuid4().hex[:10]}"
    asyncio.run(execute(admin, f"CREATE DATABASE {name}"))
    dsn = f"{admin.rsplit('/', 1)[0]}/{name}"
    config = tmp_path_factory.mktemp("consolidation_identity")
    (config / "identity.toml").write_text(
        'version = 1\nstore = "default"\ndeclared_at = "2026-01-01T00:00:00Z"\n\n'
        '[gates]\nrestricted_root = "none"\nwork_projects = []\n', encoding="utf-8")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("AXON_CONFIG", str(config / "axon.toml"))
        mp.delenv("AXON_RESTRICTED_ROOT", raising=False)
        mp.delenv("AXON_WORK_PROJECTS", raising=False)

        async def build() -> dict:
            import asyncpg

            con = await asyncpg.connect(dsn)
            try:
                await apply_pg_migrations(con)
            finally:
                await con.close()
            return await _seed.seed(dsn)

        manifest = asyncio.run(build())
    yield admin, name, manifest
    asyncio.run(execute(admin, f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))


@pytest.fixture
def seeded(seeded_template, monkeypatch: pytest.MonkeyPatch, _identity_declared: Path):
    """A copy of the seeded base as the default store, with `work-sintetico` a work project."""
    from tests._store_helpers import execute

    admin, template, manifest = seeded_template
    name = f"t_{uuid.uuid4().hex[:12]}"
    asyncio.run(execute(admin, f"CREATE DATABASE {name} TEMPLATE {template}"))
    dsn = f"{admin.rsplit('/', 1)[0]}/{name}"
    monkeypatch.setenv("AXON_PG_URL", dsn)
    monkeypatch.setenv("AXON_WORK_PROJECTS", "work-sintetico")
    try:
        yield dsn, manifest
    finally:
        asyncio.run(execute(admin, f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
