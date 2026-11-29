"""The pytest jobs stop unless nothing listens on the live database's port (F1.1a [new A16])."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests._netguard.ports import REAL_DB_PORT

_REPO = Path(__file__).resolve().parents[2]
_CI = _REPO / ".github" / "workflows" / "ci.yml"
_JOBS = ("test", "full-suite")
_SET = "preflight: AXON_PG_URL or AXON_LESSONS_PG_URL is set"
_RUN = f"""\
if test -n "${{AXON_PG_URL+set}}${{AXON_LESSONS_PG_URL+set}}"; then echo '{_SET}'; exit 1; fi
rc=0
out="$(ss -H -ltn 'sport = :{REAL_DB_PORT}' 2>"$RUNNER_TEMP/ss.err")" || rc=$?
err="$(cat "$RUNNER_TEMP/ss.err")"
printf 'ss exit=%s stdout=[%s] stderr=[%s]\\n' "$rc" "$out" "$err"
test "$rc" -eq 0
test -z "$out"
test -z "$err"
"""


def _problems(workflow: dict[Any, Any]) -> list[str]:
    found = []
    for name in _JOBS:
        job = workflow["jobs"][name]
        if {"if", "continue-on-error"} & set(job):
            found.append(f"{name}: the job is conditional")
        steps = job["steps"]
        first = next(i for i, s in enumerate(steps) if "pytest" in s.get("run", ""))
        exact = [
            s for s in steps[:first] if s.get("run") == _RUN and s.get("shell") == "bash"
        ]
        if len(exact) != 1:
            found.append(f"{name}: no preflight step before pytest")
        elif {"if", "continue-on-error"} & set(exact[0]):
            found.append(f"{name}: the preflight step is conditional")
    if " -rs " not in workflow["jobs"]["full-suite"]["steps"][-1].get("run", ""):
        found.append("full-suite: pytest without -rs")
    return found


def _load() -> dict[Any, Any]:
    return yaml.safe_load(_CI.read_text(encoding="utf-8"))


def test_pytest_jobs_run_preflight():
    assert _problems(_load()) == []

    for name in _JOBS:
        for weaken in (
            lambda job: job.update({"if": "true"}),
            lambda job: job.update({"continue-on-error": True}),
            lambda job: job["steps"].remove(next(s for s in job["steps"] if s.get("run") == _RUN)),
            lambda job: job["steps"].reverse(),
            lambda job: next(s for s in job["steps"] if s.get("run") == _RUN).update(shell="sh"),
            lambda job: next(
                s for s in job["steps"] if s.get("run") == _RUN
            ).update({"continue-on-error": True}),
        ):
            workflow = _load()
            weaken(workflow["jobs"][name])
            assert any(p.startswith(name) for p in _problems(workflow)), name


_STAND_INS = {
    "nothing listens": "#!/bin/sh\nexit 0\n",
    "a listener": "#!/bin/sh\necho 'LISTEN 0 128 127.0.0.1:1 0.0.0.0:*'\n",
    "stderr": "#!/bin/sh\necho 'cannot open netlink socket' >&2\n",
    "exit 1": "#!/bin/sh\nexit 1\n",
    "exit 127 (absent)": "#!/bin/sh\nexit 127\n",
}


def _preflight(
    tmp_path: Path, stand_in: str, **extra: str
) -> subprocess.CompletedProcess[str]:
    folder = tmp_path / "bin"
    folder.mkdir()
    ss = folder / "ss"
    ss.write_text(stand_in, encoding="utf-8")
    ss.chmod(0o755)
    temp = tmp_path / "runner-temp"
    temp.mkdir()
    env = {
        k: v for k, v in os.environ.items() if k not in ("AXON_PG_URL", "AXON_LESSONS_PG_URL")
    }
    env["PATH"] = f"{folder}{os.pathsep}{env['PATH']}"
    env["RUNNER_TEMP"] = str(temp)
    # S603/S607: fixed argv; the script is the one the workflow holds, with a stand-in `ss`
    # https://docs.astral.sh/ruff/rules/subprocess-without-shell-equals-true/
    return subprocess.run(  # noqa: S603
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", _RUN],  # noqa: S607
        env={**env, **extra}, capture_output=True, text=True, timeout=30,
    )


@pytest.mark.parametrize("case", _STAND_INS)
def test_preflight_script_fails_closed(case: str, tmp_path: Path):
    done = _preflight(tmp_path, _STAND_INS[case])

    assert (done.returncode == 0) is (case == "nothing listens"), done.stdout + done.stderr
    expected = {
        "nothing listens": "ss exit=0 stdout=[] stderr=[]\n",
        "a listener": "ss exit=0 stdout=[LISTEN 0 128 127.0.0.1:1 0.0.0.0:*] stderr=[]\n",
        "stderr": "ss exit=0 stdout=[] stderr=[cannot open netlink socket]\n",
        "exit 1": "ss exit=1 stdout=[] stderr=[]\n",
        "exit 127 (absent)": "ss exit=127 stdout=[] stderr=[]\n",
    }
    assert done.stdout == expected[case]


@pytest.mark.parametrize("name", ["AXON_PG_URL", "AXON_LESSONS_PG_URL"])
@pytest.mark.parametrize("value", ["postgresql://made-up@192.0.2.1/x", ""])
def test_preflight_script_fails_closed_on_a_set_variable(
    name: str, value: str, tmp_path: Path
):
    done = _preflight(tmp_path, _STAND_INS["nothing listens"], **{name: value})

    assert done.returncode != 0
    assert done.stdout == _SET + "\n"
    if value:
        assert value not in done.stdout + done.stderr
