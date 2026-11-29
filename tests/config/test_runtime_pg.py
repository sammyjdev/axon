from __future__ import annotations


def test_pg_url_defaults(monkeypatch) -> None:
    """The shipped default is the constant; the suite resolves door 17's URL instead."""
    monkeypatch.delenv("AXON_PG_URL", raising=False)
    from axon.config import runtime

    assert runtime.load_runtime_config().pg_url == (
        "postgresql://axon:axon@127.0.0.1:1/axon_tests_have_no_database"
    )

    from tests._netguard.ports import REAL_DB_PORT

    assert runtime.DEFAULT_PG_URL == f"postgresql://axon:axon@localhost:{REAL_DB_PORT}/axon"


def test_pg_url_from_env(monkeypatch) -> None:
    monkeypatch.setenv("AXON_PG_URL", "postgresql://u:p@host:5432/db")
    from axon.config.runtime import load_runtime_config

    cfg = load_runtime_config()
    assert cfg.pg_url == "postgresql://u:p@host:5432/db"
