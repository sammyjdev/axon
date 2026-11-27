"""`adr sync` reads the work gate from the identity file (F0.4 criterion 19)."""

from __future__ import annotations

import types

from typer.testing import CliRunner

from axon.cli import pb
from tests.cli.test_adr_sync_ctx_routing import _FakeStore


def test_file_gate_routes_to_work(_identity_declared, monkeypatch, tmp_path):
    _identity_declared.write_text(
        _identity_declared.read_text(encoding="utf-8").replace(
            "work_projects = []", 'work_projects = ["ProjX"]'
        ),
        encoding="utf-8",
    )
    vault = tmp_path / "vault"
    monkeypatch.setattr(
        pb,
        "_RUNTIME",
        types.SimpleNamespace(vault_root=vault, engine_root=tmp_path / "engine"),
    )
    monkeypatch.setattr("axon.cli.pb._get_db_path", lambda: tmp_path / "axon.db")
    monkeypatch.setattr("axon.store.session_store.SessionStore", _FakeStore)

    result = CliRunner().invoke(pb.app, ["adr", "sync", "--project", "projx"])

    assert result.exit_code == 0, result.output
    assert (vault / "work" / "adrs" / "projx.md").is_file()
    assert not (vault / "personal").exists()
