"""Chain 20261216-axon-uso-3-agentes, S2 (crit 7): the kit of the four permanent
instances in `deploy/vps/uso/`, one unit and one env file per agent, checked line by line
against the R10 unit."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
USO = ROOT / "deploy" / "vps" / "uso"
R10_UNIT = ROOT / "deploy" / "vps" / "r10" / "axon-mcp-r10.service"
PORTS = {"jay": 8767, "scout": 8768, "dani": 8769, "parker": 8770}
_HEX_RUN = re.compile(r"[0-9a-fA-F]{32,}")


def _body(path: Path) -> list[str]:
    """The lines systemd reads: comment lines left out."""
    return [line for line in path.read_text(encoding="utf-8").splitlines()
            if not line.startswith("#")]


def _expected_unit(agent: str) -> list[str]:
    """The R10 unit with only the changes crit 7 allows; `Description=*` for any text."""
    swaps = {
        "EnvironmentFile=/etc/axon/axon-r10.env": f"EnvironmentFile=/etc/axon/axon-uso-{agent}.env",
        "Environment=AXON_MCP_TOKEN_FILE=%d/axon-mcp-r10-token":
            f"Environment=AXON_MCP_TOKEN_FILE=%d/axon-mcp-{agent}-token",
        "LoadCredentialEncrypted=axon-mcp-r10-token":
            f"LoadCredentialEncrypted=axon-mcp-{agent}-token",
        "ReadWritePaths=/var/lib/axon": f"ReadWritePaths=/var/lib/axon/uso/{agent}",
    }
    base = _body(R10_UNIT)
    assert set(swaps) <= set(base), "the R10 unit changed: crit 7 is written against it"
    expected = []
    for line in base:
        if line.startswith("Description="):
            expected.append("Description=*")
        elif line.startswith("ExecStart="):
            assert " --port 8767 " in line
            expected.append(line.replace(" --port 8767 ", f" --port {PORTS[agent]} "))
        else:
            expected.append(swaps.get(line, line))
    while expected and not expected[-1]:
        expected.pop()
    return [*expected, "", "[Install]", "WantedBy=multi-user.target"]


def test_the_folder_holds_the_eight_files_and_nothing_else():
    names = sorted(p.name for p in USO.iterdir())
    assert names == sorted(
        [f"axon-mcp-{a}.service" for a in PORTS] + [f"axon-uso-{a}.env" for a in PORTS])
    assert all(p.is_file() for p in USO.iterdir())


@pytest.mark.parametrize("agent", sorted(PORTS))
def test_each_unit_differs_from_the_r10_unit_only_where_crit_7_says(agent):
    unit = _body(USO / f"axon-mcp-{agent}.service")
    while unit and not unit[-1]:
        unit.pop()
    got = ["Description=*" if line.startswith("Description=") else line for line in unit]
    assert got == _expected_unit(agent)
    assert sum(line.startswith("Description=") for line in unit) == 1
    [exec_start] = [line for line in unit if line.startswith("ExecStart=")]
    assert exec_start.endswith(" --tools memory")
    assert f" --host 127.0.0.1 --port {PORTS[agent]} " in exec_start
    assert unit.index("EnvironmentFile=/etc/axon/axon.env") + 1 \
        == unit.index(f"EnvironmentFile=/etc/axon/axon-uso-{agent}.env")


def test_each_port_is_its_own():
    seen = set()
    for agent, port in PORTS.items():
        text = (USO / f"axon-mcp-{agent}.service").read_text(encoding="utf-8")
        ports = set(re.findall(r"--port (\d+)", text))
        assert ports == {str(port)}
        seen |= ports
    assert len(seen) == 4


@pytest.mark.parametrize("agent", sorted(PORTS))
def test_each_env_file_holds_exactly_its_lines(agent):
    lines = (USO / f"axon-uso-{agent}.env").read_text(encoding="utf-8").splitlines()
    expected = [f"AXON_AGENT={agent}", f"AXON_ENGINE=/var/lib/axon/uso/{agent}"]
    if agent == "parker":
        expected.append("AXON_READ_ALSO=jay,scout,dani")
    assert lines == expected


def test_only_the_parker_file_widens_the_read():
    holders = [p.name for p in USO.iterdir() if "AXON_READ_ALSO" in p.read_text("utf-8")]
    assert holders == ["axon-uso-parker.env"]


def test_no_kit_file_holds_a_hex_run_of_32_or_more():
    for path in USO.iterdir():
        assert not _HEX_RUN.search(path.read_text(encoding="utf-8")), path.name
