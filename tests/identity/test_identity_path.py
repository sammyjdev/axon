"""Where the identity file lives (F0.4 criterion 2)."""

from __future__ import annotations

from pathlib import Path

import pytest

from axon import identity

_WINDOWS_APPDATA = "/appdata"


@pytest.mark.parametrize(
    "platform,env,expected",
    [
        ("linux", {"AXON_CONFIG": "{abs}/x/axon.toml"}, "{abs}/x/identity.toml"),
        ("linux", {"AXON_CONFIG": "~/cfg/axon.toml"}, "~/cfg/identity.toml"),
        (
            "linux",
            {"AXON_CONFIG": "  ", "XDG_CONFIG_HOME": "{abs}/xdg"},
            "{abs}/xdg/axon/identity.toml",
        ),
        ("linux", {"XDG_CONFIG_HOME": "{abs}/xdg"}, "{abs}/xdg/axon/identity.toml"),
        ("linux", {"XDG_CONFIG_HOME": ""}, "~/.config/axon/identity.toml"),
        ("linux", {"XDG_CONFIG_HOME": "rel"}, "~/.config/axon/identity.toml"),
        ("linux", {}, "~/.config/axon/identity.toml"),
        (
            "darwin",
            {"XDG_CONFIG_HOME": "{abs}/xdg"},
            "~/Library/Application Support/axon/identity.toml",
        ),
        ("win32", {"APPDATA": "{abs}/roaming"}, "{abs}/roaming/axon/identity.toml"),
        ("win32", {}, "~/AppData/Roaming/axon/identity.toml"),
    ],
)
def test_identity_path(monkeypatch, tmp_path, platform, env, expected):
    for name in ("AXON_CONFIG", "XDG_CONFIG_HOME", "APPDATA"):
        monkeypatch.delenv(name, raising=False)
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    base = tmp_path.as_posix()
    for name, value in env.items():
        monkeypatch.setenv(name, value.format(abs=base))
    monkeypatch.setattr(identity.sys, "platform", platform)

    assert identity.identity_path() == Path(expected.format(abs=base)).expanduser()


def test_relative_axon_config_is_invalid(monkeypatch):
    monkeypatch.setenv("AXON_CONFIG", "rel/axon.toml")

    with pytest.raises(identity.IdentityMissingError) as refused:
        identity.identity_path()

    assert refused.value.code == "identity_invalid"
    assert refused.value.detail == "AXON_CONFIG must be an absolute path"
