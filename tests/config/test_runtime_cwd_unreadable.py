"""A current folder that cannot be searched or no longer exists reads as "no file"
(axon-i01-estrutural S1, criteria 1 to 4).

Without AXON_CONFIG the readers look for `axon.toml` in the current folder. On
6f7a437 `Path.exists()` raised PermissionError in a folder of mode 000 and
`Path.cwd()` raised FileNotFoundError in a deleted one, so every command fell,
`axon --help` included (Fase 4, STATE l.37).

Root crosses a folder of mode 000 (CAP_DAC_READ_SEARCH), so the cases that use a
real folder of mode 000 fail under root instead of skipping: they would prove nothing.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

import axon
from axon.cli.setup import _write_mcp_section
from axon.cli.setup_session import SetupSession
from axon.config.runtime import (
    _load_toml_payload,
    _load_toml_runtime_overrides,
    create_profile,
    get_axon_config_path,
    use_profile,
)
from tests._netguard import child_env

_AS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0
_ROOT_MESSAGE = (
    "this test runs as root, and root crosses a folder of mode 000: "
    "run it as a user that is not root"
)
_CONFIG_NAMES = ("axon.toml", "prometheus.toml")


def _refuse_root() -> None:
    if _AS_ROOT:
        pytest.fail(_ROOT_MESSAGE)


@pytest.fixture
def no_axon_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AXON_CONFIG", raising=False)


@pytest.fixture
def sealed_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """The process stands in a folder of mode 000 that holds an `axon.toml`."""
    folder = tmp_path / "sealed"
    folder.mkdir()
    (folder / "axon.toml").write_text('[runtime]\nmode = "minimal"\n', encoding="utf-8")
    monkeypatch.chdir(folder)
    folder.chmod(0)
    try:
        yield folder
    finally:
        folder.chmod(0o700)


@pytest.fixture
def deleted_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The process stands in a folder that was removed after it entered."""
    folder = tmp_path / "gone"
    folder.mkdir()
    monkeypatch.chdir(folder)
    folder.rmdir()
    return folder


def _readers_see_no_file() -> None:
    get_axon_config_path()
    assert _load_toml_payload() == {}
    assert _load_toml_runtime_overrides() == {}


# --- criterion 1 and 3: deterministic, by monkeypatch -------------------------------


def test_cwd_that_raises_file_not_found_reads_as_no_file(
    no_axon_config: None, monkeypatch: pytest.MonkeyPatch
):
    def _gone(cls: type[Path]) -> Path:
        raise FileNotFoundError(2, "No such file or directory")

    monkeypatch.setattr(Path, "cwd", classmethod(_gone))

    _readers_see_no_file()


def test_exists_that_raises_permission_error_reads_as_no_file(
    tmp_path: Path, no_axon_config: None, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    for name in _CONFIG_NAMES:
        (tmp_path / name).write_text('[runtime]\nmode = "minimal"\n', encoding="utf-8")
    real_exists = Path.exists

    def _sealed(self: Path, *args: object, **kwargs: object) -> bool:
        if self.name in _CONFIG_NAMES:
            raise PermissionError(13, "Permission denied", str(self))
        return real_exists(self, *args, **kwargs)

    monkeypatch.setattr(Path, "exists", _sealed)

    assert get_axon_config_path() == tmp_path / "axon.toml"
    _readers_see_no_file()


def test_axon_config_set_still_raises_on_an_unreadable_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """With AXON_CONFIG set nothing changes, the error included (criterion 3)."""
    target = tmp_path / "conf" / "axon.toml"
    monkeypatch.setenv("AXON_CONFIG", str(target))
    real_exists = Path.exists

    def _sealed(self: Path, *args: object, **kwargs: object) -> bool:
        if self == target:
            raise PermissionError(13, "Permission denied", str(self))
        return real_exists(self, *args, **kwargs)

    monkeypatch.setattr(Path, "exists", _sealed)

    assert get_axon_config_path() == target
    with pytest.raises(PermissionError):
        _load_toml_payload()
    with pytest.raises(PermissionError):
        _load_toml_runtime_overrides()


def test_readable_cwd_reads_the_file_as_today(
    tmp_path: Path, no_axon_config: None, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "prometheus.toml").write_text(
        '[runtime]\nmode = "minimal"\n', encoding="utf-8"
    )

    assert get_axon_config_path() == tmp_path / "prometheus.toml"
    assert _load_toml_runtime_overrides() == {"mode": "minimal"}
    assert _load_toml_payload() == {"runtime": {"mode": "minimal"}}


# --- criterion 1: the real folders ---------------------------------------------------


def test_real_folder_of_mode_000_reads_as_no_file(no_axon_config: None, sealed_cwd: Path):
    _refuse_root()
    assert get_axon_config_path() == sealed_cwd / "axon.toml"
    _readers_see_no_file()


def test_real_deleted_folder_reads_as_no_file(no_axon_config: None, deleted_cwd: Path):
    _readers_see_no_file()


# --- criterion 2: `axon --help` as a subprocess --------------------------------------


def _help_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k != "AXON_CONFIG"}
    src = str(Path(axon.__file__).resolve().parent.parent)
    env["PYTHONPATH"] = os.pathsep.join(
        [src, *[p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p]]
    )
    return env


def _help_code() -> str:
    # The child starts in the folder named by `cwd` before it is sealed or removed;
    # Popen's cwd= would chdir after the fork and fail on mode 000.
    code = (
        "import os, runpy, sys\n"
        "os.chdir(sys.argv[1])\n"
        "if sys.argv[2] == 'seal':\n"
        "    os.chmod(sys.argv[1], 0)\n"
        "else:\n"
        "    os.rmdir(sys.argv[1])\n"
        "sys.argv = ['axon', '--help']\n"
        "runpy.run_module('axon', run_name='__main__', alter_sys=True)\n"
    )
    return code


def _help(folder: Path, how: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed argv, the test's own interpreter
        [sys.executable, "-c", _help_code(), str(folder), how],
        capture_output=True,
        text=True,
        env=child_env(_help_env()),
        timeout=120,
        check=False,
    )


def test_axon_help_exits_0_from_a_folder_of_mode_000(tmp_path: Path):
    _refuse_root()
    folder = tmp_path / "sealed"
    folder.mkdir()
    try:
        done = _help(folder, "seal")
    finally:
        folder.chmod(0o700)
    assert done.returncode == 0, done.stderr[-2000:]
    assert "Usage" in done.stdout


def test_axon_help_exits_0_from_a_deleted_folder(tmp_path: Path):
    folder = tmp_path / "gone"
    folder.mkdir()
    done = _help(folder, "remove")
    assert done.returncode == 0, done.stderr[-2000:]
    assert "Usage" in done.stdout


# --- criterion 4: the writers write nowhere new --------------------------------------


def _tree(root: Path) -> set[Path]:
    return {p for p in root.rglob("*")}


@pytest.mark.parametrize(
    "write",
    [
        lambda: use_profile("solo-dev"),
        lambda: create_profile(name="new-one", description="d", mode="minimal"),
    ],
    ids=["use_profile", "create_profile"],
)
def test_writers_in_a_deleted_folder_fail_and_write_nothing(
    write, tmp_path: Path, no_axon_config: None, monkeypatch: pytest.MonkeyPatch
):
    folder = tmp_path / "gone"
    folder.mkdir()
    before = _tree(tmp_path) - {folder}
    monkeypatch.chdir(folder)
    folder.rmdir()

    with pytest.raises(OSError):
        write()

    assert _tree(tmp_path) == before


@pytest.mark.parametrize(
    "write",
    [
        lambda: use_profile("solo-dev"),
        lambda: create_profile(name="new-one", description="d", mode="minimal"),
    ],
    ids=["use_profile", "create_profile"],
)
def test_writers_in_a_folder_of_mode_000_fail_and_write_nothing(
    write, no_axon_config: None, sealed_cwd: Path
):
    _refuse_root()
    with pytest.raises(OSError):
        write()

    sealed_cwd.chmod(0o700)
    assert sorted(p.name for p in sealed_cwd.iterdir()) == ["axon.toml"]
    assert (sealed_cwd / "axon.toml").read_text(encoding="utf-8") == (
        '[runtime]\nmode = "minimal"\n'
    )
    assert sorted(p.name for p in sealed_cwd.parent.iterdir()) == ["sealed"]


def test_setup_target_in_a_deleted_folder_cannot_be_written(
    tmp_path: Path, no_axon_config: None, monkeypatch: pytest.MonkeyPatch
):
    """`axon setup` writes to what get_axon_config_path returns. In a deleted folder
    that path still names the folder's own `axon.toml`, which cannot be created."""
    folder = tmp_path / "gone"
    folder.mkdir()
    before = _tree(tmp_path) - {folder}
    monkeypatch.chdir(folder)
    folder.rmdir()

    target = get_axon_config_path()
    assert not target.is_absolute()
    assert target.name == "axon.toml"
    with pytest.raises(OSError):
        target.write_text("[runtime]\n", encoding="utf-8")

    assert _tree(tmp_path) == before


# `axon setup` ends in `_write_mcp_section(session, get_axon_config_path())`; the wizard's
# questions come first and are not part of criterion 4, so the writer is called directly.


def test_setup_writer_in_a_deleted_folder_fails_and_writes_nothing(
    tmp_path: Path, no_axon_config: None, monkeypatch: pytest.MonkeyPatch
):
    folder = tmp_path / "gone"
    folder.mkdir()
    before = _tree(tmp_path) - {folder}
    monkeypatch.chdir(folder)
    folder.rmdir()

    with pytest.raises(OSError):
        _write_mcp_section(SetupSession(), get_axon_config_path())

    assert _tree(tmp_path) == before


def test_setup_writer_in_a_folder_of_mode_000_fails_and_writes_nothing(
    no_axon_config: None, sealed_cwd: Path
):
    _refuse_root()
    with pytest.raises(OSError):
        _write_mcp_section(SetupSession(), get_axon_config_path())

    sealed_cwd.chmod(0o700)
    assert sorted(p.name for p in sealed_cwd.iterdir()) == ["axon.toml"]
    assert (sealed_cwd / "axon.toml").read_text(encoding="utf-8") == (
        '[runtime]\nmode = "minimal"\n'
    )
    assert sorted(p.name for p in sealed_cwd.parent.iterdir()) == ["sealed"]
