"""Characterization of `get_axon_config_path()` (F1.1a [r4 1] b).

It pins what the function returns today, read at 096c0ef9. It is not a specification.
Each case sets or removes AXON_CONFIG itself: the suite's identity fixture sets it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from axon.config.runtime import get_axon_config_path


@pytest.fixture
def cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("AXON_CONFIG", raising=False)
    return Path.cwd()


def test_axon_config_wins_and_stays_as_written(cwd: Path, monkeypatch: pytest.MonkeyPatch):
    (cwd / "axon.toml").write_text("", encoding="utf-8")
    monkeypatch.setenv("AXON_CONFIG", "conf/other.toml")

    assert get_axon_config_path() == Path("conf/other.toml")


def test_unset_with_axon_toml_present(cwd: Path):
    (cwd / "axon.toml").write_text("", encoding="utf-8")
    (cwd / "prometheus.toml").write_text("", encoding="utf-8")

    assert get_axon_config_path() == cwd / "axon.toml"


def test_unset_with_only_prometheus_toml_present(cwd: Path):
    (cwd / "prometheus.toml").write_text("", encoding="utf-8")

    assert get_axon_config_path() == cwd / "prometheus.toml"
