"""`axon status` leads with the identity and the refusals (F0.4 criterion 24)."""

from __future__ import annotations

import pytest
from typer.testing import CliRunner

from axon.__main__ import app
from axon.identity import IdentityMissingError, require_identity
from tests.cli.test_status_spool_refusals import _StoreDown

runner = CliRunner()


@pytest.mark.parametrize("state", ["declared", "missing", "invalid"])
def test_status_first_lines(_identity_declared, monkeypatch, state):
    monkeypatch.setattr("axon.store.session_store.SessionStore", _StoreDown)
    path = _identity_declared
    expected = f"identity: declared (store default) at {path}"
    refusals = "capture refusals: 0"
    if state != "declared":
        if state == "missing":
            path.unlink()
            expected = "identity: missing - run: axon bootstrap --identity"
        else:
            path.write_text("version = 2\n", encoding="utf-8")
            expected = (
                f"identity: invalid at {path} (version must be 1) - run: "
                "axon bootstrap --identity --replace"
            )
        with pytest.raises(IdentityMissingError) as refused:
            require_identity(where="/made/up")
        code = refused.value.code
        refusals = f"capture refusals: 1 ({code} 1; last "

    result = runner.invoke(app, ["status", "--repo", "axon"])

    assert isinstance(result.exception, ConnectionRefusedError), "setup: the store is down"
    first, second = result.stdout.splitlines()[:2]
    assert first == expected
    assert second.startswith(refusals)
    if state != "declared":
        assert second.endswith(f" {code}: {refused.value.detail})")
    else:
        assert second == refusals
