"""R10 S3 (crit 10, 12): the second instance's unit and env, and the cleanup with a fake
`axonctl` and a fake `runuser`."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from tests._netguard import child_env

ROOT = Path(__file__).resolve().parents[2]
UNIT = ROOT / "deploy" / "vps" / "units" / "axon-mcp.service"
R10 = ROOT / "deploy" / "vps" / "r10"
LIMPAR = R10 / "limpar.sh"

FAKE_RUNUSER = """#!/usr/bin/env bash
if [ "${1-}" != -u ] || [ "${2-}" != axon ] || [ "${3-}" != -- ]; then
    echo "fake runuser: bad call $*" >&2; exit 9
fi
shift 3
echo "runuser cwd=$PWD $*" >> "$FAKE_LOG"
exec "$@"
"""

FAKE_AXONCTL = """#!/usr/bin/env bash
set -euo pipefail
echo "axonctl cwd=$PWD $*" >> "$FAKE_LOG"
state=$FAKE_STATE
case "$1" in
    export)
        shift 2
        origin="" out=""
        while [ $# -gt 0 ]; do
            case "$1" in
                --origin) origin=$2; shift 2 ;;
                --out) out=$2; shift 2 ;;
                --agent|--since) shift 2 ;;
                *) exit 7 ;;
            esac
        done
        [ ! -e "$out" ] || exit 3
        : > "$out"
        n=0
        while read -r id o sha; do
            [ "$o" = "$origin" ] || continue
            echo "{\\"id\\": \\"$id\\", \\"text\\": \\"SECRET TEXT $id\\"}" >> "$out"
            echo "$id $sha"
            n=$((n + 1))
        done < "$state"
        echo "exported $n"
        ;;
    forget)
        id=$5
        if [ -n "${FAKE_FORGET_FAILS-}" ] || ! grep -q "^$id " "$state"; then
            echo not_found >&2; exit 1
        fi
        grep -v "^$id " "$state" > "$state.new" || true
        mv "$state.new" "$state"
        echo "forgotten $id"
        ;;
    pilot)
        n=$(grep -c . "$state" || true)
        echo "{\\"by_day\\": {\\"2026-10-01\\": {\\"decisions\\": 99}}, \\"by_origin\\": {}," \\
             "\\"dated_status\\": 0, \\"decisions\\": $n, \\"partition\\": \\"personal\\"," \\
             "\\"project\\": \\"$4\\"}"
        ;;
    *) exit 8 ;;
esac
"""


# --- crit 10 ----------------------------------------------------------------------------


def _body(path: Path) -> list[str]:
    return [line for line in path.read_text(encoding="utf-8").splitlines()
            if not line.startswith("#")]


def test_the_r10_unit_differs_from_axon_mcp_only_where_the_plan_says() -> None:
    base, r10 = _body(UNIT), _body(R10 / "axon-mcp-r10.service")
    expected = []
    for line in base:
        if line == "[Install]":
            break
        if line.startswith("Description="):
            expected.append("Description=*")
        elif line.startswith("ExecStart="):
            assert " --port 8766 " in line
            expected.append(line.replace(" --port 8766 ", " --port 8767 "))
        elif line == "EnvironmentFile=/etc/axon/axon.env":
            expected += [line, "EnvironmentFile=/etc/axon/axon-r10.env"]
        elif line == "Environment=AXON_MCP_TOKEN_FILE=%d/axon-mcp-token":
            expected.append("Environment=AXON_MCP_TOKEN_FILE=%d/axon-mcp-r10-token")
        elif line == "LoadCredentialEncrypted=axon-mcp-token":
            expected.append("LoadCredentialEncrypted=axon-mcp-r10-token")
        else:
            expected.append(line)
    while expected and not expected[-1]:
        expected.pop()
    got = ["Description=*" if line.startswith("Description=") else line for line in r10]
    assert got == expected
    assert sum(line.startswith("Description=") for line in r10) == 1
    assert "[Install]" not in r10 and not any(line.startswith("WantedBy") for line in r10)


def test_the_r10_env_holds_only_the_agent_and_the_engine() -> None:
    lines = (R10 / "axon-r10.env").read_text(encoding="utf-8").splitlines()
    assert lines == ["AXON_AGENT=jay", "AXON_ENGINE=/var/lib/axon/r10"]


def test_the_ci_shellchecks_the_r10_kit() -> None:
    import yaml

    jobs = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text())["jobs"]
    assert "deploy/vps/r10/*.sh" in jobs["shellcheck"]["steps"][-1]["run"]


# --- crit 12 ----------------------------------------------------------------------------


@pytest.fixture
def fake(tmp_path: Path) -> dict[str, Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (("runuser", FAKE_RUNUSER), ("axonctl", FAKE_AXONCTL)):
        (bin_dir / name).write_text(body, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    temp = tmp_path / "tmpdir"
    temp.mkdir()
    state = tmp_path / "state"
    state.write_text("", encoding="utf-8")
    return {"bin": bin_dir, "tmp": temp, "state": state, "log": tmp_path / "calls.log"}


def _seed(fake: dict[str, Path], rows: list[tuple[str, str, str]]) -> None:
    fake["state"].write_text("".join(f"{i} {o} {s}\n" for i, o, s in rows), encoding="utf-8")


def _limpar(fake: dict[str, Path], *args: str,
            extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PATH": f"{fake['bin']}{os.pathsep}{os.environ['PATH']}",
           "AXONCTL": str(fake["bin"] / "axonctl"), "TMPDIR": str(fake["tmp"]),
           "FAKE_STATE": str(fake["state"]), "FAKE_LOG": str(fake["log"]), **(extra or {})}
    return subprocess.run(  # noqa: S603 - our own script
        [shutil.which("bash") or "/bin/bash", str(LIMPAR), *args], capture_output=True,
        text=True, timeout=60, env=child_env(env), cwd=str(fake["tmp"]))


def _calls(fake: dict[str, Path]) -> list[str]:
    return [line for line in fake["log"].read_text(encoding="utf-8").splitlines()
            if line.startswith("axonctl ")]


SEEDS = [(f"dec-{140 + n}", "import-openbot", f"{n:08x}") for n in range(13)]


def test_it_exports_both_origins_forgets_every_id_and_leaves_nothing(fake) -> None:
    _seed(fake, [*SEEDS, ("dec-190", "jay", "abcdef01")])
    done = _limpar(fake)
    assert done.returncode == 0, done.stderr
    out = done.stdout.splitlines()
    assert out[0] == "import-openbot: exported 13"
    assert out[1:14] == [f"forgotten {i} {s}" for i, _, s in SEEDS]
    assert out[14:] == ["jay: exported 1", "forgotten dec-190 abcdef01", "decisions: 0"]
    assert "SECRET" not in done.stdout + done.stderr
    calls = _calls(fake)
    exports = [c for c in calls if " export " in c]
    assert len(exports) == 2
    for origin, call in zip(("import-openbot", "jay"), exports, strict=True):
        assert call.startswith("axonctl cwd=/ export openbot-memories --agent jay ")
        assert f"--origin {origin} --since 2026-01-01 --out " in call
        assert call.endswith(f"/fim-{origin}.jsonl")
        assert f" --out {fake['tmp']}/" in call
    forgets = [c for c in calls if " forget " in c]
    assert forgets == [f"axonctl cwd=/ forget --project openbot-jay --id {i}"
                       for i in [s[0] for s in SEEDS] + ["dec-190"]]
    assert calls[-1] == "axonctl cwd=/ pilot r11 --project openbot-jay"
    log = fake["log"].read_text(encoding="utf-8")
    assert all(line.startswith("runuser cwd=/ ") for line in log.splitlines()
               if line.startswith("runuser"))
    assert "runuser cwd=/ mktemp -d" in log and "runuser cwd=/ rm -rf -- " in log
    assert list(fake["tmp"].iterdir()) == []


def test_no_other_project_or_agent_is_named(fake) -> None:
    _seed(fake, SEEDS)
    assert _limpar(fake).returncode == 0
    for call in _calls(fake):
        words = call.split()
        for flag, value in (("--project", "openbot-jay"), ("--agent", "jay")):
            if flag in words:
                assert words[words.index(flag) + 1] == value
    assert _limpar(fake, "openbot-nora").returncode == 1


def test_two_runs_in_a_row_the_second_prints_exported_0(fake) -> None:
    _seed(fake, SEEDS)
    assert _limpar(fake).returncode == 0
    second = _limpar(fake)
    assert second.returncode == 0
    assert second.stdout.splitlines() == ["import-openbot: exported 0", "jay: exported 0",
                                          "decisions: 0"]
    assert list(fake["tmp"].iterdir()) == []


def test_a_decision_left_exits_1(fake) -> None:
    _seed(fake, [*SEEDS, ("dec-177", "nora", "11112222")])
    done = _limpar(fake)
    assert done.returncode == 1
    assert done.stdout.splitlines()[-1] == "decisions: 1"
    assert "forgotten dec-177" not in done.stdout
    assert list(fake["tmp"].iterdir()) == []


def test_a_failing_step_exits_1_and_still_removes_the_temporary_folder(fake) -> None:
    _seed(fake, SEEDS)
    done = _limpar(fake, extra={"FAKE_FORGET_FAILS": "1"})
    assert done.returncode == 1
    assert list(fake["tmp"].iterdir()) == []
    assert "runuser cwd=/ rm -rf -- " in fake["log"].read_text(encoding="utf-8")


def test_only_ids_that_look_like_decisions_are_forgotten(fake) -> None:
    # The real forget takes only ^dec-\d{3,}$ (axon.store.memory._ID).
    _seed(fake, [("dec-105", "jay", "0a0b0c0d"), ("x;rm", "jay", "0a0b0c0d"),
                 ("dec-106", "jay", "NOTASHA8"), ("dec-5", "jay", "0a0b0c0e"),
                 ("dec-12", "jay", "0a0b0c0f"), ("dec-1a3", "jay", "0a0b0c10")])
    done = _limpar(fake)
    forgets = [c for c in _calls(fake) if " forget " in c]
    assert forgets == ["axonctl cwd=/ forget --project openbot-jay --id dec-105"]
    assert done.returncode == 1  # the odd rows are left


def test_the_id_filter_matches_the_store_id_rule() -> None:
    import re  # noqa: PLC0415

    from axon.store.memory import _ID  # noqa: PLC0415

    found = re.search(r"\$1 ~ (/\^dec-[^/]*/)", LIMPAR.read_text(encoding="utf-8"))
    assert found, "limpar.sh has no id filter"
    awk = shutil.which("awk") or "/usr/bin/awk"
    for sample in ("dec-5", "dec-12", "dec-105", "dec-1000", "dec-1a3", "dec-", "x;rm"):
        kept = subprocess.run(  # noqa: S603 - fixed argv
            [awk, f"$1 ~ {found.group(1)} {{print $1}}"], input=sample + "\n",
            capture_output=True, text=True, timeout=10, env=child_env(dict(os.environ)),
            check=True,
        ).stdout.strip()
        assert (kept == sample) is bool(_ID.match(sample)), sample
