"""Under the test guard no env file is read (F1.1a [new A2], [new A7]).

An env file would put back the database variables `tests/conftest.py` removes, in the
pytest process and in every child.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

_VARIABLES = ("AXON_PG_URL", "AXON_LESSONS_PG_URL")
_FROM_FILE = (
    "postgresql://made-up@127.0.0.1:1/from_an_env_file",
    "postgresql://made-up@127.0.0.1:1/lessons_from_an_env_file",
)
#: Stands in for python-dotenv: it counts its calls and sets what an env file would.
_STAND_IN = f"""\
import os

CALLS = []


def load_dotenv(*args, **kwargs):
    CALLS.append(args)
    for name, value in zip({_VARIABLES!r}, {_FROM_FILE!r}):
        os.environ.setdefault(name, value)
    return True
"""
_CHILD = f"""\
import os

import axon.config.runtime
import dotenv

print(len(dotenv.CALLS), *(os.environ.get(name, "unset") for name in {_VARIABLES!r}))
"""


def _run(env: dict[str, str], cwd: Path) -> list[str]:
    # S603: argv list, no shell; the code is a constant of this file
    # https://docs.astral.sh/ruff/rules/subprocess-without-shell-equals-true/
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-c", _CHILD], env=env, cwd=cwd,
        capture_output=True, text=True, timeout=60,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.split()


def test_no_env_file_is_read_under_the_guard(tmp_path: Path):
    stand_in = tmp_path / "stand_in"
    stand_in.mkdir()
    (stand_in / "dotenv.py").write_text(_STAND_IN, encoding="utf-8")
    env = {name: value for name, value in os.environ.items() if name not in _VARIABLES}
    env["PYTHONPATH"] = os.pathsep.join([os.environ["PYTHONPATH"], str(stand_in)])

    assert _run(env, tmp_path) == ["0", "unset", "unset"]

    # without the switch both files are read, as before; this child only imports
    today = {name: value for name, value in env.items() if name != "AXON_TEST_NETGUARD"}
    assert _run(today, tmp_path) == ["2", *_FROM_FILE]
