"""Reading never needs an identity (F0.4 criterion 14)."""

from __future__ import annotations

import types

import pytest
from typer.testing import CliRunner

from axon.__main__ import app
from axon.cli import pb

runner = CliRunner()


class _Store:
    def __init__(self, *_a, **_kw):
        pass

    async def init(self):
        return None

    async def close(self):
        return None

    async def find_decisions_by_repo(self, _repo, limit=20):
        return []

    async def get_adrs(self, _project, limit=10):
        return []


class _Activity:
    def __init__(self, *_a, **_kw):
        pass

    async def ensure_schema(self):
        return None

    async def close(self):
        return None


@pytest.mark.parametrize(
    "argv,expected",
    [
        (["status", "--repo", "p"], "decisions: 0"),
        (["why", "HEAD"], "made-up why"),
        (["health"], "# AXON health"),
        (["adr", "list", "--project", "p"], "Nenhum ADR"),
        (["activity", "search", "q"], "no conversation matching"),
        pytest.param(["serve-http"], None, marks=pytest.mark.http),
    ],
)
def test_reads_without_identity(no_identity, monkeypatch, tmp_path, argv, expected):
    async def explain(*_a, **_kw):
        return "made-up why"

    async def no_hits(*_a, **_kw):
        return []

    async def no_probe():
        return None

    monkeypatch.setattr("axon.store.session_store.SessionStore", _Store)
    monkeypatch.setattr("axon.store.pg_activity_repository.PostgresActivityRepository", _Activity)
    monkeypatch.setattr("axon.activity.why.explain", explain)
    monkeypatch.setattr("axon.activity.conversations.search_conversations", no_hits)
    monkeypatch.setattr("axon.mcp.server._probe_postgres", no_probe)
    monkeypatch.setattr(
        pb, "_RUNTIME", types.SimpleNamespace(
            pg_url="unused", engine_root=tmp_path, db_path=tmp_path / "axon.db"
        )
    )

    if expected is None:
        pytest.importorskip("fastapi")
        import uvicorn
        from fastapi.testclient import TestClient

        answers: list[int] = []

        def serve(target, **_kw):
            from axon.http.app import app as web

            with TestClient(web, base_url="http://127.0.0.1") as client:
                answers.append(client.get("/health").status_code)

        monkeypatch.setattr(uvicorn, "run", serve)
        result = runner.invoke(app, argv)
        assert result.exit_code == 0, result.output
        assert answers == [200]
        return

    result = runner.invoke(app, argv)

    assert result.exit_code == 0, result.output
    assert expected in result.output
    assert "capture refused" not in result.output
    if argv[0] == "status":
        assert result.stdout.splitlines()[0] == (
            "identity: missing - run: axon bootstrap --identity"
        )
