"""`axon serve-http` opens its store once and migrates once (F1.1a [r4 31])."""

from __future__ import annotations

import dataclasses
import os

import pytest

pytestmark = [pytest.mark.http, pytest.mark.pg]

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
pytest.importorskip("testcontainers.postgres")

from fastapi.testclient import TestClient  # noqa: E402

from axon.http import app as app_module  # noqa: E402
from axon.http.app import app  # noqa: E402
from tests._store_helpers import count_opens  # noqa: E402


@pytest.fixture(autouse=True)
def _no_import_time_dsn(monkeypatch: pytest.MonkeyPatch) -> None:
    """Where the base kept a DSN of its own, so a count is compared and not a connection."""
    runtime = dataclasses.replace(app_module._RUNTIME, pg_url=os.environ["AXON_PG_URL"])
    monkeypatch.setattr(app_module, "_RUNTIME", runtime)


def test_one_open_per_process(monkeypatch: pytest.MonkeyPatch):
    import importlib.util

    if importlib.util.find_spec("axon.activity.repository"):
        importlib.import_module("axon.activity.repository")  # where the base runs migrations
    counts = count_opens(monkeypatch)

    with TestClient(app, base_url="http://127.0.0.1") as client:
        for _ in range(20):
            assert client.get("/api/activity/sessions").status_code == 200

    assert counts == {"migrations": 1, "open_store": 1}


def test_the_health_body_is_unchanged():
    with TestClient(app, base_url="http://127.0.0.1") as client:
        body = client.get("/api/activity/health").json()

    assert set(body) == {
        "pending_count", "pending_bytes", "stored_bytes", "latest_error",
        "compatibility_warnings",
    }


def test_a_database_that_is_down_does_not_stop_the_server(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(
        "AXON_PG_URL", "postgresql://axon:axon@127.0.0.1:1/axon_tests_have_no_database"
    )

    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.get("/health").status_code == 200
